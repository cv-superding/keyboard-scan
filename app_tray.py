#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
睡莲 · 系统托盘版（无窗口）
- 启动后只在右下角系统托盘显示图标，不弹任何窗口
- 右键菜单：开始记录 / 停止 / 重置 / 打开保存目录 / 退出
- 托盘图标 tooltip 显示实时状态和字符数
- 全局键盘捕获（含中文输入法 IME）+ 每 5 秒自动保存 Markdown
- 启动即自动开始记录
- 打包：pyinstaller --noconsole --uac-admin --onefile --name keyboard-recorder-tray app_tray.py
"""
import os
import sys
import threading
import time
from datetime import datetime

from capture import Recorder, stats_markdown

# ===== 路径 =====
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REC_DIR = os.path.join(BASE_DIR, "recordings")

# ===== 莫奈配色 =====
MISTY_BLUE = "#a9c3d4"
LIGHT_PURPLE = "#c8b8d8"
SOFT_PINK = "#e9c9d6"
GRAY_GREEN = "#aebfa9"

# ===== 运行状态 =====
rec = Recorder()
start_dt = None
out_file = None
autosave_job = None


# =================== 生成莫奈风格托盘图标 ===================
def make_icon():
    """用 Pillow 画一个睡莲风格的圆形图标（蓝绿渐变 + 水波纹）"""
    from PIL import Image, ImageDraw
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 圆形底（雾蓝）
    draw.ellipse([2, 2, size - 2, size - 2], fill=(169, 195, 212, 255))

    # 柔粉花瓣弧线
    draw.arc([8, 8, size - 8, size - 8], start=30, end=150,
             fill=(233, 201, 214, 220), width=3)
    draw.arc([12, 12, size - 12, size - 12], start=200, end=340,
             fill=(200, 184, 216, 200), width=2)

    # 灰绿叶子点缀
    draw.ellipse([20, 36, 32, 48], fill=(174, 191, 169, 200))
    draw.ellipse([36, 42, 46, 52], fill=(174, 191, 169, 180))

    # 中心小圆点（深色，像花蕊）
    draw.ellipse([28, 26, 38, 36], fill=(90, 110, 130, 220))

    return img


# =================== Markdown 保存 ===================
def build_markdown():
    with rec.lock:
        text = rec.buffer
    stats = rec.stats_snapshot()
    cnt = len(text)
    elapsed = (datetime.now() - start_dt).total_seconds() if start_dt else 0
    if elapsed < 60:
        dur = f"{int(elapsed)} 秒"
    else:
        m, s = divmod(int(elapsed), 60)
        dur = f"{m} 分钟" if s == 0 else f"{m} 分 {s} 秒"
    return (
        "# 键盘输入记录（全局捕获 · 自动保存）\n\n"
        "> 由「睡莲 · 全局键盘输入记录器」自动生成\n\n"
        "| 项目 | 内容 |\n"
        "| --- | --- |\n"
        f"| 记录开始 | {start_dt.strftime('%Y-%m-%d %H:%M:%S') if start_dt else '-'} |\n"
        f"| 已用时长 | {dur} |\n"
        f"| 字符数 | {cnt} |\n" +
        stats_markdown(stats, elapsed) +
        "\n## 输入内容\n\n"
        # 用 4 个反引号围栏：录制内容里出现 ``` 时不会截断代码块
        f"````text\n{text}\n````\n"
    )


def save_markdown():
    if not out_file:
        return
    try:
        with open(out_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(build_markdown())
        # 同步导出纯文本（只含正文，方便二次处理）
        with rec.lock:
            text = rec.buffer
        with open(os.path.splitext(out_file)[0] + ".txt", "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    except Exception:
        pass


# =================== 录制控制 ===================
def start_recording():
    global start_dt, out_file
    # 托盘菜单项不会禁用：录制中重复点击「开始记录」直接忽略，
    # 否则会叠加出多条并行 autosave 定时器链
    if rec.recording:
        return
    os.makedirs(REC_DIR, exist_ok=True)
    # 每轮独立会话：清空上一轮的缓冲与统计
    rec.reset()
    rec.recording = True
    start_dt = datetime.now()
    out_file = os.path.join(
        REC_DIR,
        "keyboard-recording-" + start_dt.strftime("%Y%m%d-%H%M%S") + ".md",
    )
    save_markdown()
    schedule_autosave()
    update_tooltip()


def schedule_autosave():
    global autosave_job
    autosave_job = True  # 标记需要继续
    threading.Timer(5.0, autosave_tick).start()


def autosave_tick():
    global autosave_job
    if rec.recording and autosave_job:
        save_markdown()
        update_tooltip()
        schedule_autosave()


def stop_recording(auto=False):
    global autosave_job
    if not rec.recording:
        return
    rec.recording = False
    rec.paused = False
    autosave_job = False
    save_markdown()
    update_tooltip()


def toggle_pause():
    if not rec.recording:
        return
    rec.paused = not rec.paused
    update_tooltip()


def reset_all():
    global out_file
    rec.reset()
    out_file = None
    update_tooltip()


# =================== 托盘 UI ===================
icon = None  # pystray.Icon 实例


def get_status_text():
    with rec.lock:
        n = len(rec.buffer)
    if rec.recording and rec.paused:
        return f"⏸ 已暂停 · 已录 {n} 字符"
    if rec.recording:
        elapsed = int((datetime.now() - start_dt).total_seconds()) if start_dt else 0
        m, s = divmod(elapsed, 60)
        dur = f"{m}:{s:02d}" if m > 0 else f"{s}秒"
        return f"● 记录中 · {dur} · {n} 字符"
    elif out_file or n > 0:
        return f"○ 已停止 · {n} 字符"
    else:
        return "○ 等待中"


def update_tooltip():
    if icon:
        icon.title = f"睡莲 · 键盘记录器\n{get_status_text()}"


def menu_start(icon_item):
    start_recording()


def menu_stop(icon_item):
    stop_recording()


def menu_pause(icon_item):
    toggle_pause()


def menu_reset(icon_item):
    reset_all()


def menu_open_dir(icon_item):
    if os.path.exists(REC_DIR):
        os.startfile(REC_DIR)


def menu_exit(icon_item):
    stop_recording()
    if icon:
        icon.stop()


def run_tray():
    global icon
    image = make_icon()

    from pystray import Icon, Menu, MenuItem

    # pystray 支持可调用文案：菜单每次打开时重新求值，实现「暂停/继续」动态切换
    def pause_text(item):
        return "▶ 继续记录" if rec.paused else "⏸ 暂停记录"

    menu = Menu(
        MenuItem("▶ 开始记录", menu_start),
        MenuItem("⏹ 停止", menu_stop),
        MenuItem(pause_text, menu_pause),
        MenuItem("↺ 重置", menu_reset),
        Menu.SEPARATOR,
        MenuItem("📂 打开保存目录", menu_open_dir),
        Menu.SEPARATOR,
        MenuItem("✕ 退出", menu_exit),
    )

    icon = Icon(
        name="keyboard-recorder",
        icon=image,
        title="睡莲 · 键盘记录器\n○ 等待中",
        menu=menu,
    )

    # 定时刷新 tooltip（每秒更新字符数和时间）
    def refresh_loop():
        while True:
            time.sleep(1)
            update_tooltip()

    t = threading.Thread(target=refresh_loop, daemon=True)
    t.start()

    icon.run()


# =================== 启动 ===================
if __name__ == "__main__":
    import ctypes
    ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 0)

    # 启动全局键盘监听（含中文 IME 捕获）
    rec.start_capture()

    # 启动即自动开始记录
    start_recording()

    # 进入托盘主循环
    run_tray()
