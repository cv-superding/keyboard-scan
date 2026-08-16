# keyboard-scan

> 睡莲 · 全局键盘输入记录器 — 莫奈印象派配色桌面程序

![Monet Water Lilies themed](https://img.shields.io/badge/theme-Monet%20Water%20Lilies-a9c3d4?style=flat-square)
![Platform](https://img.shields.io/badge/platform-Windows%2010+-0078d7?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-green?style=flat-square)

一个 Windows 桌面全局键盘记录工具，采用莫奈《睡莲》印象派柔和配色，启动后自动捕获任意窗口的键盘输入，定时保存为 Markdown（含打字统计）与纯文本文件。所有数据仅保存在本机 `recordings/` 目录，服务只监听 127.0.0.1，不上传任何内容。

## ✨ 功能

- **全局键盘捕获** — 通过系统级钩子记录任意窗口（记事本、浏览器、IDE 等）的按键输入
- **统一捕获内核** — 窗口版 / 托盘版 / Web 版共用 `capture.py`：中文输入法（IME）上屏记录、控制字符过滤（Ctrl+字母不产生乱码）在三个版本中行为一致
- **暂停 / 继续** — 临时挂起捕获（去输密码、聊私事），不用停止整轮记录；托盘菜单文案动态切换，Web 端多客户端状态同步
- **打字统计** — 每轮记录自动生成：总按键数、新增字符、退格次数、输入法上屏字数、平均速度（WPM）、最常按键 Top10、**按应用分布**（哪个软件里打字最多）
- **双格式存档** — 同时保存 `.md`（带统计表格）与 `.txt`（纯正文，方便二次处理）
- **超长录制保护** — 缓冲上限 100 万字符，不限时挂后台几天也不会吃满内存（超出部分丢弃最早内容并在统计里注明）
- **每轮独立会话** — 再次「开始记录」自动清空上一轮缓冲与统计，一轮一个文件，不互相串
- **莫奈配色 UI** — 雾蓝 / 淡紫 / 柔粉 / 灰绿渐变背景，柔和朦胧的印象派视觉风格
- **可选时长** — 不限时 / 1 分钟 / 5 分钟 / 10 分钟 / 自定义（Web 端所选时长直接生效）
- **自动存盘** — 每 5 秒自动保存到 `recordings/` 目录，停止时再保存一次
- **实时显示** — 字符数 + 已用时长 + 实时 WPM + 最近按键彩色轨迹标签（特殊键清晰区分）
- **Web 端工具** — 实时界面支持内容查找（定位到行）、一键复制全部文本
- **本地隐私** — HTTP/WebSocket 只绑定 127.0.0.1，且 HTTP 只提供前端页面，`recordings/` 等目录不可被下载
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

Web 界面（可选，配合 `server.py`）：启动后打开 <http://127.0.0.1:8000>，可实时查看按键、暂停/继续、查找与复制；界面选择的录制时长直接生效。

## 📁 项目结构

```
keyboard-scan/
├── app.py                    # GUI 桌面程序源码（tkinter + Pillow）
├── app_tray.py               # 系统托盘版（pystray，无主窗口）
├── capture.py                # 统一捕获内核（pynput + IME 中文 + 打字统计，三版共用）
├── server.py                 # 无界面后台服务（WebSocket + HTTP，仅监听本机）
├── keyboard-recorder.html    # Web 前端界面（可选，配合 server.py 使用）
├── LICENSE                   # MIT 许可证
├── dist/
│   └── keyboard-recorder.exe # 打包好的单文件 EXE
└── README.md
```

## 📄 输出格式

每轮记录在 `recordings/` 下生成两个同名文件：

**`keyboard-recording-YYYYMMDD-HHMMSS.md`** — 完整报告：

````markdown
# 键盘输入记录（全局捕获 · 自动保存）

| 项目 | 内容 |
| --- | --- |
| 记录开始 | 2026-08-17 10:30:00 |
| 已用时长 | 12 分 30 秒 |
| 字符数 | 1024 |

## 打字统计

| 指标 | 数值 |
| --- | --- |
| 总按键次数 | 1310 |
| 新增字符 | 1024 |
| 退格次数 | 66 |
| 输入法上屏 | 320 字符 |
| 平均速度 | 82.3 WPM |

**最常按键**：e×120、空格×98、t×76…
**按应用分布**：Visual Studio Code×520 字符、微信×300 字符…

## 输入内容

````text
（捕获到的输入正文）
````
````

**`keyboard-recording-YYYYMMDD-HHMMSS.txt`** — 纯正文，一行不多，方便脚本二次处理。

## 🎨 配色方案

取自莫奈《睡莲》系列画作的典型色调：

| 色彩 | 色值 | 用途 |
|------|------|------|
| 雾蓝 Misty Blue | `#a9c3d4` | 主按钮、按键标签 |
| 淡紫 Light Purple | `#c8b8d8` | 辅助按钮、暂停按钮 |
| 柔粉 Soft Pink | `#e9c9d6` | 停止按钮、特殊键标签 |
| 灰绿 Gray Green | `#aebfa9` | 开始记录按钮 |

## ⚠️ 注意事项

- **管理员权限**：全局键盘钩子需要以管理员身份运行才能捕获所有窗口的按键
- **杀毒误报**：Windows Defender 可能对 EXE 报毒（PyInstaller 打包常见问题），添加信任即可
- **中文输入法**：三版本均支持记录拼音/五笔等 IME 合成上屏的中文（原始拼音不录入）；个别输入法的非常规行为可能存在兼容差异
- **暂停与限时的关系**：暂停只挂起捕获，限时录制的选择时长（倒计时）仍按实际时间流逝计算
- **隐私提示**：这是记录自己键盘输入的工具，记录内容含敏感信息（密码等）时请自行妥善保管 `recordings/` 目录；暂停功能可用于临时跳过敏感输入
- **保存位置**：文件保存在 EXE 同目录下的 `recordings/` 文件夹中

## 🔧 技术栈

- **Python 3.13** / **tkinter** — 原生 GUI
- **Pillow** — 莫奈风格渐变背景与托盘图标
- **pynput** + **Win32 IME API**（`ImmGetCompositionStringW`） — 全局键盘钩子与中文合成串捕获
- **pystray** — 系统托盘
- **PyInstaller** — 单文件 EXE 打包
- **websockets** — 实时按键推送（server.py，仅本机）

## 📄 License

[MIT](LICENSE)

---

*Inspired by Claude Monet's Water Lilies series · 睡莲*
