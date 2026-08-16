#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
睡莲 · 全局键盘输入记录器（EXE 桌面版）
- 原生 tkinter 窗口，莫奈《睡莲》柔和配色（雾蓝 / 淡紫 / 柔粉 / 灰绿）
- 启动即自动开始全局捕获任意窗口按键，每 5 秒自动保存为 Markdown 到 recordings/
- 支持中文输入法（IME）捕获：拼音/五笔合成的中文也能记录
- 按钮交互：停止 / 重置 / 打开保存目录 / 退出
- 打包：venv/Scripts/pyinstaller.exe --noconsole --uac-admin --onefile --name keyboard-recorder app.py
"""
import os
import sys
import tkinter as tk
from datetime import datetime
from tkinter import filedialog

from capture import Recorder, stats_markdown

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
INK = "#3a3a48"
INK_SOFT = "#5c5c6b"
PANEL = "#f6f3f1"
PANEL_EDGE = "#ffffff"

# ===== 运行状态 =====
rec = Recorder(on_key=lambda kind, value: app.after(0, lambda: ui_on_key(kind, value)))
start_dt = None
duration_ms = 0
out_file = None
autosave_job = None
duration_job = None


# =================== 背景渐变（印象派朦胧感） ===================
def make_bg(w, h):
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except Exception:
        return None
    base = Image.new("RGB", (w, h), (236, 241, 243))
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    colors = [
        (169, 195, 212, 130),   # 雾蓝
        (233, 201, 214, 130),   # 柔粉
        (200, 184, 216, 130),   # 淡紫
        (174, 191, 169, 130),   # 灰绿
    ]
    spots = [
        (int(w * 0.16), int(h * 0.20), int(min(w, h) * 0.42)),
        (int(w * 0.86), int(h * 0.16), int(min(w, h) * 0.45)),
        (int(w * 0.78), int(h * 0.92), int(min(w, h) * 0.48)),
        (int(w * 0.22), int(h * 0.88), int(min(w, h) * 0.42)),
    ]
    for (r, g, b, a), (cx, cy, rad) in zip(colors, spots):
        d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(r, g, b, a))
    img = Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")
    img = img.filter(ImageFilter.GaussianBlur(55))
    return img


# =================== Markdown 生成与保存 ===================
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
    except Exception as e:
        app.after(0, lambda: set_status("等待中", f"保存失败：{e}"))


# =================== 录制控制 ===================
def start_recording():
    global start_dt, out_file
    os.makedirs(REC_DIR, exist_ok=True)
    # 每轮独立会话：清空上一轮的缓冲与统计
    rec.reset()
    rec.recording = True
    start_dt = datetime.now()
    out_file = os.path.join(REC_DIR, "keyboard-recording-" + start_dt.strftime("%Y%m%d-%H%M%S") + ".md")
    save_markdown()
    if duration_ms > 0:
        global duration_job
        duration_job = app.after(duration_ms, lambda: stop_recording(auto=True))
    schedule_autosave()
    set_status("记录中", "正在捕获任意窗口按键…（含中文输入法）")
    btn_start.set_state("disabled")
    btn_stop.set_state("normal")
    btn_pause.set_state("normal")
    btn_pause.set_text("暂停")
    btn_reset.set_state("disabled")


def schedule_autosave():
    global autosave_job
    autosave_job = app.after(5000, autosave_tick)


def autosave_tick():
    if rec.recording:
        save_markdown()
        schedule_autosave()


def stop_recording(auto=False):
    global autosave_job, duration_job
    if not rec.recording:
        return
    rec.recording = False
    rec.paused = False
    if autosave_job:
        app.after_cancel(autosave_job)
        autosave_job = None
    if duration_job:
        app.after_cancel(duration_job)
        duration_job = None
    save_markdown()
    set_status("已停止", "已保存到 recordings/")
    btn_start.set_state("normal")
    btn_stop.set_state("disabled")
    btn_pause.set_state("disabled")
    btn_pause.set_text("暂停")
    btn_reset.set_state("normal")
    toast("已停止，文件已保存 ✿" if not auto else "时间到，已自动保存 ✿")


def toggle_pause():
    if not rec.recording:
        return
    rec.paused = not rec.paused
    if rec.paused:
        set_status("已暂停", "捕获已暂停，点击「继续」恢复")
        btn_pause.set_text("继续")
        toast("已暂停捕获 ✿")
    else:
        set_status("记录中", "正在捕获任意窗口按键…（含中文输入法）")
        btn_pause.set_text("暂停")
        toast("继续记录 ✿")


def copy_all():
    with rec.lock:
        text = rec.buffer
    if not text:
        toast("还没有可复制的内容 ✿")
        return
    app.clipboard_clear()
    app.clipboard_append(text)
    app.update_idletasks()  # 确保剪贴板内容在事件循环空闲前不被回收
    toast(f"已复制 {len(text)} 字符到剪贴板 ✿")


def reset_all():
    global out_file
    rec.reset()
    out_file = None
    txt.delete("1.0", tk.END)
    for w in list(trail_frame.winfo_children()):
        w.destroy()
    set_status("已停止", "已清空，重新开始将自动记录")
    btn_reset.set_state("disabled")
    update_count()
    toast("已清空缓冲区 ✿")


# =================== UI 构件 ===================
app = tk.Tk()
app.title("睡莲 · 全局键盘输入记录器")
APP_W, APP_H = 860, 720
app.geometry(f"{APP_W}x{APP_H}")
app.resizable(False, False)
app.configure(bg="#eef3f4")

# 背景画布
bg_img = make_bg(APP_W, APP_H)
bg_photo = None
canvas = tk.Canvas(app, width=APP_W, height=APP_H, highlightthickness=0)
canvas.pack(fill="both", expand=True)
if bg_img is not None:
    from PIL import ImageTk
    bg_photo = ImageTk.PhotoImage(bg_img)
    canvas.create_image(0, 0, image=bg_photo, anchor="nw")

# 内容面板
content = tk.Frame(canvas, bg=PANEL, highlightbackground=PANEL_EDGE, highlightthickness=2)
canvas.create_window(APP_W // 2, APP_H // 2, window=content, width=APP_W - 48, height=APP_H - 48, anchor="center")


def set_status(kind, text):
    status_pill.config(text=text)
    status_pill.config(fg={"等待中": "#6b6b78", "记录中": "#b5536a", "已暂停": "#9b7914", "已停止": "#5a7d92"}.get(kind, INK))
    dot.config(bg={"等待中": "#b9b9c4", "记录中": "#e07a8d", "已暂停": "#d9b84a", "已停止": "#8aa7ba"}.get(kind, "#b9b9c4"))


def update_count():
    with rec.lock:
        n = len(rec.buffer)
    char_count.config(text=str(n))


def ui_on_key(kind, value):
    with rec.lock:
        text = rec.buffer
    txt.config(state=tk.NORMAL)
    txt.delete("1.0", tk.END)
    txt.insert("1.0", text)
    txt.config(state=tk.DISABLED)
    txt.see(tk.END)
    update_count()
    # 最近按键轨迹
    if kind == "text":
        add_chip(value, True)
        return
    if kind == "special":
        chip_text = value if len(value) <= 10 else value[:10]
        special = True
    elif kind == "newline":
        chip_text = "Enter ⏎"
        special = True
    elif kind == "backspace":
        chip_text = "⌫"
        special = True
    elif value == " ":
        chip_text = "Space"
        special = True
    elif value == "\t":
        chip_text = "Tab ⇥"
        special = True
    else:
        chip_text = value
        special = False
    add_chip(chip_text, special)


def add_chip(text, special):
    chip = tk.Label(
        trail_frame, text=text,
        bg=(SOFT_PINK if special else MISTY_BLUE),
        fg=("#5a3340" if special else "#2f3a48"),
        font=("Segoe UI", 10),
        padx=8, pady=3, relief="flat",
    )
    chip.pack(side="left", padx=3, pady=2)
    kids = trail_frame.winfo_children()
    if len(kids) > 22:
        kids[0].destroy()


def toast(msg):
    toast_label.config(text=msg)
    toast_label.place(relx=0.5, rely=0.93, anchor="center")
    toast_label.after(2600, lambda: toast_label.place_forget())


# ---- 自定义莫奈按钮 ----
class MonetButton(tk.Frame):
    def __init__(self, parent, text, color, hover, command, width=120, height=38):
        super().__init__(parent, bg=PANEL)
        self.command = command
        self.color = color
        self.hover = hover
        self.state = "normal"
        self.inner = tk.Frame(self, bg=color, width=width, height=height)
        self.inner.pack(padx=2, pady=2)
        self.label = tk.Label(self.inner, text=text, bg=color, fg="#ffffff",
                              font=("Segoe UI", 11, "bold"))
        self.label.place(relx=0.5, rely=0.5, anchor="center")
        for w in (self.inner, self.label):
            w.bind("<Enter>", self._enter)
            w.bind("<Leave>", self._leave)
            w.bind("<ButtonPress-1>", self._press)
            w.bind("<ButtonRelease-1>", self._release)

    def _enter(self, e):
        if self.state == "normal":
            self.inner.config(bg=self.hover)
            self.label.config(bg=self.hover)

    def _leave(self, e):
        if self.state == "normal":
            self.inner.config(bg=self.color)
            self.label.config(bg=self.color)

    def _press(self, e):
        if self.state == "normal":
            self.inner.config(bg=self._dark(self.color))
            self.label.config(bg=self._dark(self.color))

    def _release(self, e):
        if self.state == "normal":
            self.inner.config(bg=self.hover)
            self.label.config(bg=self.hover)
            self.command()

    def _dark(self, hexcolor):
        r, g, b = int(hexcolor[1:3], 16), int(hexcolor[3:5], 16), int(hexcolor[5:7], 16)
        return f"#{r*3//4:02x}{g*3//4:02x}{b*3//4:02x}"

    def set_state(self, st):
        self.state = st
        if st == "disabled":
            self.inner.config(bg="#cfd3d8")
            self.label.config(bg="#cfd3d8", fg="#9aa0a8")
        else:
            self.inner.config(bg=self.color)
            self.label.config(bg=self.color, fg="#ffffff")

    def set_text(self, text):
        self.label.config(text=text)


# ============ 布局 ============
# 标题
tk.Label(content, text="睡莲 · 全局键盘输入记录器", bg=PANEL, fg="#36404a",
         font=("Georgia", 22, "bold")).pack(pady=(16, 2))
tk.Label(content, text="Monet Water Lilies — 捕获任意窗口按键 · 莫奈配色 · Markdown 存档 · 支持中文输入法",
         bg=PANEL, fg=INK_SOFT, font=("Segoe UI", 11)).pack(pady=(0, 10))

# 时长按钮组（仅作"本次停止后下一轮"参考；当前为启动即记录）
dur_frame = tk.Frame(content, bg=PANEL)
dur_frame.pack(pady=4)
dur_buttons = []
def pick_duration(ms, btn):
    global duration_ms
    duration_ms = ms
    for b in dur_buttons:
        sel = (b is btn)
        b.config(bg=(MISTY_BLUE if sel else "#e3e0dd"),
                 fg=("#1f2a36" if sel else INK),
                 relief="solid" if sel else "flat")
for ms, txt_lbl in [(0, "不限时"), (60000, "1 分钟"), (300000, "5 分钟"), (600000, "10 分钟")]:
    b = tk.Button(dur_frame, text=txt_lbl, width=10, relief="flat",
                  font=("Segoe UI", 11),
                  bg=(MISTY_BLUE if ms == 0 else "#e3e0dd"),
                  fg=("#1f2a36" if ms == 0 else INK))
    b.config(command=lambda m=ms, btn=b: pick_duration(m, btn))
    b.pack(side="left", padx=5, pady=4)
    dur_buttons.append(b)

# 操作按钮（启动即记录，故"开始记录"默认禁用，"停止"可用）
act_frame = tk.Frame(content, bg=PANEL)
act_frame.pack(pady=10)
btn_start = MonetButton(act_frame, "开始记录", GRAY_GREEN, "#bcd6bc", start_recording, width=110)
btn_start.pack(side="left", padx=6)
btn_stop = MonetButton(act_frame, "停止", SOFT_PINK, "#f0d3dd", stop_recording, width=80)
btn_stop.pack(side="left", padx=6)
btn_stop.set_state("disabled")
btn_pause = MonetButton(act_frame, "暂停", LIGHT_PURPLE, "#ddd0ea", toggle_pause, width=80)
btn_pause.pack(side="left", padx=6)
btn_reset = MonetButton(act_frame, "重置", MISTY_BLUE, "#c2d8e6", reset_all, width=80)
btn_reset.pack(side="left", padx=6)
btn_reset.set_state("disabled")

# 状态行
status_row = tk.Frame(content, bg=PANEL)
status_row.pack(pady=8, fill="x", padx=20)
dot = tk.Label(status_row, text="●", bg="#b9b9c4", fg="#b9b9c4", font=("Segoe UI", 12))
dot.pack(side="left", padx=(0, 6))
status_pill = tk.Label(status_row, text="等待中", bg=PANEL, fg="#6b6b78", font=("Segoe UI", 12, "bold"))
status_pill.pack(side="left")
char_count = tk.Label(status_row, text="0", bg=PANEL, fg="#36404a", font=("Segoe UI", 14, "bold"))
char_count.pack(side="right")
tk.Label(status_row, text="已记录字符：", bg=PANEL, fg=INK_SOFT, font=("Segoe UI", 11)).pack(side="right", padx=4)

# 最近按键轨迹
tk.Label(content, text="最近按键", bg=PANEL, fg="#41506a", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=22, pady=(6, 2))
trail_canvas = tk.Canvas(content, bg=PANEL, height=40, highlightthickness=0)
trail_canvas.pack(fill="x", padx=20)
trail_frame = tk.Frame(trail_canvas, bg=PANEL)
trail_canvas.create_window(0, 0, window=trail_frame, anchor="nw")

# 文本区
txt = tk.Text(content, height=14, bg="#ffffff", fg=INK,
              font=("Consolas", 12), relief="flat",
              padx=12, pady=10, wrap="word", state=tk.DISABLED,
              highlightbackground="#cfd6da", highlightthickness=1)
txt.pack(fill="both", expand=True, padx=20, pady=(6, 4))

# 底部：复制 + 打开目录 + 退出
bottom = tk.Frame(content, bg=PANEL)
bottom.pack(pady=6)
btn_copy = MonetButton(bottom, "复制全部文本", MISTY_BLUE, "#c2d8e6", copy_all, width=130)
btn_copy.pack(side="left", padx=6)
btn_open = MonetButton(bottom, "打开保存目录", "#b9a9cf", "#d0c2e0",
                       lambda: os.startfile(REC_DIR) if os.path.exists(REC_DIR) else None, width=130)
btn_open.pack(side="left", padx=6)
btn_exit = MonetButton(bottom, "退出", "#9fb0a8", "#bcd0c6",
                       lambda: (stop_recording() if rec.recording else None, app.destroy()), width=70)
btn_exit.pack(side="left", padx=8)

# Toast
toast_label = tk.Label(app, text="", bg="#36404a", fg="#ffffff",
                       font=("Segoe UI", 12), padx=18, pady=8, relief="flat")
toast_label.place_forget()

# 全局键盘监听
rec.start_capture()

set_status("等待中", "正在准备…")
# ===== 启动即自动开始记录 =====
start_recording()
app.mainloop()
