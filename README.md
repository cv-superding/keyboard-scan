# keyboard-scan

> 睡莲 · 全局键盘输入记录器 — 莫奈印象派配色桌面程序

![Monet Water Lilies themed](https://img.shields.io/badge/theme-Monet%20Water%20Lilies-a9c3d4?style=flat-square)
![Platform](https://img.shields.io/badge/platform-Windows%2010+-0078d7?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-green?style=flat-square)

一个 Windows 桌面全局键盘记录工具，采用莫奈《睡莲》印象派柔和配色，启动后自动捕获任意窗口的键盘输入，并定时保存为 Markdown 文件。

## ✨ 功能

- **全局键盘捕获** — 通过系统级钩子记录任意窗口（记事本、浏览器、IDE 等）的按键输入
- **莫奈配色 UI** — 雾蓝 / 淡紫 / 柔粉 / 灰绿渐变背景，柔和朦胧的印象派视觉风格
- **按钮交互** — 开始记录 / 停止 / 重置 / 打开保存目录，hover 与点击有明确视觉反馈
- **可选时长** — 不限时 / 1 分钟 / 5 分钟 / 10 分钟
- **自动存盘** — 每 5 秒自动保存 Markdown 到 `recordings/` 目录，停止时再保存一次
- **实时显示** — 字符数统计 + 最近按键彩色轨迹标签（特殊键清晰区分）
- **单文件 EXE** — 双击即用，无需安装 Python 或任何依赖

## 📦 快速使用

### 方式一：直接运行 EXE（推荐）

1. 从 [Releases](../../releases) 下载 `keyboard-recorder.exe`
2. **右键 → 以管理员身份运行**（全局键盘钩子需要管理员权限）
3. 选择时长 → 点击「开始记录」
4. 切到任意窗口打字即可，程序会在后台自动捕获并保存

### 方式二：从源码运行

```bash
# 1. 创建虚拟环境并安装依赖
python -m venv venv
venv\Scripts\pip install pynput websockets pillow pystray

# 2. 运行 GUI 程序
venv\Scripts\python app.py

# 或运行系统托盘版（无窗口，仅托盘图标）
venv\Scripts\python app_tray.py

# 或运行无界面后台版（纯命令行）
venv\Scripts\python server.py              # 不限时时长
venv\Scripts\python server.py --duration 300  # 录制 5 分钟
venv\Scripts\python server.py --save-interval 5  # 每 5 秒存盘
```

## 📁 项目结构

```
keyboard-scan/
├── app.py                    # GUI 桌面程序源码（tkinter + Pillow）
├── app_tray.py               # 系统托盘版（pystray，无主窗口）
├── capture.py                # 全局键盘捕获核心（pynput + IME 中文，窗口版与托盘版共用）
├── server.py                 # 无界面后台服务（pynput + WebSocket + HTTP）
├── keyboard-recorder.html    # Web 前端界面（可选，配合 server.py 使用）
├── LICENSE                   # MIT 许可证
├── dist/
│   └── keyboard-recorder.exe # 打包好的单文件 EXE
└── README.md
```

## 🎨 配色方案

取自莫奈《睡莲》系列画作的典型色调：

| 色彩 | 色值 | 用途 |
|------|------|------|
| 雾蓝 Misty Blue | `#a9c3d4` | 主按钮、按键标签 |
| 淡紫 Light Purple | `#c8b8d8` | 辅助按钮 |
| 柔粉 Soft Pink | `#e9c9d6` | 停止按钮、特殊键标签 |
| 灰绿 Gray Green | `#aebfa9` | 开始记录按钮 |

## ⚠️ 注意事项

- **管理员权限**：全局键盘钩子需要以管理员身份运行才能捕获所有窗口的按键
- **杀毒误报**：Windows Defender 可能对 EXE 报毒（PyInstaller 打包常见问题），添加信任即可
- **中文输入法**：基于 pynput 的实现可能无法捕获 IME 合成的中文字符（英文/数字/符号正常），这是 Windows 输入法的系统级限制
- **保存位置**：Markdown 文件保存在 EXE 同目录下的 `recordings/` 文件夹中

## 🔧 技术栈

- **Python 3.13** / **tkinter** — 原生 GUI
- **Pillow** — 莫奈风格渐变背景生成
- **pynput** — 全局键盘钩子
- **PyInstaller** — 单文件 EXE 打包
- **websockets** — 实时按键推送（server.py）

## 📄 License

[MIT](LICENSE)

---

*Inspired by Claude Monet's Water Lilies series · 睡莲*
