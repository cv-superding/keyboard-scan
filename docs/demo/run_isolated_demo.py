#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""隔离演示驱动：用真实前端页面 + 真实 server handler/WebSocket 协议取图。

设计约束（与 README 的说明一致）：
- 不启动 app.py / app_tray.py / server.main，也不调用 Recorder.start_capture()；
  本驱动在导入 capture 之前注入 fail-closed 的假 pynput，任何试图启动真实
  键盘监听器的代码都会直接 AssertionError。
- 不读取真实前台窗口标题、不查询真实 IME、不写入项目既有 recordings/：
  Win32 侧只替换为本进程内的合成桩；录制输出目录指向本驱动新建的隔离目录。
- 端口固定为本机回环：HTTP 127.0.0.1:8011，WebSocket 127.0.0.1:8765
  （前端 HTML 内写死 ws://127.0.0.1:8765，故 WS 端口必须一致）。
- WebSocket 仍使用生产代码的 Origin 精确白名单，只是把允许来源改为本次 HTTP 端口。

用法：
    python -B docs/demo/run_isolated_demo.py
按 Ctrl+C 或创建 .work/stop 文件结束。
"""
import argparse
import asyncio
import json
import os
import socket
import sys
import threading
import time
import types

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

_SHIM_MARKER = "__keyboard_scan_demo_shim__"


def _install_fake_pynput():
    """fail-closed：真实 pynput 已在内存中则直接失败，绝不沿用。"""
    existing = sys.modules.get("pynput")
    if existing is not None:
        if getattr(existing, _SHIM_MARKER, False):
            return
        raise RuntimeError("真实 pynput 已加载，演示驱动拒绝沿用（fail-closed）")

    pynput = types.ModuleType("pynput")
    keyboard = types.ModuleType("pynput.keyboard")

    class Listener:
        def __init__(self, *a, **k):
            self.daemon = False

        def start(self):
            raise AssertionError("演示驱动禁止启动真实键盘监听器")

    class Key:
        enter = "enter"
        space = "space"
        backspace = "backspace"
        tab = "tab"
        shift = "shift"
        ctrl = "ctrl"
        left = "left"
        right = "right"
        up = "up"
        down = "down"

    keyboard.Listener = Listener
    keyboard.Key = Key
    setattr(pynput, _SHIM_MARKER, True)
    setattr(keyboard, _SHIM_MARKER, True)
    pynput.keyboard = keyboard
    sys.modules["pynput"] = pynput
    sys.modules["pynput.keyboard"] = keyboard


_install_fake_pynput()

import capture  # noqa: E402  （必须在假 pynput 之后导入）
import server   # noqa: E402

from pynput import keyboard as fake_keyboard  # noqa: E402


class _FakeUser32:
    """只提供 Recorder._on_press 需要的两个符号，全部返回合成值。"""

    @staticmethod
    def GetForegroundWindow():
        return 1


class _SyntheticKey:
    def __init__(self, char):
        self.char = char


APPS = ["Visual Studio Code", "Windows Terminal", "Notepad"]
_state = {"app_idx": 0}


def _patch_win32_surface():
    """把前台窗口/IME 访问替换为进程内合成桩（不触碰真实桌面）。"""
    capture._user32 = _FakeUser32()

    def _fake_window_app(hwnd):
        return APPS[_state["app_idx"] % len(APPS)]

    capture._window_app = _fake_window_app
    capture.ime_strings = lambda hwnd=None: ("", "")


# 合成按键脚本：一段连贯的演示正文（多行、含空格/标点/退格修正/特殊键/IME 上屏），
# 用于同时展示正文、按键轨迹、统计与应用分布。
# 只在开头运行一遍，不循环回卷：此前脚本循环会把上一轮结尾的 "." 直接拼到
# 新一轮的 "The ..." 前面，截图中出现 ".The quick ..." 这种前导点与拼接痕迹。
SCRIPT = []
for ch in "Local keyboard capture demo. ":
    SCRIPT.append(("char", ch))
for ch in "Every keystroke stays on this machine, ":
    SCRIPT.append(("char", ch))
for ch in "and the recording is saved as Markdown.":
    SCRIPT.append(("char", ch))
SCRIPT.append(("key", fake_keyboard.Key.backspace))   # 退格修掉句号
SCRIPT.append(("char", "!"))
SCRIPT.append(("key", fake_keyboard.Key.enter))
for ch in "Pause, resume, search and stop all wait ":
    SCRIPT.append(("char", ch))
for ch in "for a server receipt before the page changes.":
    SCRIPT.append(("char", ch))
SCRIPT.append(("key", fake_keyboard.Key.enter))
SCRIPT.append(("special", fake_keyboard.Key.shift))
SCRIPT.append(("special", fake_keyboard.Key.left))
SCRIPT.append(("ime", "你好，世界"))
for ch in " —— 中文输入法上屏同样会被记录。":
    SCRIPT.append(("char", ch))
SCRIPT.append(("key", fake_keyboard.Key.enter))
for ch in "No upload, no network beyond 127.0.0.1.":
    SCRIPT.append(("char", ch))


def _dispatch(item):
    kind, payload = item
    # 所有合成输入都先经过与生产一致的录制/暂停门槛（Recorder._on_press 的
    # 前两行判定），避免演示驱动自己绕过暂停语义。
    if not server.rec.recording or server.rec.paused:
        return
    if kind == "char":
        capture.Recorder._on_press(server.rec, _SyntheticKey(payload))
    elif kind == "key":
        capture.Recorder._on_press(server.rec, payload)
    elif kind == "special":
        capture.Recorder._on_press(server.rec, payload)
    elif kind == "ime":
        # 真实路径是 IME 上屏后由 _add_text 写入；这里调用同一内核方法，
        # 但仍计入一次按键（与生产 _on_press 的 keystrokes 计数一致）。
        server.rec.stats["keystrokes"] += 1
        server.rec._add_text(payload, APPS[_state["app_idx"] % len(APPS)])


async def _typing_loop(stop_event, repeat=1, delay=0.0):
    """按脚本打演示正文；repeat>1 时用空行分隔多遍，绝不把上一遍结尾直接拼到
    下一遍开头（此前无限循环造成截图中出现前导点与拼接痕迹）。

    暂停时 _on_press 会按真实逻辑忽略，被忽略的脚本项不会补打——这与真实
    用户暂停期间不按键的语义一致。每打空一格换一个合成应用名，形成应用分布。
    """
    if delay > 0:
        # 给页面留出建立会话的时间，避免演示正文的前半段在页面订阅之前就打掉
        try:
            await asyncio.wait_for(stop_event.wait(), delay)
            return
        except asyncio.TimeoutError:
            pass
    for p in range(max(1, repeat)):
        if p:
            # 段落分隔：两个换行，保证正文结构清楚
            for _ in range(2):
                if stop_event.is_set():
                    return
                _dispatch(("key", fake_keyboard.Key.enter))
                await asyncio.sleep(0.12)
        for item in SCRIPT:
            if stop_event.is_set():
                return
            _dispatch(item)
            if item[0] == "char" and item[1] == " ":
                _state["app_idx"] += 1
            await asyncio.sleep(0.12)


def _free_or_fixed_port(preferred):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", preferred))
        return preferred
    except OSError:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def _require_port(port, what):
    """前端 HTML 里写死了 ws://127.0.0.1:8765，端口被占时必须明确失败，
    而不是静默换端口导致页面永远显示「未连接」。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
    except OSError as e:
        raise SystemExit(f"{what} 端口 {port} 已被占用（{e}）；请先结束占用进程再运行")
    finally:
        s.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--http-port", type=int, default=8011)
    ap.add_argument("--ws-port", type=int, default=8765)
    ap.add_argument("--record-dir", default=os.path.join(PROJECT_ROOT, ".work", "demo-recordings"))
    ap.add_argument("--stop-file", default=os.path.join(PROJECT_ROOT, ".work", "stop"))
    ap.add_argument("--repeat", type=int, default=3,
                    help="演示正文重复遍数（每遍之间以空行分隔，默认 3）")
    ap.add_argument("--typing-delay", type=float, default=0.0,
                    help="启动后延迟多少秒开始合成输入（便于先让页面建立会话，默认 0）")
    args = ap.parse_args()

    _patch_win32_surface()

    rec_dir = os.path.abspath(args.record_dir)
    if os.path.abspath(rec_dir) == os.path.abspath(server.REC_DIR):
        raise SystemExit("拒绝写入生产 recordings/ 目录")
    os.makedirs(rec_dir, exist_ok=True)
    server.REC_DIR = rec_dir

    http_port = _free_or_fixed_port(args.http_port)
    ws_port = args.ws_port
    _require_port(ws_port, "WebSocket")

    # 生产代码的 Origin 精确白名单，改为本次回环 HTTP 端口。
    server.HTTP_ORIGINS = (
        f"http://127.0.0.1:{http_port}",
        f"http://localhost:{http_port}",
    )

    httpd = server.ThreadingHTTPServer(("127.0.0.1", http_port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    async def runner():
        server.loop = asyncio.get_running_loop()
        server.rec.on_key = server._on_key   # 与生产 main() 相同的事件出口
        stop_event = asyncio.Event()
        typer = asyncio.create_task(_typing_loop(stop_event, args.repeat, args.typing_delay))
        # 与生产一致：启动即开始录制；不限时，避免演示过程中自动停止。
        server.start_recording(duration_override=0)
        print(json.dumps({
            "ready": True,
            "pid": os.getpid(),
            "http": f"http://127.0.0.1:{http_port}",
            "ws": f"ws://127.0.0.1:{ws_port}",
            "origins": list(server.HTTP_ORIGINS),
            "record_dir": rec_dir,
            "real_capture_started": False,
        }, ensure_ascii=False), flush=True)
        try:
            async with server.serve(server.ws_handler, "127.0.0.1", ws_port,
                                    origins=server.ws_origins()):
                while not os.path.exists(args.stop_file):
                    await asyncio.sleep(0.4)
        finally:
            stop_event.set()
            typer.cancel()
            if server.recording:
                server.save_markdown()
                server.recording = False
            httpd.shutdown()

    try:
        asyncio.run(runner())
    except KeyboardInterrupt:
        pass
    finally:
        print(json.dumps({"stopped": True, "record_dir": rec_dir}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
