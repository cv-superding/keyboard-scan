# -*- coding: utf-8 -*-
"""跨连接控制时序与状态快照回归（针对真实 server.ws_handler / do_stop / broadcast）。

核心反例（item14 阶段 A §4.3 的残余）：
    A 的停止广播在 await 让出（慢连接），另一连接此时开始新会话 B；
    若消息可并发写同一连接，旧 stopped 会晚于新 started 到达，前端误报“已停止”。
    本测试用可控 await 交错（不是让测试串行）真实构造该顺序，断言：
      - 同一连接上 stopped 必先于 started 到达；
      - 各客户端“最后已确认状态”与后台实际会话（B 在录制）一致。

另外覆盖：
    - connected 携带真实录制快照，且不提供开始时间（重连不能伪造完整时长）；
    - 新会话 started 广播给所有连接，并带 fresh=True；
    - 已在录制时重复 start 只回请求方且 fresh=False；
    - stopped 携带服务端保存结果（saved true/false），失败不伪报成功；
    - 慢连接不阻塞控制流程（广播有界等待），断线/发送异常不影响其它连接。

全部使用 fail-closed 假 pynput、合成缓冲、项目内隔离临时目录；不启动真实捕获。
"""
import asyncio
import json
import os
import shutil
import tempfile
import threading

import server

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _BlockingClient:
    """可阻塞的假客户端：block=True 时第一条 send 会挂起，直到 release()。"""

    def __init__(self, block=False):
        self.messages = []
        self.block = block
        self.entered = asyncio.Event()
        self.gate = asyncio.Event()
        self.released = False

    async def send(self, data):
        if self.block and not self.released:
            self.entered.set()
            await self.gate.wait()
            self.released = True
        self.messages.append(json.loads(data))

    def release(self):
        self.gate.set()

    def actions(self):
        return [m.get("action") for m in self.messages]


class _FakeWS:
    """假 WebSocket 连接：喂入合成控制消息，记录服务端单独回发。"""

    def __init__(self, incoming):
        self._incoming = list(incoming)
        self.sent = []
        self.entered = asyncio.Event()

    async def send(self, data):
        self.sent.append(json.loads(data))
        self.entered.set()

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._incoming:
            return self._incoming.pop(0)
        raise StopAsyncIteration


class _FailingClient:
    """模拟已断线的客户端：发送直接抛错。"""

    def __init__(self):
        self.attempts = 0

    async def send(self, data):
        self.attempts += 1
        raise ConnectionError("synthetic disconnect")


class _Env:
    def __init__(self, monkeypatch):
        self.mp = monkeypatch
        self.dir = None

    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix=".pytest-order-", dir=_PROJECT_ROOT)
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
        server._SEND_CHAINS.clear()
        shutil.rmtree(self.dir, ignore_errors=True)
        return False

    def files(self):
        return sorted(os.listdir(self.dir))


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
    assert not bad, f"出现疑似捕获线程: {bad}"


def _actions_of(client, action):
    return [m for m in client.messages if m.get("action") == action]


def test_stop_broadcast_blocked_then_new_session_keeps_order(monkeypatch):
    """A 停止广播被慢连接卡住 → B 开始新会话 → 放行；各端最后状态必须与后台一致。

    这是真实 ws_handler + 真实 do_stop + 真实 broadcast 的可控 await 交错，
    不是让测试串行执行。
    """
    with _Env(monkeypatch) as env:
        monkeypatch.setattr(server, "BROADCAST_WAIT", 5.0)  # 保持默认语义，慢连接真会卡住

        slow = _BlockingClient(block=True)
        fast = _BlockingClient()
        server.CLIENTS = {slow, fast}
        stop_ws = _FakeWS(['{"action": "stop"}'])
        start_ws = _FakeWS(['{"action": "start", "duration": 60000}'])

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=0)
            _seed("A-final")

            # 1) A 停止：广播先给慢连接，卡在其 send 内部
            stop_task = asyncio.ensure_future(server.ws_handler(stop_ws))
            await asyncio.wait_for(slow.entered.wait(), 5)

            # 2) 停止广播仍在 await 让出中，另一连接开始新会话 B
            assert server.recording is False
            start_task = asyncio.ensure_future(server.ws_handler(start_ws))
            # 让 start 分支完成 start_recording 与 started 的“发送登记”
            for _ in range(50):
                await asyncio.sleep(0)
                if server.recording:
                    break
            assert server.recording is True, "B 会话应已开始"
            _seed("B-final")

            # 3) 放行慢连接
            slow.release()
            await asyncio.wait_for(asyncio.gather(stop_task, start_task), 5)

        asyncio.run(scenario())

        # 后台确实在录制 B
        assert server.recording is True
        assert server.rec.buffer == "B-final"

        for client, name in ((slow, "slow"), (fast, "fast")):
            acts = [a for a in client.actions() if a in ("stopped", "started")]
            assert acts == ["stopped", "started"], (name, client.actions())
            # 最后已确认状态 = started（记录中），与后台 B 一致
            assert client.messages[-1]["action"] == "started", name
            assert client.messages[-1]["fresh"] is True, name

        # 停止回执如实带出保存结果
        stopped = _actions_of(slow, "stopped")[0]
        assert stopped["saved"] is True
        assert stopped["auto"] is False
        _assert_no_capture()


def test_slow_client_does_not_block_control(monkeypatch):
    """慢连接超过广播等待上限时，停止仍及时返回，其余连接照常收到。"""
    with _Env(monkeypatch) as env:
        monkeypatch.setattr(server, "BROADCAST_WAIT", 0.1)

        slow = _BlockingClient(block=True)
        fast = _BlockingClient()
        server.CLIENTS = {slow, fast}
        ws = _FakeWS(['{"action": "stop"}'])

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=0)
            _seed("slow-check")
            loop = asyncio.get_running_loop()
            t0 = loop.time()
            await asyncio.wait_for(server.ws_handler(ws), 2)
            elapsed = loop.time() - t0
            # 请求方（ws）必须收到 stopped
            assert [m["action"] for m in ws.sent][-1] == "stopped"
            return elapsed

        elapsed = asyncio.run(scenario())

        assert elapsed < 1.5, f"控制流程被慢连接拖住：{elapsed:.2f}s"
        assert _actions_of(fast, "stopped"), "快连接应已收到 stopped"
        assert server.recording is False
        _assert_no_capture()


def test_failing_client_does_not_break_others(monkeypatch):
    """一条连接发送抛错，不影响其它连接收到消息，也不抛出到控制路径。"""
    with _Env(monkeypatch) as env:
        broken = _FailingClient()
        good = _BlockingClient()
        server.CLIENTS = {broken, good}
        ws = _FakeWS(['{"action": "stop"}'])

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=0)
            _seed("failing")
            await server.ws_handler(ws)

        asyncio.run(scenario())

        assert broken.attempts >= 1
        assert _actions_of(good, "stopped")
        assert server.recording is False
        _assert_no_capture()


def test_connected_reports_real_state_without_start_time(monkeypatch):
    """connected 携带真实录制快照；不提供开始时间，避免重连伪造完整时长。"""
    with _Env(monkeypatch) as env:
        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=60000)
            server.rec.paused = True
            ws = _FakeWS([])
            await server.ws_handler(ws)
            return ws.sent

        sent = asyncio.run(scenario())

        assert sent[0]["action"] == "connected"
        assert sent[0]["recording"] is True
        assert sent[0]["paused"] is True
        assert sent[0]["duration"] == 60000
        assert "start" not in sent[0] and "started_at" not in sent[0]
        # 随后补发 started(fresh=False) 与 paused
        assert sent[1] == {"action": "started", "duration": 60000, "fresh": False}
        assert sent[2]["action"] == "paused"
        _assert_no_capture()


def test_connected_when_idle(monkeypatch):
    with _Env(monkeypatch) as env:
        async def scenario():
            server.loop = asyncio.get_running_loop()
            ws = _FakeWS([])
            await server.ws_handler(ws)
            return ws.sent

        sent = asyncio.run(scenario())

        assert sent == [{
            "action": "connected", "recording": False, "paused": False, "duration": 0,
        }]
        _assert_no_capture()


def test_start_broadcasts_fresh_session(monkeypatch):
    """新会话 started 广播给所有连接并带 fresh=True；请求方也收到。"""
    with _Env(monkeypatch) as env:
        a = _BlockingClient()
        b = _BlockingClient()
        server.CLIENTS = {a, b}
        ws = _FakeWS(['{"action": "start", "duration": 30000}'])

        async def scenario():
            server.loop = asyncio.get_running_loop()
            await server.ws_handler(ws)
            return ws.sent

        sent = asyncio.run(scenario())

        for client in (a, b):
            started = _actions_of(client, "started")
            assert len(started) == 1
            assert started[0]["fresh"] is True
            assert started[0]["duration"] == 30000
        # 请求方：connected 后收到广播的 started
        assert [m["action"] for m in sent] == ["connected", "started"]
        assert sent[-1]["fresh"] is True
        assert server.recording is True
        _assert_no_capture()


def test_repeat_start_does_not_reset_other_pages(monkeypatch):
    """已在录制时重复 start：只回请求方，fresh=False，不广播、不新建会话。"""
    with _Env(monkeypatch) as env:
        other = _BlockingClient()
        server.CLIENTS = {other}
        ws = _FakeWS(['{"action": "start", "duration": 5000}'])

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=5000)
            out_before = server.out_file
            await server.ws_handler(ws)
            return out_before

        out_before = asyncio.run(scenario())

        assert server.out_file == out_before, "重复 start 不得新建会话文件"
        assert _actions_of(other, "started") == [], "不得向其它页面广播新会话"
        assert ws.sent[0]["action"] == "connected"
        assert ws.sent[1]["action"] == "started"
        assert ws.sent[1]["fresh"] is False
        _assert_no_capture()


def test_stopped_reports_save_failure(monkeypatch):
    """保存失败时 stopped 必须带 saved=False，不得伪报成功。"""
    with _Env(monkeypatch) as env:
        client = _BlockingClient()
        server.CLIENTS = {client}
        ws = _FakeWS(['{"action": "stop"}'])

        async def scenario():
            server.loop = asyncio.get_running_loop()
            server.start_recording(duration_override=0)
            _seed("will-fail")
            monkeypatch.setattr(server, "save_markdown", lambda: False)
            await server.ws_handler(ws)

        asyncio.run(scenario())

        stopped = _actions_of(client, "stopped")
        assert len(stopped) == 1
        assert stopped[0]["saved"] is False
        _assert_no_capture()


def test_save_markdown_returns_false_on_error(monkeypatch):
    """save_markdown 失败返回 False，而不是静默吞掉并声称成功。"""
    with _Env(monkeypatch) as env:
        server.start_recording(duration_override=0)
        _seed("x")

        def boom():
            raise OSError("synthetic disk error")

        monkeypatch.setattr(server, "build_markdown", boom)
        assert server.save_markdown() is False
        _assert_no_capture()


def test_send_chain_is_released_after_delivery(monkeypatch):
    """正常投递完成后按连接清理顺序链，避免长跑进程累积。

    生产路径中 ws_handler 先把连接加入 CLIENTS 再 send_to；这里同样加入，
    以匹配 _reserve 的“仅向已登记连接投递”准入。
    """
    with _Env(monkeypatch) as env:
        client = _BlockingClient()
        server.CLIENTS = {client}

        async def scenario():
            server.loop = asyncio.get_running_loop()
            await server.send_to(client, '{"action": "x"}')
            return dict(server._SEND_CHAINS)

        chains = asyncio.run(scenario())

        assert chains == {}
        assert client.messages == [{"action": "x"}]
        _assert_no_capture()
