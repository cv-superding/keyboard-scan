# -*- coding: utf-8 -*-
"""有界投递回归：积压上限、发送期限、整链淘汰与引用释放。

全部使用合成客户端，不启动真实捕获、不做网络压测。核心断言：
- 队首永不放行但事件循环持续存活时，超过 MAX_PENDING_PER_CONN 的连接被淘汰；
- 被淘汰连接不再接受新登记，其链/任务/后台引用在期限内归零；
- 普通连接仍可正常停止并收到 stopped；
- handler 断开清理、失败/取消幂等、原有交错顺序不回归。
"""
import asyncio
import json
import os
import shutil
import tempfile
import threading

import server

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _StuckClient:
    """队首永不放行的客户端：send 一直挂起，直到被取消。"""

    def __init__(self):
        self.messages = []
        self.started = asyncio.Event()
        self.cancelled = False

    async def send(self, data):
        self.started.set()
        try:
            await asyncio.Future()  # 永不放行
        except asyncio.CancelledError:
            self.cancelled = True
            raise

    async def close(self):
        return None


class _GoodClient:
    def __init__(self):
        self.messages = []

    async def send(self, data):
        self.messages.append(json.loads(data))

    async def close(self):
        return None


class _FakeWS:
    def __init__(self, incoming=()):
        self._incoming = list(incoming)
        self.sent = []

    async def send(self, data):
        self.sent.append(json.loads(data))

    async def close(self):
        return None

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._incoming:
            return self._incoming.pop(0)
        raise StopAsyncIteration


class _Env:
    def __init__(self, monkeypatch):
        self.mp = monkeypatch
        self.dir = None

    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix=".pytest-bounds-", dir=_PROJECT_ROOT)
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
        server._SEND_CHAINS.clear()
        server._BACKGROUND.clear()
        return self

    def __exit__(self, *exc):
        h = server.auto_stop_handle
        if h is not None:
            h.cancel()
        for ws in list(server._SEND_CHAINS):
            server._SEND_CHAINS[ws]["closed"] = True
        server.CLIENTS = set()
        server.recording = False
        server.rec.recording = False
        server.rec.paused = False
        server.auto_stop_handle = None
        server._SEND_CHAINS.clear()
        for t in list(server._BACKGROUND):
            t.cancel()
        server._BACKGROUND.clear()
        shutil.rmtree(self.dir, ignore_errors=True)
        return False

    def read_file(self, path):
        if not path or not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as f:
            return f.read()


def _seed(text):
    with server.rec.lock:
        server.rec.buffer = text
        server.rec.stats = server.rec._empty_stats()
        server.rec.stats["keystrokes"] = len(text)
        server.rec.stats["chars_added"] = len(text)


def _assert_no_capture():
    assert server.rec._listener is None
    bad = [t.name for t in threading.enumerate()
           if "pynput" in t.name.lower() or "listener" in t.name.lower()]
    assert not bad


def test_backlog_over_limit_evicts_connection(monkeypatch):
    """队首永不放行，事件循环持续存活；超过小预算后连接被淘汰，引用归零。"""
    with _Env(monkeypatch) as env:
        monkeypatch.setattr(server, "MAX_PENDING_PER_CONN", 8)
        monkeypatch.setattr(server, "SEND_TIMEOUT", 0.5)
        monkeypatch.setattr(server, "CLOSE_TIMEOUT", 0.5)
        monkeypatch.setattr(server, "BROADCAST_WAIT", 0.05)

        stuck = _StuckClient()
        good = _GoodClient()
        server.CLIENTS = {stuck, good}

        async def scenario():
            # 第一条广播：stuck 的 send 卡住，good 正常
            await server.broadcast({"action": "tick"})
            await asyncio.wait_for(stuck.started.wait(), 2)
            # 持续广播，让 stuck 的积压超过 8
            for _ in range(30):
                await server.broadcast({"action": "tick"})
                await asyncio.sleep(0.01)
            # 让淘汰任务与后台投递完成
            for _ in range(200):
                await asyncio.sleep(0.02)
                if stuck not in server.CLIENTS and stuck not in server._SEND_CHAINS \
                        and not server._BACKGROUND:
                    break
            return {
                "in_clients": stuck in server.CLIENTS,
                "in_chains": stuck in server._SEND_CHAINS,
                "background": len(server._BACKGROUND),
                "good_msgs": len(good.messages),
            }

        out = asyncio.run(scenario())

        assert out["in_clients"] is False, "超限连接应已移出 CLIENTS"
        assert out["in_chains"] is False, "被淘汰连接的链应已释放"
        assert out["background"] == 0, f"后台任务应归零，实际 {out['background']}"
        assert out["good_msgs"] >= 1, "正常连接应持续收到广播"
        _assert_no_capture()


def test_evicted_connection_rejects_new_reservations(monkeypatch):
    """淘汰后同步登记必须被拒绝，且不增加 pending。"""
    with _Env(monkeypatch) as env:
        monkeypatch.setattr(server, "MAX_PENDING_PER_CONN", 2)
        monkeypatch.setattr(server, "SEND_TIMEOUT", 0.3)
        monkeypatch.setattr(server, "CLOSE_TIMEOUT", 0.3)
        monkeypatch.setattr(server, "BROADCAST_WAIT", 0.02)

        stuck = _StuckClient()
        server.CLIENTS = {stuck}

        async def scenario():
            await server.broadcast({"action": "tick"})
            await asyncio.wait_for(stuck.started.wait(), 2)
            for _ in range(10):
                await server.broadcast({"action": "tick"})
                await asyncio.sleep(0.01)
            for _ in range(100):
                await asyncio.sleep(0.02)
                if stuck not in server._SEND_CHAINS:
                    break
            # 淘汰后再次登记应返回 None
            rejected = server._reserve(stuck) is None
            return rejected

        assert asyncio.run(scenario()) is True
        _assert_no_capture()


def test_stuck_connection_does_not_block_stop(monkeypatch):
    """一条卡死连接不影响 do_stop 完成、保存与正常连接收到 stopped。"""
    with _Env(monkeypatch) as env:
        monkeypatch.setattr(server, "SEND_TIMEOUT", 0.4)
        monkeypatch.setattr(server, "CLOSE_TIMEOUT", 0.4)
        monkeypatch.setattr(server, "BROADCAST_WAIT", 0.1)

        stuck = _StuckClient()
        good = _GoodClient()
        server.CLIENTS = {stuck, good}
        ws = _FakeWS(['{"action": "stop"}'])

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=0)
            _seed("bounded-stop")
            out = server.out_file
            loop = asyncio.get_running_loop()
            t0 = loop.time()
            await asyncio.wait_for(server.ws_handler(ws), 3)
            return out, loop.time() - t0

        out, elapsed = asyncio.run(scenario())

        assert elapsed < 2.5, f"停止被卡死连接拖住：{elapsed:.2f}s"
        assert server.recording is False
        assert "bounded-stop" in (env.read_file(out) or "")
        assert any(m.get("action") == "stopped" for m in good.messages)
        assert any(m.get("action") == "stopped" for m in ws.sent)
        _assert_no_capture()


def test_handler_exit_cleans_chain(monkeypatch):
    """handler 结束时整链清理：CLIENTS 与 _SEND_CHAINS 均无残留。"""
    with _Env(monkeypatch) as env:
        ws = _FakeWS([])

        async def scenario():
            server.loop = asyncio.get_running_loop()
            await server.ws_handler(ws)
            for _ in range(100):
                await asyncio.sleep(0.01)
                if ws not in server._SEND_CHAINS and ws not in server.CLIENTS:
                    break
            return ws in server._SEND_CHAINS, ws in server.CLIENTS, len(server._BACKGROUND)

        in_chain, in_clients, bg = asyncio.run(scenario())

        assert in_chain is False
        assert in_clients is False
        assert bg == 0
        _assert_no_capture()


def test_evict_is_idempotent(monkeypatch):
    """重复淘汰只生效一次，不抛异常、不产生额外任务。"""
    with _Env(monkeypatch) as env:
        monkeypatch.setattr(server, "SEND_TIMEOUT", 0.2)
        monkeypatch.setattr(server, "CLOSE_TIMEOUT", 0.2)

        stuck = _StuckClient()
        server.CLIENTS = {stuck}

        async def scenario():
            server._reserve(stuck)
            server._begin_evict(stuck)
            server._begin_evict(stuck)
            server._begin_evict(stuck)
            for _ in range(100):
                await asyncio.sleep(0.02)
                if not server._BACKGROUND:
                    break
            return len(server._BACKGROUND)

        assert asyncio.run(scenario()) == 0
        _assert_no_capture()


def test_failing_send_evicts_only_that_connection(monkeypatch):
    """单条连接 send 抛错只淘汰它自己，其它连接照常收到。"""
    with _Env(monkeypatch) as env:
        class _Broken:
            def __init__(self):
                self.calls = 0

            async def send(self, data):
                self.calls += 1
                raise ConnectionError("synthetic")

            async def close(self):
                return None

        broken = _Broken()
        good = _GoodClient()
        server.CLIENTS = {broken, good}

        async def scenario():
            await server.broadcast({"action": "x"})
            for _ in range(100):
                await asyncio.sleep(0.01)
                if broken not in server.CLIENTS:
                    break
            return broken in server.CLIENTS, len(good.messages)

        in_clients, good_count = asyncio.run(scenario())

        assert in_clients is False
        assert good_count >= 1
        _assert_no_capture()
