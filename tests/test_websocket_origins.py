# -*- coding: utf-8 -*-
"""WebSocket Origin 白名单回归测试（针对真实 server 模块与真实 serve 配置）。

覆盖：
- websockets 官方 serve(origins=...) API 可用（不绑定具体版本号）；
- 两个精确允许 Origin 与「无 Origin 的本机 CLI 客户端」可完成握手并收到 connected；
- null / 空值 / 恶意域 / 子域伪装 / 错误端口 / 错误协议 / 带路径 /
  重复 Origin / 单头多值 Origin 等必须收到明确的握手 HTTP 400/403；
- 被拒绝的请求不进入业务 handler、不注册广播、不触发任何控制操作；
- 拒绝后合法客户端仍可正常连接。

正负例严格分离：正例遇到任何异常即失败；负例必须是明确的握手拒绝
（InvalidStatus 400/403），超时、服务故障、handler 崩溃等其它异常一律使测试失败，
不会被误判为“安全拒绝”。

所有服务只绑定 127.0.0.1 的临时端口，超时有界，连接由上下文管理器关闭；
不发起任何外部网络请求，不启动捕获/GUI/tray。
"""
import asyncio
import inspect

import pytest
import websockets
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import InvalidStatus

import server


def test_serve_supports_origins_api():
    """校验实际安装的 websockets 提供 serve(origins=...) 精确白名单能力。

    不绑定具体版本号（仓库未固定版本）；只断言官方 API 形状与项目白名单内容。
    """
    # 记录实际运行版本，但不作为通过条件
    assert isinstance(websockets.__version__, str) and websockets.__version__
    params = inspect.signature(serve).parameters
    assert "origins" in params
    assert params["origins"].default is None

    origins = server.ws_origins()
    assert origins == ["http://127.0.0.1:8000", "http://localhost:8000", None]
    assert origins[-1] is None
    assert all(isinstance(o, str) or o is None for o in origins)


def test_origins_are_derived_from_http_listener():
    """两个允许 Origin 必须与实际 HTTP 监听端口一致，且仅这两个 host。"""
    assert server.PORT_HTTP == 8000
    assert f"http://127.0.0.1:{server.PORT_HTTP}" in server.HTTP_ORIGINS
    assert f"http://localhost:{server.PORT_HTTP}" in server.HTTP_ORIGINS
    assert len(server.HTTP_ORIGINS) == 2
    for origin in server.HTTP_ORIGINS:
        assert origin.startswith("http://")
        assert "*" not in origin


class _WsEnv:
    """在临时端口上以真实 server.ws_handler + server.ws_origins() 启动服务。"""

    def __init__(self):
        self.port = None

    async def __aenter__(self):
        server.CLIENTS.clear()
        server.recording = False
        self._ctx = serve(
            server.ws_handler, "127.0.0.1", 0, origins=server.ws_origins()
        )
        self.srv = await self._ctx.__aenter__()
        self.port = self.srv.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *exc):
        server.CLIENTS.clear()
        await self._ctx.__aexit__(*exc)


async def _expect_connected(port, **kwargs):
    """正例：必须完成握手并收到业务 handler 的首条 connected 消息。

    任何异常（含超时、连接失败）都直接抛出，使测试失败。
    """
    async with connect(
        f"ws://127.0.0.1:{port}",
        open_timeout=5,
        close_timeout=5,
        **kwargs,
    ) as ws:
        first = await asyncio.wait_for(ws.recv(), 5)
    assert '"connected"' in first, first
    return first


async def _expect_rejected(port, expected_status, **kwargs):
    """负例：必须是明确的握手拒绝（InvalidStatus 且状态码匹配）。

    其它异常（超时、服务故障、handler 崩溃等）不算拒绝，直接让测试失败。
    """
    try:
        async with connect(
            f"ws://127.0.0.1:{port}",
            open_timeout=5,
            close_timeout=5,
            **kwargs,
        ) as ws:
            first = await asyncio.wait_for(ws.recv(), 5)
    except InvalidStatus as exc:
        assert exc.response.status_code == expected_status, (
            f"期望握手拒绝 {expected_status}，实际 {exc.response.status_code}"
        )
        return exc
    pytest.fail(
        f"期望握手拒绝 {expected_status}，但连接成功并收到 {first!r}"
    )


def _run(coro):
    return asyncio.run(coro)


async def _wait_clients_empty(timeout=5):
    """等待服务端 handler 的 finally 完成（CLIENTS 清空），有界超时。"""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while server.CLIENTS and loop.time() < deadline:
        await asyncio.sleep(0.01)
    return server.CLIENTS


class _ControlSpies:
    """包装业务 handler 与控制入口，统计是否被触及。"""

    def __init__(self, monkeypatch):
        self.handler_calls = 0
        self.start_calls = 0
        self.stop_calls = 0
        self.reset_calls = 0
        self.broadcast_calls = 0
        self._mp = monkeypatch

    def __enter__(self):
        orig_handler = server.ws_handler
        orig_start = server.start_recording
        orig_stop = server.do_stop
        orig_reset = server.reset_buffer
        orig_broadcast = server.broadcast

        async def handler_spy(ws):
            self.handler_calls += 1
            return await orig_handler(ws)

        def start_spy(*a, **k):
            self.start_calls += 1
            return orig_start(*a, **k)

        async def stop_spy(*a, **k):
            self.stop_calls += 1
            return await orig_stop(*a, **k)

        def reset_spy(*a, **k):
            self.reset_calls += 1
            return orig_reset(*a, **k)

        async def broadcast_spy(*a, **k):
            self.broadcast_calls += 1
            return await orig_broadcast(*a, **k)

        self._mp.setattr(server, "ws_handler", handler_spy)
        self._mp.setattr(server, "start_recording", start_spy)
        self._mp.setattr(server, "do_stop", stop_spy)
        self._mp.setattr(server, "reset_buffer", reset_spy)
        self._mp.setattr(server, "broadcast", broadcast_spy)
        return self

    def __exit__(self, *exc):
        return False


def test_allowed_origins_and_missing_origin_connect(monkeypatch):
    async def scenario():
        with _ControlSpies(monkeypatch) as spies:
            async with _WsEnv() as env:
                for origin in ("http://127.0.0.1:8000", "http://localhost:8000"):
                    await _expect_connected(env.port, origin=origin)
                # 缺少 Origin 的本机 CLI 客户端（None）可连接
                await _expect_connected(env.port)
                assert await _wait_clients_empty() == set()
            # 正例确实进入了业务 handler
            assert spies.handler_calls == 3

    _run(scenario())


@pytest.mark.parametrize(
    "origin",
    [
        "null",                              # 沙箱/本地文件页面
        "",                                  # 空 Origin
        "http://evil.example",               # 无关域
        "http://localhost.evil.example:8000",  # 子域伪装
        "http://127.0.0.1.evil.example:8000",
        "http://127.0.0.1:8001",             # 错误端口
        "http://127.0.0.1:80",
        "https://127.0.0.1:8000",            # 错误协议
        "ws://127.0.0.1:8000",
        "http://127.0.0.1:8000/",            # 带路径
        "http://127.0.0.1:8000/evil",
        "http://127.0.0.1:8000#frag",
        "HTTP://127.0.0.1:8000",             # 大小写不精确
        "http://localhost:8000.evil.example",
    ],
)
def test_bad_origin_cannot_upgrade(origin, monkeypatch):
    """不匹配的 Origin 必须在握手阶段收到 403，且无任何业务副作用。"""

    async def scenario():
        with _ControlSpies(monkeypatch) as spies:
            async with _WsEnv() as env:
                await _expect_rejected(env.port, 403, origin=origin)
                # 未进入业务 handler / 未注册广播 / 未触发控制
                assert spies.handler_calls == 0
                assert server.CLIENTS == set()
                assert (spies.start_calls, spies.stop_calls, spies.reset_calls) == (0, 0, 0)
                assert spies.broadcast_calls == 0
                # 拒绝后合法客户端仍可连接
                await _expect_connected(env.port, origin="http://127.0.0.1:8000")
                assert spies.handler_calls == 1

    _run(scenario())


def test_duplicate_origin_headers_rejected(monkeypatch):
    """重复 Origin 头（浏览器不应发送）必须以 400 拒绝且无副作用。"""

    async def scenario():
        with _ControlSpies(monkeypatch) as spies:
            async with _WsEnv() as env:
                # 合法值 + 恶意值
                await _expect_rejected(
                    env.port,
                    400,
                    origin="http://127.0.0.1:8000",
                    additional_headers=[("Origin", "http://evil.example")],
                )
                # 重复的相同合法值同样拒绝（不因内容合法而放行）
                await _expect_rejected(
                    env.port,
                    400,
                    origin="http://127.0.0.1:8000",
                    additional_headers=[("Origin", "http://127.0.0.1:8000")],
                )
                assert spies.handler_calls == 0
                assert server.CLIENTS == set()
                assert (spies.start_calls, spies.stop_calls, spies.reset_calls) == (0, 0, 0)
                assert spies.broadcast_calls == 0

                await _expect_connected(env.port, origin="http://localhost:8000")
                assert spies.handler_calls == 1

    _run(scenario())


def test_main_wires_exact_origins_into_serve(monkeypatch):
    """生产启动路径 main() 必须把精确 origins 传给 serve。

    隔离验证：替换 server.rec（不启动捕获）、start_recording（不写 recordings）、
    threading.Thread（不起后台线程）与 serve（记录参数后中止 main）。
    不运行真实 main 的监听/捕获逻辑。
    """
    captured = {}

    class _StopMain(Exception):
        pass

    class _FakeServeCtx:
        def __init__(self, handler, host, port, **kwargs):
            captured["handler"] = handler
            captured["host"] = host
            captured["port"] = port
            captured["kwargs"] = kwargs

        async def __aenter__(self):
            raise _StopMain()

        async def __aexit__(self, *exc):
            return False

    class _FakeRec:
        def start_capture(self):
            # 已替换 rec，绝不触碰真实捕获
            pass

        def reset(self):
            pass

    class _FakeThread:
        def __init__(self, *a, **k):
            pass

        def start(self):
            pass

    class _FakeThreading:
        Thread = _FakeThread

    monkeypatch.setattr(server, "serve", _FakeServeCtx)
    monkeypatch.setattr(server, "rec", _FakeRec())
    monkeypatch.setattr(server, "start_recording", lambda *a, **k: None)
    monkeypatch.setattr(server, "threading", _FakeThreading)

    with pytest.raises(_StopMain):
        asyncio.run(server.main())

    assert captured["host"] == "127.0.0.1"
    assert captured["port"] == server.PORT_WS
    assert captured["handler"] is server.ws_handler
    # 关键：生产 wiring 传入的 origins 必须精确等于白名单（含 None）
    assert captured["kwargs"].get("origins") == [
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        None,
    ]


def test_single_origin_header_with_multiple_values_rejected(monkeypatch):
    """单个 Origin 头内包含多个值（逗号分隔）必须被拒绝（403），无副作用。"""

    async def scenario():
        with _ControlSpies(monkeypatch) as spies:
            async with _WsEnv() as env:
                await _expect_rejected(
                    env.port,
                    403,
                    additional_headers=[
                        ("Origin", "http://127.0.0.1:8000, http://evil.example")
                    ],
                )
                await _expect_rejected(
                    env.port,
                    403,
                    additional_headers=[
                        ("Origin", "http://127.0.0.1:8000 http://localhost:8000")
                    ],
                )
                assert spies.handler_calls == 0
                assert server.CLIENTS == set()
                assert (spies.start_calls, spies.stop_calls, spies.reset_calls) == (0, 0, 0)
                assert spies.broadcast_calls == 0

    _run(scenario())
