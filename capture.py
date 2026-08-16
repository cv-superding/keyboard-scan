#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全局键盘捕获核心（窗口版与托盘版共用）
- 基于 pynput 的底层键盘钩子，捕获任意窗口的英文/数字/符号/代码
- 额外接入 Windows IME 合成字符串 API（ImmGetCompositionStringW），
  让中文（拼音/五笔等输入法）也能被记录，不再空白
- 中文处理策略：输入法"组字中"时忽略原始字母键（避免把拼音也录进去），
  仅在组字提交（commit）时把合成出的中文写入 buffer
"""
import ctypes
import threading
from ctypes import wintypes

from pynput import keyboard

# ===================== Win32 IME 相关 =====================
GCS_COMPSTR = 0x0008    # 当前组字（正在输入、未提交）字符串
GCS_RESULTSTR = 0x0800  # 已提交（刚上屏）的字符串

_user32 = ctypes.windll.user32
_imm32 = ctypes.windll.imm32

_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetForegroundWindow.argtypes = []
_user32.GetWindowTextW.restype = ctypes.c_int
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_imm32.ImmGetContext.restype = wintypes.HANDLE
_imm32.ImmGetContext.argtypes = [wintypes.HWND]
_imm32.ImmReleaseContext.restype = wintypes.BOOL
_imm32.ImmReleaseContext.argtypes = [wintypes.HWND, wintypes.HANDLE]
_imm32.ImmGetCompositionStringW.restype = ctypes.c_long
_imm32.ImmGetCompositionStringW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD
]


def _read_ime(himc, flag):
    """读取 IME 合成字符串（flag=GCS_COMPSTR 或 GCS_RESULTSTR）。"""
    size = _imm32.ImmGetCompositionStringW(himc, flag, None, 0)
    if size <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(size // 2 + 1)
    _imm32.ImmGetCompositionStringW(himc, flag, buf, size)
    return buf.value or ""


def _window_app(hwnd):
    """取前台窗口所属应用名。窗口标题一般是「文档 - 应用名」，取最后一段；
    没有分隔符时（如「微信」）直接用标题。失败返回空串。"""
    buf = ctypes.create_unicode_buffer(256)
    if not hwnd or not _user32.GetWindowTextW(hwnd, buf, 256) or not buf.value:
        return ""
    parts = [p.strip() for p in buf.value.split(" - ")]
    name = parts[-1] if parts else buf.value
    name = name.strip()
    if not name:
        name = buf.value.strip()
    return name[:30]


def ime_strings(hwnd=None):
    """返回前台窗口的 (组字中字符串, 已提交字符串)。非中文环境返回 ('', '')。"""
    if hwnd is None:
        hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    himc = _imm32.ImmGetContext(hwnd)
    if not himc:
        return "", ""
    try:
        comp = _read_ime(himc, GCS_COMPSTR)
        res = _read_ime(himc, GCS_RESULTSTR)
        return comp, res
    finally:
        _imm32.ImmReleaseContext(hwnd, himc)


class Recorder:
    # 超长录制保护：缓冲超过上限时丢弃最早的内容（统计里记录截断量），
    # 避免不限时后台录制几天把内存吃满。100 万字符约几十 MB，够用。
    MAX_BUFFER_CHARS = 1_000_000

    def __init__(self, on_key=None):
        self.buffer = ""
        self.lock = threading.Lock()
        self.recording = False
        self.paused = False
        self.stats = self._empty_stats()
        self._last_res = ""
        self._composing = False
        self.on_key = on_key  # 回调(kind, value)，kind: char/newline/backspace/special/text
        self._listener = None

    # ---------- 对外控制 ----------
    def start_capture(self):
        """启动底层键盘钩子（只启一次）。"""
        if self._listener is None:
            self._listener = keyboard.Listener(on_press=self._on_press)
            self._listener.daemon = True
            self._listener.start()

    def reset(self):
        """开始新一轮记录：清空缓冲、统计、暂停状态与 IME 状态。"""
        with self.lock:
            self.buffer = ""
            self.stats = self._empty_stats()
            self.paused = False
        self._last_res = ""
        self._composing = False

    def stats_snapshot(self):
        """返回当前统计的浅拷贝（键频/应用分布单独拷贝，防外部修改）。"""
        with self.lock:
            s = dict(self.stats)
            s["key_freq"] = dict(self.stats["key_freq"])
            s["app_chars"] = dict(self.stats["app_chars"])
            return s

    # ---------- 内部 ----------
    @staticmethod
    def _empty_stats():
        return {
            "keystrokes": 0,   # 捕获期间按下的所有按键（含特殊键）
            "chars_added": 0,  # 新增字符（含空格/换行/IME 上屏）
            "newlines": 0,
            "backspaces": 0,
            "ime_chars": 0,    # 中文输入法上屏的字符数
            "key_freq": {},    # 单字符 -> 出现次数
            "app_chars": {},   # 前台应用名 -> 新增字符数
            "truncated": 0,    # 超过缓冲上限被丢弃的最早字符数
        }

    def _append(self, s):
        """追加文本并做超长截断（调用方需持有 self.lock）。"""
        self.buffer += s
        if len(self.buffer) > self.MAX_BUFFER_CHARS:
            drop = len(self.buffer) - self.MAX_BUFFER_CHARS
            self.buffer = self.buffer[drop:]
            self.stats["truncated"] += drop

    def _bump(self, stats_key, ch, n=1):
        freq = self.stats["key_freq"]
        freq[ch] = freq.get(ch, 0) + n

    def _bump_app(self, app, n):
        if app:
            ac = self.stats["app_chars"]
            ac[app] = ac.get(app, 0) + n

    @staticmethod
    def _fmt(key):
        if hasattr(key, "char") and key.char is not None:
            if key.char == "\r":
                return None  # Windows Enter 附带 \r，过滤掉
            if key.char == "\t":
                return ("char", "\t")
            if ord(key.char) < 32 or ord(key.char) == 127:
                return None  # Ctrl+字母等控制字符不入正文（避免乱码）
            return ("char", key.char)
        if key == keyboard.Key.enter:
            return ("newline", None)
        if key == keyboard.Key.space:
            return ("char", " ")
        if key == keyboard.Key.backspace:
            return ("backspace", None)
        if key == keyboard.Key.tab:
            return ("char", "\t")
        name = str(key).replace("Key.", "").lower()
        return ("special", name)

    def _on_press(self, key):
        if not self.recording or self.paused:
            return
        self.stats["keystrokes"] += 1

        hwnd = _user32.GetForegroundWindow()
        app = _window_app(hwnd)
        comp, res = ime_strings(hwnd)

        # 1) 输入法组字中：忽略原始字母/数字键，避免把拼音录进去
        if comp:
            if not self._composing:
                self._last_res = ""  # 新一轮组字开始，忘记上一次结果（支持连续相同词）
            self._composing = True
            return

        # 2) 组字刚结束（本次按键即提交键）：把合成出的中文写入
        if self._composing:
            self._composing = False
            if res and res != self._last_res:
                self._add_text(res, app)
                self._last_res = res
                return

        # 3) 仍有已提交串（异常滞留）：变化时补录
        if res and res != self._last_res:
            self._add_text(res, app)
            self._last_res = res
            return

        # 4) 普通（非中文）按键，按原逻辑处理
        self._last_res = ""
        parsed = self._fmt(key)
        if parsed is None:
            return
        kind, value = parsed
        self._add_kind(kind, value, app)

    def _add_text(self, text, app=""):
        with self.lock:
            self._append(text)
            n = len(text)
            self.stats["chars_added"] += n
            self.stats["ime_chars"] += n
            for ch in text:
                self._bump("key_freq", ch)
            self._bump_app(app, n)
        if self.on_key:
            self.on_key("text", text)

    def _add_kind(self, kind, value, app=""):
        with self.lock:
            if kind == "char":
                self._append(value)
                self.stats["chars_added"] += 1
                self._bump("key_freq", value)
                self._bump_app(app, 1)
            elif kind == "newline":
                self._append("\n")
                self.stats["chars_added"] += 1
                self.stats["newlines"] += 1
                self._bump_app(app, 1)
            elif kind == "backspace":
                self.buffer = self.buffer[:-1]
                self.stats["backspaces"] += 1
        if self.on_key:
            self.on_key(kind, value)


def stats_markdown(stats, elapsed_sec):
    """把统计快照渲染成 Markdown 片段（各前端共用）。
    elapsed_sec 用于计算平均 WPM（按 1 词 = 5 字符的常用折算）。"""
    if not stats or not stats.get("keystrokes"):
        return ""
    mins = max(float(elapsed_sec or 0), 0.0) / 60.0
    wpm = (stats["chars_added"] / 5.0 / mins) if mins > 0.05 else 0.0
    lines = [
        "",
        "## 打字统计",
        "",
        "| 指标 | 数值 |",
        "| --- | --- |",
        f"| 总按键次数 | {stats['keystrokes']} |",
        f"| 新增字符 | {stats['chars_added']} |",
        f"| 换行次数 | {stats['newlines']} |",
        f"| 退格次数 | {stats['backspaces']} |",
        f"| 输入法上屏 | {stats['ime_chars']} 字符 |",
        f"| 平均速度 | {wpm:.1f} WPM |",
    ]
    if stats.get("truncated"):
        lines.append(f"| 超限截断 | 最早 {stats['truncated']} 字符 |")
    top_keys = sorted(stats.get("key_freq", {}).items(), key=lambda kv: kv[1], reverse=True)[:10]
    if top_keys:
        shown = "、".join(
            (repr(ch)[1:-1] if ch.strip() else {" ": "空格", "\t": "Tab", "\n": "换行"}.get(ch, "?"))
            + f"×{n}" for ch, n in top_keys)
        lines += ["", f"**最常按键**：{shown}"]
    top_apps = sorted(stats.get("app_chars", {}).items(), key=lambda kv: kv[1], reverse=True)[:5]
    if top_apps:
        lines += ["", "**按应用分布**：" + "、".join(f"{a}×{n} 字符" for a, n in top_apps)]
    return "\n".join(lines) + "\n"
