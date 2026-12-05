# -*- coding: utf-8 -*-
"""测试前置：隔离外部副作用（fail-closed）。

- 把项目根目录加入 sys.path，使测试导入真实 server/capture 模块。
- 在导入 capture/server 之前注入假的 pynput，避免安装依赖或触碰真实键盘钩子。
  测试全程不启动任何全局监听器、GUI 或托盘。
- fail-closed：若进程里已存在真实（非本 shim）的 pynput，直接报错终止，
  绝不在真实模块已加载的情况下静默沿用它。
"""
import os
import sys
import types

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

_SHIM_MARKER = "__keyboard_scan_test_shim__"


def _install_fake_pynput():
    existing = sys.modules.get("pynput")
    if existing is not None:
        if getattr(existing, _SHIM_MARKER, False):
            return  # 本 shim 已安装
        # 真实 pynput 已加载：fail-closed，拒绝沿用
        raise RuntimeError(
            "检测到真实 pynput 已在 sys.modules 中加载；测试拒绝沿用真实模块"
            "（fail-closed）。请在未导入 pynput 的干净进程中运行测试。"
        )

    pynput = types.ModuleType("pynput")
    keyboard = types.ModuleType("pynput.keyboard")

    class Listener:  # 仅占位；测试永不调用 start()
        def __init__(self, *args, **kwargs):
            self.daemon = False

        def start(self):  # pragma: no cover - 不应被调用
            raise AssertionError("测试中不得启动真实键盘监听器")

    class Key:
        enter = "enter"
        space = "space"
        backspace = "backspace"
        tab = "tab"

    keyboard.Listener = Listener
    keyboard.Key = Key
    keyboard.__shim__ = True
    pynput.keyboard = keyboard
    setattr(pynput, _SHIM_MARKER, True)
    setattr(keyboard, _SHIM_MARKER, True)

    sys.modules["pynput"] = pynput
    sys.modules["pynput.keyboard"] = keyboard


_install_fake_pynput()
