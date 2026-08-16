#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
睡莲 · 全局键盘输入记录器（后台自动保存版）
- 启动即自动开始全局键盘捕获（无需打开网页、无需点击开始）
- 捕获内核统一使用 capture.Recorder：与窗口版一致，
  支持中文输入法（IME）上屏记录、控制字符过滤、打字统计
- 支持暂停/继续（暂停期间不捕获，Web 界面同步状态）
- 按间隔自动把输入保存为 Markdown（含打字统计）+ 纯文本 TXT 到 recordings/ 目录，
  Ctrl+C 退出时再保存一次
- 仍可选开 http://127.0.0.1:8000 看实时界面（非必须，仅暴露前端页面）

运行：
  venv/Scripts/python.exe server.py                 # 不限时，后台一直记录
  venv/Scripts/python.exe server.py --duration 300  # 录制 300 秒后自动停止
  venv/Scripts/python.exe server.py --save-interval 10
无声后台（无控制台窗口）：venv/Scripts/pythonw.exe server.py
"""
import argparse
import asyncio
import json
import os
import threading
import time
from datetime import datetime
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

from websockets.asyncio.server import serve

from capture import Recorder, stats_markdown

PORT_WS = 8765
PORT_HTTP = 8000
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HTML_FILE = os.path.join(BASE_DIR, "keyboard-recorder.html")
HTML_NAME = os.path.basename(HTML_FILE)
REC_DIR = os.path.join(BASE_DIR, "recordings")

# ---- 运行时状态 ----
rec = Recorder()             # 统一捕获内核（缓冲 / 统计 / 暂停都在这里）
recording = False
start_dt = None
duration_ms = 0             # 命令行 --duration 指定的默认时长
cur_duration_ms = 0         # 本轮录制实际使用的时长（前端指定的优先）
save_interval = 5
auto_stop_handle = None
out_file = None             # 当前录制对应的 Markdown 文件路径
CLIENTS = set()
loop = None


def fmt_duration(sec):
    sec = int(sec)
    if sec < 60:
        return f"{sec} 秒"
    m, s = divmod(sec, 60)
    return f"{m} 分钟" if s == 0 else f"{m} 分 {s} 秒"


def _on_key(kind, value):
    """pynput 线程回调：把按键事件转发给所有 WebSocket 客户端。"""
    if loop is None or not CLIENTS:
        return
    msg = {"kind": kind}
    if value is not None:
        msg["value"] = value
    asyncio.run_coroutine_threadsafe(broadcast(msg), loop)


async def broadcast(msg):
    if CLIENTS:
        data = json.dumps(msg, ensure_ascii=False)
        await asyncio.gather(*[c.send(data) for c in list(CLIENTS)], return_exceptions=True)


def build_markdown():
    with rec.lock:
        text = rec.buffer
    stats = rec.stats_snapshot()
    cnt = len(text)
    elapsed = (datetime.now() - start_dt).total_seconds() if start_dt else 0
    md = (
        "# 键盘输入记录（全局捕获 · 自动保存）\n\n"
        "> 由「睡莲 · 全局键盘输入记录器」自动生成\n\n"
        "| 项目 | 内容 |\n"
        "| --- | --- |\n"
        "| 记录开始 | " + (start_dt.strftime("%Y-%m-%d %H:%M:%S") if start_dt else "-") + " |\n"
        "| 已用时长 | " + fmt_duration(elapsed) + " |\n"
        "| 字符数 | " + str(cnt) + " |\n" +
        stats_markdown(stats, elapsed) +
        "\n## 输入内容\n\n"
        # 用 4 个反引号围栏：录制内容里出现 ``` 时不会截断代码块
        "````text\n" + text + "\n````\n"
    )
    return md


def save_markdown():
    if not out_file:
        return
    try:
        with open(out_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(build_markdown())
        # 同步导出纯文本（只含正文，方便二次处理）
        txt_path = os.path.splitext(out_file)[0] + ".txt"
        with rec.lock:
            text = rec.buffer
        with open(txt_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    except Exception as e:
        print(f"[警告] 保存失败: {e}")


async def do_stop(auto):
    global recording
    if not recording:
        return
    recording = False
    rec.recording = False
    rec.paused = False
    if auto_stop_handle is not None:
        auto_stop_handle.cancel()
        auto_stop_handle = None
    save_markdown()
    print(f"[停止] 录制已{'到时' if auto else '手动'}结束，文件已保存：\n  {out_file}")
    await broadcast({"action": "stopped", "auto": bool(auto)})


def start_recording(duration_override=None):
    global recording, start_dt, out_file, cur_duration_ms, auto_stop_handle
    os.makedirs(REC_DIR, exist_ok=True)
    # 每轮独立会话：清空上一轮的缓冲与统计
    rec.reset()
    recording = True
    rec.recording = True
    start_dt = datetime.now()
    out_file = os.path.join(REC_DIR, "keyboard-recording-" + start_dt.strftime("%Y%m%d-%H%M%S") + ".md")
    # 前端指定的时长优先；未指定（如启动即录制）时用命令行 --duration
    if duration_override is None:
        cur_duration_ms = duration_ms
    else:
        try:
            cur_duration_ms = max(0, int(duration_override))
        except (TypeError, ValueError):
            cur_duration_ms = duration_ms
    save_markdown()
    if cur_duration_ms > 0:
        def _cb():
            asyncio.ensure_future(do_stop(auto=True))
        auto_stop_handle = loop.call_later(cur_duration_ms / 1000.0, _cb)
    print(f"[录制] 已开始，自动保存到：\n  {out_file}")


def reset_buffer():
    global start_dt, out_file
    rec.reset()
    start_dt = datetime.now()
    out_file = os.path.join(REC_DIR, "keyboard-recording-" + start_dt.strftime("%Y%m%d-%H%M%S") + ".md")
    save_markdown()


async def ws_handler(ws):
    CLIENTS.add(ws)
    try:
        await ws.send(json.dumps({"action": "connected"}))
        if recording:
            await ws.send(json.dumps({"action": "started", "duration": cur_duration_ms}))
            if rec.paused:
                await ws.send(json.dumps({"action": "paused"}))
        async for raw in ws:
            try:
                cmd = json.loads(raw)
            except Exception:
                continue
            action = cmd.get("action")
            if action == "start":
                if not recording:
                    start_recording(cmd.get("duration"))
                await ws.send(json.dumps({"action": "started", "duration": cur_duration_ms}))
            elif action == "stop":
                await do_stop(auto=False)
            elif action == "pause":
                # 切换暂停/继续；暂停期间内核不捕获按键
                if recording:
                    rec.paused = not rec.paused
                    await broadcast({"action": "paused" if rec.paused else "resumed"})
            elif action == "reset":
                # 录制中不允许 reset（与前端按钮状态一致），
                # 否则前端显示"等待中"而后端仍在录制，状态错乱
                if not recording:
                    reset_buffer()
                    # 广播给所有已连接客户端，保证多端状态一致
                    await broadcast({"action": "reset"})
    except Exception:
        pass
    finally:
        CLIENTS.discard(ws)


# ---- 自动保存线程 ----
def autosave_thread():
    while True:
        time.sleep(save_interval)
        if recording:
            save_markdown()


# ---- 托管前端 ----
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=BASE_DIR, **k)

    def do_GET(self):
        # 只提供前端页面，不暴露 recordings/ 等目录下的其他文件
        if self.path in ("/", "/index.html"):
            self.path = "/" + HTML_NAME
        elif self.path != "/" + HTML_NAME:
            self.send_error(404, "File Not Found")
            return
        return super().do_GET()

    def log_message(self, *a, **k):
        pass


def start_http():
    ThreadingHTTPServer(("127.0.0.1", PORT_HTTP), Handler).serve_forever()


async def main():
    global loop
    loop = asyncio.get_running_loop()

    rec.on_key = _on_key
    rec.start_capture()

    threading.Thread(target=start_http, daemon=True).start()
    threading.Thread(target=autosave_thread, daemon=True).start()

    # 启动即开始录制（核心：无需打开网页 / 无需点击）
    start_recording()

    print(f"[OK] 前端页面(可选): http://127.0.0.1:{PORT_HTTP}")
    print(f"[OK] WebSocket: ws://127.0.0.1:{PORT_WS}")
    print(f"[..] 已在后台自动记录。保存到 recordings/ ，每 {save_interval} 秒存盘一次。Ctrl+C 退出并保存。")

    async with serve(ws_handler, "127.0.0.1", PORT_WS):
        await asyncio.Future()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="睡莲 · 全局键盘输入记录器（后台自动保存）")
    parser.add_argument("--duration", type=int, default=0, help="录制秒数，0=不限时（默认）")
    parser.add_argument("--save-interval", type=int, default=5, help="自动保存间隔（秒，默认5）")
    args = parser.parse_args()
    duration_ms = args.duration * 1000
    save_interval = max(1, args.save_interval)

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        # 退出前做最终保存
        if recording:
            save_markdown()
            print(f"\n[退出] 已保存最终文件：\n  {out_file}")
        else:
            print("\n[退出] 已停止。")
