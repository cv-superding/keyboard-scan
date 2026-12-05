# -*- coding: utf-8 -*-
"""停止/保存链回归测试（针对真实 server.do_stop / start_recording / ws_handler）。

覆盖 item14 的缺陷契约：
- 手动停止、限时停止、无定时器停止、重复停止、空缓冲停止；
- 旧定时任务取消后越过原到期点，不得停止/保存/广播新一轮；
- 旧会话的迟到定时回调（携带非当前句柄）不得停止新一轮；
- stopped 广播按客户端 fan-out，且请求方也收到；
- 最终 Markdown/TXT 写入本次合成缓冲；
- 保存失败不得被 do_stop 静默吞掉（异常可见性）；
- 全程使用 fail-closed 假 pynput（conftest 已注入），不启动真实捕获。

所有落盘路径限定在测试进程在项目根目录下自行创建、路径精确记录的临时目录；
teardown 只删除该目录。测试不使用 `except Exception: pass` 包裹被测路径。
"""
import asyncio
import os
import shutil
import tempfile
import threading

import server

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _FakeClient:
    """假 WebSocket 客户端：只记录广播，可设置 send 延迟以制造真实 await 让出。"""

    def __init__(self, delay=0.0):
        self.messages = []
        self.delay = delay

    async def send(self, data):
        if self.delay:
            await asyncio.sleep(self.delay)
        self.messages.append(data)


class _FakeWS:
    """假 WebSocket 连接：喂入合成控制消息并记录服务端回发。"""

    def __init__(self, incoming):
        self._incoming = list(incoming)
        self.sent = []

    async def send(self, data):
        self.sent.append(data)

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._incoming:
            return self._incoming.pop(0)
        raise StopAsyncIteration


class _Env:
    """隔离录制目录并复位 server 模块级状态。"""

    def __init__(self, monkeypatch):
        self.mp = monkeypatch
        self.dir = None

    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix=".pytest-stop-", dir=_PROJECT_ROOT)
        self.mp.setattr(server, "REC_DIR", self.dir)
        self.mp.setattr(server, "CLIENTS", set())
        self.mp.setattr(server, "recording", False)
        self.mp.setattr(server, "start_dt", None)
        self.mp.setattr(server, "out_file", None)
        self.mp.setattr(server, "cur_duration_ms", 0)
        self.mp.setattr(server, "duration_ms", 0)
        self.mp.setattr(server, "auto_stop_handle", None)
        self.mp.setattr(server, "loop", None)
        self.mp.setattr(server.rec, "recording", False)
        self.mp.setattr(server.rec, "paused", False)
        server.rec.reset()
        return self

    def __exit__(self, *exc):
        h = server.auto_stop_handle
        if h is not None:
            h.cancel()
        server.CLIENTS = set()
        server.recording = False
        server.rec.recording = False
        server.rec.paused = False
        server.auto_stop_handle = None
        shutil.rmtree(self.dir, ignore_errors=True)
        return False

    def files(self):
        return sorted(os.listdir(self.dir))

    def read(self, path):
        if not path or not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as f:
            return f.read()


def _seed(text):
    """注入合成缓冲与统计，不经过真实按键/IME/窗口。"""
    with server.rec.lock:
        server.rec.buffer = text
        server.rec.stats = server.rec._empty_stats()
        server.rec.stats["keystrokes"] = len(text)
        server.rec.stats["chars_added"] = len(text)


def _assert_no_capture():
    assert server.rec._listener is None
    bad = [
        t.name
        for t in threading.enumerate()
        if "pynput" in t.name.lower() or "listener" in t.name.lower()
    ]
    assert not bad, f"出现疑似捕获线程: {bad}"


def _stopped(messages):
    return [m for m in messages if '"stopped"' in m]


def test_manual_stop_saves_and_broadcasts(monkeypatch):
    with _Env(monkeypatch) as env:
        calls = {"save": 0}
        orig_save = server.save_markdown

        def save_spy():
            calls["save"] += 1
            return orig_save()

        monkeypatch.setattr(server, "save_markdown", save_spy)
        client = _FakeClient()
        server.CLIENTS = {client}

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=60_000)
            _seed("manual-final")
            out = server.out_file
            handle = server.auto_stop_handle
            calls["save"] = 0
            await server.do_stop(auto=False)
            return out, handle

        out, handle = asyncio.run(scenario())

        assert server.recording is False
        assert server.rec.recording is False
        assert server.rec.paused is False
        assert handle.cancelled() is True
        assert server.auto_stop_handle is None
        assert calls["save"] == 1
        assert "manual-final" in (env.read(out) or "")
        assert "manual-final" in (env.read(os.path.splitext(out)[0] + ".txt") or "")
        stopped = _stopped(client.messages)
        assert len(stopped) == 1
        assert '"auto": false' in stopped[0]
        _assert_no_capture()


def test_manual_stop_without_timer(monkeypatch):
    with _Env(monkeypatch) as env:
        client = _FakeClient()
        server.CLIENTS = {client}

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=0)
            assert server.auto_stop_handle is None
            _seed("no-timer")
            out = server.out_file
            await server.do_stop(auto=False)
            return out

        out = asyncio.run(scenario())

        assert server.recording is False
        assert "no-timer" in (env.read(out) or "")
        assert len(_stopped(client.messages)) == 1
        _assert_no_capture()


def test_auto_stop_timer_fires_and_saves(monkeypatch):
    with _Env(monkeypatch) as env:
        client = _FakeClient()
        server.CLIENTS = {client}
        task_errors = []

        async def scenario():
            loop = asyncio.get_running_loop()
            server.loop = loop

            def _handler(loop, context):
                task_errors.append(context.get("exception") or context.get("message"))

            loop.set_exception_handler(_handler)
            try:
                server.start_recording(duration_override=60)  # 60ms
                _seed("auto-final")
                out = server.out_file
                handle = server.auto_stop_handle
                await asyncio.sleep(0.3)
                return out, handle, loop.time()
            finally:
                loop.set_exception_handler(None)

        out, handle, now = asyncio.run(scenario())

        assert not task_errors, [f"{type(e).__name__}: {e}" for e in task_errors
                                 if isinstance(e, BaseException)]
        assert server.rec.recording is False
        assert server.auto_stop_handle is None
        assert handle.cancelled() is True or handle.when() <= now
        assert "auto-final" in (env.read(out) or "")
        stopped = _stopped(client.messages)
        assert len(stopped) == 1
        assert '"auto": true' in stopped[0]
        _assert_no_capture()


def test_repeat_stop_is_idempotent(monkeypatch):
    with _Env(monkeypatch) as env:
        calls = {"save": 0}
        orig_save = server.save_markdown

        def save_spy():
            calls["save"] += 1
            return orig_save()

        monkeypatch.setattr(server, "save_markdown", save_spy)
        client = _FakeClient()
        server.CLIENTS = {client}

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=0)
            _seed("repeat-final")
            calls["save"] = 0
            await server.do_stop(auto=False)
            await server.do_stop(auto=False)
            await server.do_stop(auto=True)

        asyncio.run(scenario())

        assert calls["save"] == 1
        assert len(_stopped(client.messages)) == 1
        _assert_no_capture()


def test_empty_buffer_stop_still_saves(monkeypatch):
    with _Env(monkeypatch) as env:
        client = _FakeClient()
        server.CLIENTS = {client}

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=0)
            out = server.out_file
            txt = os.path.splitext(out)[0] + ".txt"
            # 删除起始快照，确认停止会重写
            for p in (out, txt):
                if os.path.isfile(p):
                    os.remove(p)
            await server.do_stop(auto=False)
            return out, txt

        out, txt = asyncio.run(scenario())

        assert os.path.isfile(out)
        assert os.path.isfile(txt)
        assert env.read(txt) == ""
        assert len(_stopped(client.messages)) == 1
        _assert_no_capture()


def test_cancelled_old_timer_does_not_stop_new_session(monkeypatch):
    with _Env(monkeypatch) as env:
        client = _FakeClient()
        server.CLIENTS = {client}
        saves = {"n": 0}
        orig_save = server.save_markdown

        def save_spy():
            saves["n"] += 1
            return orig_save()

        monkeypatch.setattr(server, "save_markdown", save_spy)

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=1_500)  # A
            _seed("A-final")
            a_handle = server.auto_stop_handle

            await server.do_stop(auto=False)
            assert a_handle.cancelled() is True

            server.start_recording(duration_override=5_000)  # B
            _seed("B-final")
            b_handle = server.auto_stop_handle
            saves["n"] = 0
            before_broadcasts = len(client.messages)

            await asyncio.sleep(1.7)  # 越过 A 的原到期点
            return b_handle, before_broadcasts

        b_handle, before_broadcasts = asyncio.run(scenario())

        assert saves["n"] == 0
        assert len(client.messages) == before_broadcasts
        assert server.rec.recording is True
        assert server.rec.buffer == "B-final"
        assert server.auto_stop_handle is b_handle
        assert b_handle.cancelled() is False
        _assert_no_capture()


def test_stale_auto_handle_is_ignored(monkeypatch):
    """旧会话的迟到回调携带非当前句柄时，不得停止/保存/广播新一轮。"""
    with _Env(monkeypatch) as env:
        calls = {"save": 0}
        orig_save = server.save_markdown

        def save_spy():
            calls["save"] += 1
            return orig_save()

        monkeypatch.setattr(server, "save_markdown", save_spy)
        client = _FakeClient()
        server.CLIENTS = {client}

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=5_000)  # B
            _seed("B-guard")
            b_handle = server.auto_stop_handle
            calls["save"] = 0
            stale = object()  # 代表上一轮已触发回调携带的旧句柄
            await server.do_stop(auto=True, handle=stale)
            return b_handle

        b_handle = asyncio.run(scenario())

        assert server.rec.recording is True
        assert server.rec.buffer == "B-guard"
        assert server.auto_stop_handle is b_handle
        assert calls["save"] == 0
        assert _stopped(client.messages) == []
        _assert_no_capture()


def test_current_auto_handle_stops(monkeypatch):
    with _Env(monkeypatch) as env:
        client = _FakeClient()
        server.CLIENTS = {client}

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=5_000)
            _seed("current-handle")
            handle = server.auto_stop_handle
            out = server.out_file
            await server.do_stop(auto=True, handle=handle)
            return handle, out

        handle, out = asyncio.run(scenario())

        assert server.rec.recording is False
        assert handle.cancelled() is True
        assert "current-handle" in (env.read(out) or "")
        stopped = _stopped(client.messages)
        assert len(stopped) == 1 and '"auto": true' in stopped[0]
        _assert_no_capture()


def test_stopped_broadcast_fans_out(monkeypatch):
    with _Env(monkeypatch) as env:
        clients = [_FakeClient() for _ in range(3)]
        server.CLIENTS = set(clients)

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=0)
            _seed("fanout")
            await server.do_stop(auto=False)

        asyncio.run(scenario())

        for c in clients:
            assert len(_stopped(c.messages)) == 1
        _assert_no_capture()


def test_save_failure_is_visible_not_swallowed(monkeypatch):
    """do_stop 不捕获保存异常：失败必须向上抛出，且不得发出 stopped 广播。"""
    with _Env(monkeypatch) as env:
        client = _FakeClient()
        server.CLIENTS = {client}

        def broken_save():
            raise RuntimeError("synthetic save failure")

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=0)
            _seed("boom")
            monkeypatch.setattr(server, "save_markdown", broken_save)
            await server.do_stop(auto=False)

        try:
            asyncio.run(scenario())
        except RuntimeError as exc:
            assert "synthetic save failure" in str(exc)
        else:
            raise AssertionError("保存失败被静默吞掉，未向上抛出")

        assert _stopped(client.messages) == []
        _assert_no_capture()


def test_ws_handler_stop_reaches_real_boundary(monkeypatch):
    """真实 ws_handler 的 stop 分支：停止完成、保存、广播都到达。"""
    with _Env(monkeypatch) as env:
        client = _FakeClient()
        server.CLIENTS = {client}
        ws = _FakeWS(['{"action": "stop"}'])

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=0)
            _seed("ws-final")
            out = server.out_file
            await server.ws_handler(ws)
            return out

        out = asyncio.run(scenario())

        assert server.rec.recording is False
        assert "ws-final" in (env.read(out) or "")
        stopped = _stopped(client.messages)
        assert len(stopped) == 1 and '"auto": false' in stopped[0]
        _assert_no_capture()
