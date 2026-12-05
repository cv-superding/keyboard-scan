# -*- coding: utf-8 -*-
"""HTTP 静态服务准入回归测试（针对真实 server.Handler 与真实白名单判定）。

覆盖：
- 白名单页面（/、/index.html、/keyboard-recorder.html）GET/HEAD 均正常；
- 允许的 HEAD 返回正常状态/headers 但不带正文；
- 源码文件名、recordings/、虚构记录文件（存在与不存在）、目录路径的
  GET/HEAD 一致拒绝，且不泄露正文长度/目录元数据；
- 查询串、尾斜杠、百分号编码、点段、重复斜杠等路径别名不得绕过；
- 准入检查早于静态文件读取/目录枚举。

做法：用 monkeypatch 把 server.BASE_DIR 指向测试进程在 F 盘项目目录内自行
创建的临时目录（路径精确记录），并在其中放入虚构的“敏感文件”，从而验证
即使文件物理存在于被服务根目录下也会被拒绝。teardown 只删除本次创建的那一个
目录；真实项目文件只读不写。
"""
import http.client
import os
import shutil
import tempfile
import threading
from http.server import ThreadingHTTPServer

import server

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SECRET = "SECRET-SYNTHETIC-CONTENT"


class _HttpEnv:
    """在 127.0.0.1 临时端口上启动真实 Handler，服务根指向测试临时目录。"""

    def __init__(self, monkeypatch):
        self.monkeypatch = monkeypatch
        self.tmpdir = None
        self.server = None
        self.thread = None
        self.port = None

    def __enter__(self):
        # 测试进程自行创建、路径精确记录的临时目录（F 盘项目目录内）
        self.tmpdir = tempfile.mkdtemp(prefix=".pytest-http-", dir=_PROJECT_ROOT)
        # 白名单页面：复制真实页面到服务根，保证 GET/HEAD 正常路径可测
        shutil.copyfile(
            os.path.join(_PROJECT_ROOT, "keyboard-recorder.html"),
            os.path.join(self.tmpdir, "keyboard-recorder.html"),
        )
        # 虚构的“敏感”文件：它们真实存在于服务根下，但绝不能被提供
        os.makedirs(os.path.join(self.tmpdir, "recordings"), exist_ok=True)
        for rel in (
            "server.py",
            "capture.py",
            "app.py",
            "README.md",
            os.path.join("recordings", "fake-recording.md"),
            os.path.join("recordings", "fake-recording.txt"),
        ):
            with open(os.path.join(self.tmpdir, rel), "w", encoding="utf-8") as f:
                f.write(_SECRET)

        self.monkeypatch.setattr(server, "BASE_DIR", self.tmpdir)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        try:
            self.server.shutdown()
        finally:
            self.server.server_close()
            self.thread.join(timeout=5)
        # 只删除本测试创建的临时目录
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        return False

    def request(self, method, path, timeout=5):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request(method, path)
            resp = conn.getresponse()
            body = resp.read()
            # 头部大小写不敏感（SimpleHTTPRequestHandler 发 "Content-type"）
            headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, headers, body
        finally:
            conn.close()


def test_whitelisted_page_get_and_head(monkeypatch):
    with _HttpEnv(monkeypatch) as env:
        for path in ("/", "/index.html", "/keyboard-recorder.html"):
            status, headers, body = env.request("GET", path)
            assert status == 200, path
            assert body  # 页面有正文
            assert "text/html" in headers.get("content-type", "")

            status, headers, body = env.request("HEAD", path)
            assert status == 200, path
            assert body == b""  # HEAD 不带正文
            assert "text/html" in headers.get("content-type", "")


def test_query_string_does_not_widen_access(monkeypatch):
    """带查询串的页面路径按严格精确匹配拒绝，不会成为绕过入口。

    这保持了原有行为（原实现同样只认精确的 "/"、"/index.html" 与页面文件名），
    仅收紧准入、不扩大服务路径。
    """
    with _HttpEnv(monkeypatch) as env:
        status, _, body = env.request("GET", "/?foo=bar")
        assert status == 404 and body != _SECRET.encode()
        status, _, body = env.request("HEAD", "/index.html?x=1")
        assert status == 404 and body == b""
        # 带查询串同样不能访问被禁文件
        status, _, body = env.request("GET", "/server.py?x=1")
        assert status == 404
        assert _SECRET.encode() not in body


_FORBIDDEN_PATHS = [
    "/server.py",
    "/capture.py",
    "/app.py",
    "/README.md",
    "/recordings/",
    "/recordings",
    "/recordings/fake-recording.md",              # 虚构记录文件（存在）
    "/recordings/fake-recording.txt",             # 虚构记录文件（存在）
    "/recordings/nonexistent-20240101.md",        # 虚构记录文件（不存在）
    "/recordings/../server.py",
    "/../server.py",
    "/%2e%2e/server.py",
    "/%2E%2E%2Fserver.py",
    "/server%2Epy",
    "/%73erver.py",                               # 百分号编码 s
    "/./server.py",
    "//server.py",
    "/recordings/.",
    "/keyboard-recorder.html/",                   # 尾斜杠
    "/keyboard-recorder.html/.",
    "/index.html/../server.py",
    "/recordings%2ffake-recording.md",
    "/.git/config",
    "/tests/test_http_allowlist.py",
    "/subdir/",
]


def test_forbidden_paths_rejected_get_and_head(monkeypatch):
    with _HttpEnv(monkeypatch) as env:
        for path in _FORBIDDEN_PATHS:
            status_get, headers_get, body_get = env.request("GET", path)
            assert status_get == 404, (path, status_get)
            # 不泄露虚构敏感内容；拒绝页不含文件内容
            assert _SECRET.encode() not in body_get
            assert body_get == b"" or b"File Not Found" in body_get

            status_head, headers_head, body_head = env.request("HEAD", path)
            assert status_head == 404, (path, status_head)
            assert body_head == b""
            # 拒绝响应不得暴露真实文件长度：HEAD 与 GET 的长度一致（均为错误页）
            assert headers_head.get("content-length") == headers_get.get("content-length")


def test_directory_enumeration_not_exposed(monkeypatch):
    """目录路径不得列出内容，也不得返回目录元数据。"""
    with _HttpEnv(monkeypatch) as env:
        for path in ("/recordings/", "/recordings", "/tests/", "/.git/"):
            status, headers, body = env.request("GET", path)
            assert status == 404, (path, status)
            assert b"Directory listing" not in body
            assert b"fake-recording" not in body
            status, headers, body = env.request("HEAD", path)
            assert status == 404 and body == b""


def test_allowed_path_predicate_is_pure_and_strict():
    """白名单判定本身：只接受精确路径，不触碰文件系统。"""
    assert server.is_allowed_page_path("/")
    assert server.is_allowed_page_path("/index.html")
    assert server.is_allowed_page_path("/keyboard-recorder.html")
    for bad in (
        "",
        None,
        "/server.py",
        "/recordings/",
        "/index.html/",
        "/index.html?x=1",
        "/%2f",
        "/./index.html",
        "//index.html",
        "/index.html/..",
        "/KEYBOARD-RECORDER.HTML",
    ):
        assert not server.is_allowed_page_path(bad), bad


def test_forbidden_paths_rejected_before_static_handling(monkeypatch):
    """spy 证明非白名单 GET/HEAD 在继承的静态文件处理/目录枚举之前被拒绝。

    监控 SimpleHTTPRequestHandler.send_head（静态文件读取/元数据/目录枚举的入口）
    与 list_directory，断言被禁路径不会触达它们，而白名单页面会。
    """
    from http.server import SimpleHTTPRequestHandler

    calls = {"send_head": 0, "list_directory": 0}
    orig_send_head = SimpleHTTPRequestHandler.send_head
    orig_list_dir = SimpleHTTPRequestHandler.list_directory

    def send_head_spy(self):
        calls["send_head"] += 1
        return orig_send_head(self)

    def list_dir_spy(self, path):
        calls["list_directory"] += 1
        return orig_list_dir(self, path)

    monkeypatch.setattr(SimpleHTTPRequestHandler, "send_head", send_head_spy)
    monkeypatch.setattr(SimpleHTTPRequestHandler, "list_directory", list_dir_spy)

    with _HttpEnv(monkeypatch) as env:
        # 先确认白名单页面确实走到静态处理（spy 有效）
        calls["send_head"] = calls["list_directory"] = 0
        assert env.request("GET", "/keyboard-recorder.html")[0] == 200
        assert env.request("HEAD", "/keyboard-recorder.html")[0] == 200
        assert calls["send_head"] == 2

        # 被禁路径：GET/HEAD 均不得触达静态处理或目录枚举
        calls["send_head"] = calls["list_directory"] = 0
        for path in ("/recordings/", "/recordings/fake-recording.md", "/server.py"):
            assert env.request("GET", path)[0] == 404
            assert env.request("HEAD", path)[0] == 404
        assert calls["send_head"] == 0, calls
        assert calls["list_directory"] == 0, calls


def test_no_real_project_files_modified():
    """冒烟：真实项目文件仍然存在（本测试仅只读访问它们）。"""
    for name in ("server.py", "capture.py", "keyboard-recorder.html"):
        assert os.path.isfile(os.path.join(_PROJECT_ROOT, name))
