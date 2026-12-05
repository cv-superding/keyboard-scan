# -*- coding: utf-8 -*-
"""发送生命周期窄回归：对应 v2 增量验收的四项直接问题。

1) 前驱等待与发送共用同一绝对截止，总时长不超过 SEND_TIMEOUT；
   低流量下单条卡住发送也能按期进入淘汰，不靠容量超限触发。
2) 淘汰清理有整体期限（关闭 + 取消 + 收尾共用 CLOSE_TIMEOUT）。
3) 默认任务调度下，handler 结束仍有在途广播投递时，清理任务持有链并完成取消；
   _forget 不提前丢弃链。
4) send_to 在途时被淘汰，其投递任务也被追踪与取消。

全部使用合成客户端与确定性上限；不启动真实捕获、不做网络压测。
"""
import asyncio
import json
import os
import shutil
import tempfile
import threading
import time

import server

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _StuckClient:
    """send 一直挂起直到被取消。"""

    def __init__(self):
        self.started = asyncio.Event()
        self.cancelled = False

    async def send(self, data):
        self.started.set()
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            self.cancelled = True
            raise

    async def close(self):
        return None


class _SlowCloseClient(_StuckClient):
    """close 自身也要耗时，用于验证整体清理期限。"""

    def __init__(self, close_delay):
        super().__init__()
        self.close_delay = close_delay
        self.close_cancelled = False

    async def close(self):
        try:
            await asyncio.sleep(self.close_delay)
        except asyncio.CancelledError:
            self.close_cancelled = True
            raise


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
        self.dir = tempfile.mkdtemp(prefix=".pytest-lifecycle-", dir=_PROJECT_ROOT)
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
        for ws, chain in list(server._SEND_CHAINS.items()):
            chain["closed"] = True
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


def _assert_no_capture():
    assert server.rec._listener is None
    bad = [t.name for t in threading.enumerate()
           if "pynput" in t.name.lower() or "listener" in t.name.lower()]
    assert not bad


def test_single_stuck_send_evicts_within_deadline(monkeypatch):
    """低流量：只有一条卡住发送，也按期淘汰，不靠容量超限。"""
    with _Env(monkeypatch) as env:
        monkeypatch.setattr(server, "SEND_TIMEOUT", 0.4)
        monkeypatch.setattr(server, "CLOSE_TIMEOUT", 0.4)
        monkeypatch.setattr(server, "BROADCAST_WAIT", 0.05)

        stuck = _StuckClient()
        good = _GoodClient()
        server.CLIENTS = {stuck, good}

        async def scenario():
            loop = asyncio.get_running_loop()
            t0 = loop.time()
            await server.broadcast({"action": "only-one"})
            # 不再发送第二条：只靠 deadline 定时器触发淘汰
            for _ in range(200):
                await asyncio.sleep(0.02)
                if stuck not in server.CLIENTS and stuck not in server._SEND_CHAINS:
                    break
            return loop.time() - t0, len(good.messages)

        elapsed, good_msgs = asyncio.run(scenario())

        # 0.4s 截止 + 0.4s 清理 + 余量
        assert elapsed < 1.5, f"单条卡住未按期淘汰：{elapsed:.2f}s"
        assert good_msgs >= 1
        _assert_no_capture()


class _FirstFastThenStuck:
    """第一条 send 正常耗时后返回；第二条 send 永久挂起（可被取消）。"""

    def __init__(self, first_delay):
        self.first_delay = first_delay
        self.calls = 0
        self.started = asyncio.Event()

    async def send(self, data):
        self.calls += 1
        if self.calls == 1:
            await asyncio.sleep(self.first_delay)
            return
        self.started.set()
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            raise

    async def close(self):
        return None


def test_prev_wait_and_send_share_one_deadline(monkeypatch):
    """前驱等待 + 发送共用同一绝对截止，而不是各取一份 SEND_TIMEOUT。

    构造：第一条 send 耗 0.35s 后成功；第二条在 0.5s 总预算内只剩约 0.15s。
    共用截止 → 约 0.5s 淘汰；各自独立 → 0.35 + 0.5 = 0.85s。
    """
    with _Env(monkeypatch) as env:
        monkeypatch.setattr(server, "SEND_TIMEOUT", 0.5)
        monkeypatch.setattr(server, "CLOSE_TIMEOUT", 0.3)
        monkeypatch.setattr(server, "BROADCAST_WAIT", 0.05)

        client = _FirstFastThenStuck(first_delay=0.35)
        server.CLIENTS = {client}

        async def scenario():
            loop = asyncio.get_running_loop()
            t0 = loop.time()
            first = asyncio.ensure_future(server.broadcast({"action": "a"}))
            # 等第一条真正进入 send
            for _ in range(100):
                await asyncio.sleep(0.005)
                if client.calls >= 1:
                    break
            second = asyncio.ensure_future(server.broadcast({"action": "b"}))
            await asyncio.gather(first, second)
            for _ in range(200):
                await asyncio.sleep(0.01)
                if client not in server._SEND_CHAINS and not server._BACKGROUND:
                    break
            return loop.time() - t0

        elapsed = asyncio.run(scenario())

        assert elapsed < 0.72, (
            f"前驱+发送未共用截止（独立预算约 0.85s）：{elapsed:.2f}s"
        )
        _assert_no_capture()


def test_evict_cleanup_has_overall_deadline(monkeypatch):
    """close 自身耗时也受 CLOSE_TIMEOUT 整体期限约束。"""
    with _Env(monkeypatch) as env:
        monkeypatch.setattr(server, "SEND_TIMEOUT", 0.2)
        monkeypatch.setattr(server, "CLOSE_TIMEOUT", 0.3)
        monkeypatch.setattr(server, "BROADCAST_WAIT", 0.05)

        slow = _SlowCloseClient(close_delay=5.0)  # close 远超 CLOSE_TIMEOUT
        server.CLIENTS = {slow}

        async def scenario():
            loop = asyncio.get_running_loop()
            t0 = loop.time()
            await server.broadcast({"action": "x"})
            for _ in range(200):
                await asyncio.sleep(0.02)
                if slow not in server._SEND_CHAINS and not server._BACKGROUND:
                    break
            return loop.time() - t0

        elapsed = asyncio.run(scenario())

        # 0.2 截止 + 0.3 清理，远小于 close 的 5s
        assert elapsed < 1.5, f"清理未受整体期限约束：{elapsed:.2f}s"
        _assert_no_capture()


def test_handler_exit_hands_chain_to_cleanup(monkeypatch):
    """handler 结束仍有在途投递：清理任务持有链并完成取消，不提前丢弃。"""
    with _Env(monkeypatch) as env:
        monkeypatch.setattr(server, "SEND_TIMEOUT", 2.0)
        monkeypatch.setattr(server, "CLOSE_TIMEOUT", 0.4)
        monkeypatch.setattr(server, "BROADCAST_WAIT", 0.05)

        stuck = _StuckClient()
        server.CLIENTS = {stuck}
        ws = _FakeWS([])

        async def scenario():
            server.loop = asyncio.get_running_loop()
            # 先登记一条会卡住的投递
            await server.broadcast({"action": "inflight"})
            await asyncio.wait_for(stuck.started.wait(), 2)
            chain = server._SEND_CHAINS.get(stuck)
            assert chain is not None and chain["pending"] >= 1
            # handler 结束时链仍有在途投递
            server._forget(stuck)
            # 关键断言：_forget 之后链仍可由清理任务取到（未被提前丢弃）
            held = server._SEND_CHAINS.get(stuck) is chain
            for _ in range(200):
                await asyncio.sleep(0.02)
                if stuck not in server._SEND_CHAINS and not server._BACKGROUND:
                    break
            return held, stuck.cancelled, stuck in server._SEND_CHAINS, len(server._BACKGROUND)

        held, cancelled, in_chains, bg = asyncio.run(scenario())

        assert held is True, "_forget 提前丢弃了仍有任务的链"
        assert cancelled is True, "在途投递未被取消"
        assert in_chains is False
        assert bg == 0
        _assert_no_capture()


def test_send_to_inflight_is_tracked_and_cancelled(monkeypatch):
    """send_to 在途时被淘汰：其投递任务也在链中并被取消。"""
    with _Env(monkeypatch) as env:
        monkeypatch.setattr(server, "SEND_TIMEOUT", 2.0)
        monkeypatch.setattr(server, "CLOSE_TIMEOUT", 0.4)

        stuck = _StuckClient()
        server.CLIENTS = {stuck}

        async def scenario():
            task = asyncio.ensure_future(server.send_to(stuck, '{"action":"direct"}'))
            await asyncio.wait_for(stuck.started.wait(), 2)
            chain = server._SEND_CHAINS.get(stuck)
            assert chain is not None
            tracked = [t for t in chain["tasks"] if not t.done()]
            # 关键断言：send_to 内部建立的专用投递子任务必须在链的 tasks 里，
            # 且它不是外层 send_to 任务本身（避免自取消/自等待）。
            assert tracked, "send_to 的投递未纳入追踪"
            assert task not in tracked, "不应把外层 send_to 任务塞进投递集合"
            inner = [t for t in tracked if t.get_coro().__name__ == "_deliver"]
            assert inner, "send_to 未创建被追踪的 _deliver 子任务"
            server._begin_evict(stuck, chain)
            for _ in range(200):
                await asyncio.sleep(0.02)
                if stuck not in server._SEND_CHAINS and not server._BACKGROUND:
                    break
            await asyncio.gather(task, return_exceptions=True)
            return stuck.cancelled, stuck in server._SEND_CHAINS

        cancelled, in_chains = asyncio.run(scenario())

        assert cancelled is True
        assert in_chains is False
        _assert_no_capture()


def test_deadline_timer_evicts_without_any_coroutine(monkeypatch):
    """截止定时器自身即可同步标记淘汰：不启动任何投递协程也能按期关闭。

    只调用 _reserve 登记一条投递，不执行 _deliver。若定时器确实登记，
    SEND_TIMEOUT 到点会同步把链标 closed 并移出 CLIENTS——完全由事件循环
    定时器驱动，不依赖任何协程响应取消。
    """
    with _Env(monkeypatch) as env:
        monkeypatch.setattr(server, "SEND_TIMEOUT", 0.2)
        monkeypatch.setattr(server, "CLOSE_TIMEOUT", 0.3)

        class _Idle:
            async def send(self, data):
                return None

            async def close(self):
                return None

        ws = _Idle()
        server.CLIENTS = {ws}

        async def scenario():
            ticket = server._reserve(ws)  # 登记但不投递
            assert ticket is not None
            chain = ticket["chain"]
            registered = ticket["timer"] is not None
            for _ in range(200):
                await asyncio.sleep(0.02)
                if chain["closed"]:
                    break
            closed = chain["closed"]
            for _ in range(200):
                await asyncio.sleep(0.02)
                if ws not in server._SEND_CHAINS and not server._BACKGROUND:
                    break
            if not ticket["mine"].done():
                ticket["mine"].set_result(None)
            return (registered, closed, ws in server.CLIENTS,
                    ws in server._SEND_CHAINS, len(server._BACKGROUND))

        registered, closed, in_clients, in_chains, bg = asyncio.run(scenario())

        assert registered is True, "未登记截止定时器"
        assert closed is True, "定时器到点未同步标记淘汰"
        assert in_clients is False
        assert in_chains is False
        assert bg == 0
        _assert_no_capture()
