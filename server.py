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

# ---- WebSocket Origin 允许列表 ----
# 仅允许由本机 HTTP 页面（http://127.0.0.1:8000 / http://localhost:8000）
# 发起的浏览器连接，防御跨站 WebSocket 劫持（CSWSH）。
# 注意：Origin 是浏览器侧的跨站防护，不是本机程序的身份认证——
# 不带 Origin 的本机 CLI 客户端仍可连接（列表中的 None 即为此用途）。
HTTP_ORIGINS = (
    f"http://127.0.0.1:{PORT_HTTP}",
    f"http://localhost:{PORT_HTTP}",
)


def ws_origins():
    """返回 serve(origins=...) 使用的精确 Origin 允许列表。

    只做精确字符串匹配（不使用正则/通配）；None 仅代表“缺少 Origin 头”，
    用于兼容本机 CLI 客户端，并不等于已认证。
    """
    return [*HTTP_ORIGINS, None]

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


# ---- 按连接的消息顺序保护（有界投递） ----
# 问题：do_stop 在 await broadcast 处让出后，另一连接可能已开始新会话并发出
# started；若两条消息并发写同一连接，慢连接上旧的 stopped 会晚于新的 started
# 到达，前端于是误报“已停止”（跨连接时序残余）。
# 做法：每条连接维护一条“发送链”。投递顺序在**调用时同步登记**（_reserve 不做
# 任何 await），发送本身异步等待前一条完成。因此同一连接上消息到达顺序 ==
# 服务端发起顺序，且慢连接只拖慢它自己，不阻塞其它连接或控制逻辑。
#
# 有界保证（每连接独立）：
#   1) 待投递积压 MAX_PENDING_PER_CONN：超过即淘汰，不再登记新消息；
#   2) 每条投递在**登记时**记录绝对截止（登记时刻 + SEND_TIMEOUT）。等待前驱
#      与实际发送**共用这一份剩余预算**，两者相加不会超过该截止；
#   3) 截止由事件循环定时器 `loop.call_at` 同步触发淘汰，不依赖发送协程
#      响应取消，因此“到点即淘汰”与发送是否配合无关；
#   4) 淘汰清理有整体期限 CLOSE_TIMEOUT（关闭 + 取消 + 收尾共用一个截止）。
# 这里不使用线程锁，也不跨连接持锁，避免慢连接/重入导致死锁。
_SEND_CHAINS = {}

# 广播等待单条连接的上限（秒）：只影响控制流程的等待预算，不是单条发送期限。
BROADCAST_WAIT = 2.0
# 每条连接允许排队的待发送消息数。按键事件很小（一条 JSON 约几十字节），
# 256 条约几十 KB，足以吸收正常突发；持续积压说明对端已不消费，应淘汰。
MAX_PENDING_PER_CONN = 256
# 单条投递从登记到完成的绝对期限。本服务只监听 127.0.0.1，5s 远高于回环正常
# 往返；它必须小于心跳的 20s，才能在心跳判死之前先淘汰卡死连接。
SEND_TIMEOUT = 5.0
# 淘汰清理的整体期限：关闭连接 + 取消在途投递 + 等待收尾共用这一个截止。
CLOSE_TIMEOUT = 2.0

_BACKGROUND = set()


def _new_chain():
    return {"tail": None, "pending": 0, "closed": False, "tasks": set()}


def _reserve(ws):
    """同步登记一条待发送消息，返回 ticket 或 None。

    必须在任何 await 之前调用；调用顺序即投递顺序。
    ticket 记录 prev/mine/chain/deadline/timer，deadline 是**绝对截止**。
    连接已被淘汰或积压超限时返回 None，调用方不得再向它发送。
    """
    # 只向仍在 CLIENTS 中的连接登记。淘汰会同步把连接移出 CLIENTS，
    # 因此淘汰后即使链已被回收，也不会被重新登记（防重新挂回）。
    if ws not in CLIENTS:
        return None
    chain = _SEND_CHAINS.get(ws)
    if chain is None:
        chain = _new_chain()
        _SEND_CHAINS[ws] = chain
    if chain["closed"]:
        return None
    if chain["pending"] >= MAX_PENDING_PER_CONN:
        _begin_evict(ws, chain)  # 积压超限：幂等淘汰，禁止新登记
        return None
    loop = asyncio.get_running_loop()
    prev = chain["tail"]
    mine = loop.create_future()
    chain["tail"] = mine
    chain["pending"] += 1
    deadline = loop.time() + SEND_TIMEOUT
    # 到点由事件循环同步淘汰，不等待发送协程确认取消。
    timer = loop.call_at(deadline, _on_deadline, ws, chain, mine)
    return {"prev": prev, "mine": mine, "chain": chain,
            "deadline": deadline, "timer": timer}


def _on_deadline(ws, chain, mine):
    """登记截止到点：该条仍未完成即同步淘汰（不依赖发送响应取消）。"""
    if mine.done():
        return
    _begin_evict(ws, chain)


def _begin_evict(ws, chain=None):
    """同步标记淘汰并调度清理。幂等：重复调用只生效一次。

    必须在事件循环线程调用。只做同步状态变更（禁止新登记、移出 CLIENTS），
    关闭与任务回收交给 _evict 异步完成，避免在控制路径里 await。
    chain 由调用方显式传入并交给清理任务持有，避免 _forget 提前丢弃后
    清理任务取不到在途投递的所有权。
    """
    if chain is None:
        chain = _SEND_CHAINS.get(ws)
    if chain is None:
        CLIENTS.discard(ws)
        return
    if chain["closed"]:
        return
    chain["closed"] = True
    CLIENTS.discard(ws)
    task = asyncio.get_running_loop().create_task(_evict(ws, chain))
    _BACKGROUND.add(task)
    task.add_done_callback(_reap)


def _finalize_chain(ws, chain):
    """在投递任务结束时尝试收尾：只有确无在途任务才删除链。

    未完成任务保留在 chain["tasks"] 中继续可追踪，不冒充已释放。
    """
    if _SEND_CHAINS.get(ws) is not chain:
        return
    for t in list(chain["tasks"]):
        if t.done():
            chain["tasks"].discard(t)
    leftover = [t for t in chain["tasks"] if not t.done()]
    if leftover:
        chain["pending"] = len(leftover)
        return
    chain["pending"] = 0
    _SEND_CHAINS.pop(ws, None)


async def _evict(ws, chain):
    """关闭被淘汰连接，并取消/等待它整条发送链的任务。

    关闭、取消与等待共用一个整体截止 CLOSE_TIMEOUT，而不是给无界 gather
    再套一层 wait_for。关闭失败或超时时，回落到 websockets 自带的传输终止
    路径 `transport.abort()`（`Connection.close` 在自身 close_timeout 到点时
    也走这条路径），确保 TCP 连接被真实解除。
    到截止仍未结束的任务保留追踪，如实记为待收尾，不清零冒充已释放。
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + CLOSE_TIMEOUT

    def _abort_transport():
        transport = getattr(ws, "transport", None)
        if transport is not None:
            try:
                transport.abort()
            except Exception:
                pass

    try:
        remaining = deadline - loop.time()
        try:
            if remaining > 0:
                await asyncio.wait_for(ws.close(), remaining)
            else:
                _abort_transport()
        except BaseException:
            # 关闭超时/被取消/异常：用传输终止兜底，不让 close 卡住清理
            _abort_transport()
        tasks = [t for t in list(chain["tasks"]) if not t.done()]
        for t in tasks:
            t.cancel()
        if tasks:
            remaining = deadline - loop.time()
            if remaining > 0:
                await asyncio.wait(tasks, timeout=remaining)
    finally:
        for t in list(chain["tasks"]):
            if t.done():
                chain["tasks"].discard(t)
        leftover = [t for t in chain["tasks"] if not t.done()]
        for t in leftover:
            # 极端不合作任务：保留追踪，结束时再尝试收尾
            t.add_done_callback(lambda _t, w=ws, c=chain: _finalize_chain(w, c))
        if leftover:
            chain["pending"] = len(leftover)
        else:
            chain["pending"] = 0
            if _SEND_CHAINS.get(ws) is chain:
                _SEND_CHAINS.pop(ws, None)


async def _deliver(ws, data, ticket):
    """按登记顺序投递一条消息，等待前驱与发送共用同一绝对截止。"""
    prev, mine, chain, deadline, timer = (
        ticket["prev"], ticket["mine"], ticket["chain"],
        ticket["deadline"], ticket["timer"],
    )
    try:
        if chain["closed"]:
            return
        if prev is not None:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                _begin_evict(ws, chain)
                return
            try:
                await asyncio.wait_for(asyncio.shield(prev), remaining)
            except asyncio.TimeoutError:
                _begin_evict(ws, chain)
                return
            except Exception:
                pass  # 前一条失败：本条仍需判断是否已被淘汰
        if chain["closed"]:
            return
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            _begin_evict(ws, chain)
            return
        await asyncio.wait_for(ws.send(data), remaining)
    except asyncio.CancelledError:
        _begin_evict(ws, chain)
        raise
    except asyncio.TimeoutError:
        _begin_evict(ws, chain)
    except Exception:
        _begin_evict(ws, chain)  # 发送失败/连接已关闭：淘汰该连接
    finally:
        timer.cancel()
        if not mine.done():
            mine.set_result(None)
        if chain["pending"] > 0:
            chain["pending"] -= 1
        if chain["pending"] <= 0 and not chain["closed"] and _SEND_CHAINS.get(ws) is chain:
            _SEND_CHAINS.pop(ws, None)


def _forget(ws):
    """连接处理结束时回收：把链的所有权交给清理任务，不提前丢弃。

    仍有在途投递时委托 _begin_evict（清理任务持有该链并负责最终删除）；
    否则直接删除。已关闭的链由 _evict 负责删除，这里不重复 pop。
    """
    chain = _SEND_CHAINS.get(ws)
    if chain is None:
        return
    if chain["closed"]:
        return  # 删除责任在 _evict
    if chain["pending"] > 0:
        _begin_evict(ws, chain)
        return
    if _SEND_CHAINS.get(ws) is chain:
        _SEND_CHAINS.pop(ws, None)


def _track(chain, task):
    """把投递任务记入链，便于淘汰时统一取消/等待。"""
    chain["tasks"].add(task)

    def _done(t):
        chain["tasks"].discard(t)

    task.add_done_callback(_done)
    return task


async def _deliver_tracked(ws, data):
    """登记 + 建专用投递子任务 + 追踪 + await；send_to 与 broadcast 共用。"""
    ticket = _reserve(ws)
    if ticket is None:
        return
    task = asyncio.ensure_future(_deliver(ws, data, ticket))
    _track(ticket["chain"], task)
    await task


async def send_to(ws, data):
    """向单条连接发送，保持该连接上的消息顺序。"""
    await _deliver_tracked(ws, data)


async def broadcast(msg):
    """向所有连接广播；单连接慢不阻塞控制，但该连接内部顺序不变。"""
    clients = list(CLIENTS)
    if not clients:
        return
    data = json.dumps(msg, ensure_ascii=False)
    # 同步登记全部连接：登记顺序即本消息在各连接上的投递顺序
    tasks = []
    for ws in clients:
        ticket = _reserve(ws)
        if ticket is None:
            continue
        task = asyncio.ensure_future(_deliver(ws, data, ticket))
        tasks.append(_track(ticket["chain"], task))
    if not tasks:
        return
    done, pending = await asyncio.wait(tasks, timeout=BROADCAST_WAIT)
    # 未完成的投递留在后台按链继续；保留引用避免任务被回收。
    for task in pending:
        _BACKGROUND.add(task)
        task.add_done_callback(_reap)
    for task in done:
        _reap(task)


def _reap(task):
    """回收后台任务：丢弃引用并取走异常（不向上抛出）。"""
    _BACKGROUND.discard(task)
    if not task.cancelled():
        task.exception()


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
    """把当前缓冲写入 .md 与 .txt，返回是否两文件都写入成功。

    失败时不抛出（避免自动保存线程崩溃），但必须如实返回 False，
    让调用方（尤其是停止广播）能明确告诉前端“保存结果未确认”，
    而不是把停止当成保存成功。
    """
    if not out_file:
        return False
    try:
        with open(out_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(build_markdown())
        # 同步导出纯文本（只含正文，方便二次处理）
        txt_path = os.path.splitext(out_file)[0] + ".txt"
        with rec.lock:
            text = rec.buffer
        with open(txt_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return True
    except Exception as e:
        print(f"[警告] 保存失败: {e}")
        return False


async def do_stop(auto, handle=None):
    global recording, auto_stop_handle
    if not recording:
        return
    # 定时回调会携带自己所属的句柄。若它已不是当前句柄，说明是上一轮录制的
    # 迟到回调（回调已入队、新会话已开始），不得停止/保存/广播新一轮录制。
    if auto and handle is not None and handle is not auto_stop_handle:
        return
    # 状态切换与 stopped 的“发送登记”之间不得有 await：
    # 这样新会话只能在 stopped 已登记投递之后开始，同一连接上不会出现
    # started 先于 stopped 到达（旧停止覆盖新会话状态）。
    recording = False
    rec.recording = False
    rec.paused = False
    if auto_stop_handle is not None:
        auto_stop_handle.cancel()
        auto_stop_handle = None
    saved = save_markdown()
    print(f"[停止] 录制已{'到时' if auto else '手动'}结束，"
          f"{'文件已保存' if saved else '保存结果未确认'}：\n  {out_file}")
    await broadcast({"action": "stopped", "auto": bool(auto), "saved": bool(saved)})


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
        # 回调必须携带“自己所属”的句柄：句柄在 call_later 返回后才知道，
        # 用 cell 中转，确保 do_stop 能识别出这是旧会话的迟到回调。
        cell = {}

        def _cb():
            asyncio.ensure_future(do_stop(auto=True, handle=cell.get("h")))

        h = loop.call_later(cur_duration_ms / 1000.0, _cb)
        cell["h"] = h
        auto_stop_handle = h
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
        # 所有发往该连接的消息都走 send_to，与服务端广播共用同一条顺序链，
        # 避免“新连接的 started”抢在“上一会话的 stopped”之前到达。
        # connected 携带当前真实状态，让页面不必靠超时猜测后台是否在录制。
        # 注意：这里没有开始时间——重连的页面不能据此伪造完整录制时长。
        await send_to(ws, json.dumps({
            "action": "connected",
            "recording": bool(recording),
            "paused": bool(rec.paused) if recording else False,
            "duration": cur_duration_ms,
        }))
        if recording:
            await send_to(ws, json.dumps({
                "action": "started", "duration": cur_duration_ms, "fresh": False,
            }))
            if rec.paused:
                await send_to(ws, json.dumps({"action": "paused"}))
        async for raw in ws:
            try:
                cmd = json.loads(raw)
            except Exception:
                continue
            action = cmd.get("action")
            if action == "start":
                if not recording:
                    start_recording(cmd.get("duration"))
                    # 新会话广播给所有连接：否则其它页面只收到过期的 stopped，
                    # 会一直显示“已停止”，与后台实际录制不一致。
                    await broadcast({
                        "action": "started", "duration": cur_duration_ms, "fresh": True,
                    })
                else:
                    # 已在录制：只回复请求方，并明确这不是新会话（fresh=False），
                    # 页面不得据此把本地计时从零重新算起。
                    await send_to(ws, json.dumps({
                        "action": "started", "duration": cur_duration_ms, "fresh": False,
                    }))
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
        _forget(ws)


# ---- 自动保存线程 ----
def autosave_thread():
    while True:
        time.sleep(save_interval)
        if recording:
            save_markdown()


# ---- 托管前端 ----
# 仅这些精确路径可被 HTTP 提供；GET/HEAD 共用同一判定。
PAGE_PATHS = frozenset({"/", "/index.html", "/" + HTML_NAME})


def is_allowed_page_path(path):
    """判断请求路径是否指向白名单页面（纯字符串判定，不触碰文件系统）。

    只接受与白名单完全相等的路径；查询串、尾斜杠、百分号编码、反斜杠、
    点段、重复斜杠等任何路径别名一律拒绝，避免静态文件解析带来的绕过。
    该判定必须先于文件读取/目录枚举执行。
    """
    return path in PAGE_PATHS


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=BASE_DIR, **k)

    def _reject_unless_page(self):
        """准入检查：必须在读取文件、枚举目录或发送元数据之前执行。"""
        if is_allowed_page_path(self.path):
            # 统一重写为规范路径，静态处理器只会看到这一个文件名
            self.path = "/" + HTML_NAME
            return True
        self.send_error(404, "File Not Found")
        return False

    def do_GET(self):
        # 只提供前端页面，不暴露 recordings/ 等目录下的其他文件
        if not self._reject_unless_page():
            return
        return super().do_GET()

    def do_HEAD(self):
        # HEAD 与 GET 共用同一白名单；允许的页面返回状态/头但不带正文
        if not self._reject_unless_page():
            return
        return super().do_HEAD()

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

    # 只接受受信 HTTP 页面来源的浏览器连接（防御跨站 WebSocket 劫持）；
    # 无 Origin 的本机 CLI 客户端仍可连接（None），但这不代表已认证。
    async with serve(ws_handler, "127.0.0.1", PORT_WS, origins=ws_origins()):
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
