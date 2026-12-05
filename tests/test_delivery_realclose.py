# -*- coding: utf-8 -*-
"""真实 websockets 连接类的关闭/发送路径核验（无真实监听、无外部请求）。

目的：给 _evict 的“关闭失败回落到 transport.abort()”提供源码/API 依据，
并验证实际安装版本确实提供这条路径。不建立网络连接，只用库的真实类与
可控假 transport。
"""
import asyncio
import inspect

import pytest
import websockets
from websockets.asyncio.connection import Connection


def test_installed_websockets_exposes_close_and_abort_path():
    """实际版本必须提供 close()、send()，且 send_context 内含 transport.abort()。"""
    assert isinstance(websockets.__version__, str) and websockets.__version__
    assert hasattr(Connection, "close")
    assert hasattr(Connection, "send")

    params = inspect.signature(Connection.__init__).parameters
    assert "close_timeout" in params, "close_timeout 必须是连接构造参数"

    src = inspect.getsource(Connection.send_context)
    assert "self.transport.abort()" in src, "库自带传输终止路径"
    assert "timeout_at(self.close_deadline)" in src, "关闭有截止时间"


def test_close_timeout_default_is_finite():
    """库默认 close_timeout 有限，_evict 的 CLOSE_TIMEOUT 应不大于它太多。"""
    import server
    default = inspect.signature(Connection.__init__).parameters["close_timeout"].default
    assert isinstance(default, (int, float)) and default > 0
    assert server.CLOSE_TIMEOUT <= default + 1.0


class _FakeTransport:
    def __init__(self):
        self.aborted = False
        self.closed = False

    def abort(self):
        self.aborted = True

    def close(self):
        self.closed = True

    def is_closing(self):
        return self.closed or self.aborted

    def get_write_buffer_size(self):
        return 0

    def write(self, data):
        pass

    def writelines(self, data):
        pass

    def can_write_eof(self):
        return False

    def pause_reading(self):
        pass

    def resume_reading(self):
        pass

    def set_write_buffer_limits(self, *a, **k):
        pass

    def get_extra_info(self, name, default=None):
        return default


def test_evict_aborts_transport_when_close_hangs(monkeypatch):
    """close 卡住时，_evict 回落到 transport.abort()，不等待无界。"""
    import server

    class _HangingClose:
        def __init__(self):
            self.transport = _FakeTransport()

        async def close(self):
            await asyncio.Future()  # 永不完成

    ws = _HangingClose()

    async def scenario():
        loop = asyncio.get_running_loop()
        chain = server._new_chain()
        server._SEND_CHAINS[ws] = chain
        server.CLIENTS = {ws}
        t0 = loop.time()
        await server._evict(ws, chain)
        return loop.time() - t0, ws.transport.aborted, ws in server._SEND_CHAINS

    monkeypatch.setattr(server, "CLOSE_TIMEOUT", 0.3)
    elapsed, aborted, in_chains = asyncio.run(scenario())

    assert elapsed < 1.2, f"清理被卡住的 close 拖住：{elapsed:.2f}s"
    assert aborted is True, "close 卡住时未回落到 transport.abort()"
    assert in_chains is False
