# keyboard-scan

<img src="docs/assets/banner-v3/banner-keyboard-scan.png" alt="keyboard-scan — 纯本地的全局键盘记录器" width="900">

<!-- 横幅 v3：用户已确认采用（2026-12-05）。v2 与 v1 分别保留在 docs/assets/banner-v2/ 和 docs/assets/banner-keyboard-scan.png 以便回滚。 -->

> 睡莲 · 全局键盘输入记录器 — 莫奈印象派配色桌面程序

![Monet Water Lilies themed](https://img.shields.io/badge/theme-Monet%20Water%20Lilies-a9c3d4?style=flat-square)
![Platform](https://img.shields.io/badge/platform-Windows%2010+-0078d7?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-green?style=flat-square)
![Tests](https://img.shields.io/badge/tests-63%20passed%20locally-10b981?style=flat-square)
![Local only](https://img.shields.io/badge/network-127.0.0.1%20only-8aa7ba?style=flat-square)

**一个只把数据写进本机 `recordings/` 的 Windows 全局键盘记录器** —— 捕获任意窗口的按键，自动存成带打字统计的 Markdown 与纯文本，提供窗口 / 托盘 / Web 三种形态。

采用莫奈《睡莲》印象派柔和配色，启动后自动捕获键盘输入，定时保存为 Markdown（含打字统计）与纯文本文件。

**所有数据仅保存在本机** `recordings/` **目录，网络服务只监听 127.0.0.1，不上传任何内容。**

> **源码预发布（tag `v1.1.0-preview.2`）。** 本页对应 tag `v1.1.0-preview.2`，是**尚未合并到 `main`** 的源码预发布。Release 另附两个**新文件名**的**实验性** EXE（`keyboard-recorder-v1.1.0-preview.2.exe`、`keyboard-recorder-tray-v1.1.0-preview.2.exe`），构建源码为提交 `310660e`（应用源码与本 tag 一致）；两者只是 GUI / 托盘入口，**不含 Web 界面、`websockets` 或 `server.py`**；构建与核查范围见[从源码打包 EXE](#-从源码打包-exe)，**成品从未启动验证**。`v1.0.0` 的两个旧 EXE 仍在原 Release，未被覆盖。获取本版源码请检出该 tag，见[方式二](#方式二从源码运行)。

> **旧 tag 完整保留、历史不改写。** `v1.1.0-preview.1` 与 `v1.0.0` 的 tag、Release 与资产都保持原样，本版是叠加在其后的新提交与新 tag。`main` 仍未合并本版。变更明细见 [`docs/CHANGELOG.md`](docs/CHANGELOG.md)。

## ✨ 功能特性

### 捕获能力

- **全局键盘捕获** — 通过系统级钩子记录任意窗口（记事本、浏览器、IDE、微信等）的按键输入，不只限本程序窗口
- **中文输入法支持** — 接入 Windows IME 合成串 API（`ImmGetCompositionStringW`），拼音/五笔等输入法**上屏的中文**会被记录；组字过程中的原始拼音字母不录入（详见[记录规则](#-记录规则)）
- **控制字符过滤** — Ctrl+字母等组合键产生的控制字符（`\x01`–`\x1f`、`\x7f`）不会写入正文，避免存档里出现乱码
- **统一捕获内核** — 窗口版 / 托盘版 / Web 版共用 `capture.py`，三个版本的捕获行为完全一致

### 记录控制

- **启动即记录** — 打开程序就自动开始捕获，无需手动点开始
- **可选时长** — 不限时 / 1 分钟 / 5 分钟 / 10 分钟 / 自定义；到点自动停止并保存。Web 端界面选择的时长直接生效
- **暂停 / 继续** — 临时挂起捕获（比如要去输密码、聊点私事），回来继续**同一轮**记录，内容与统计都不中断
- **每轮独立会话** — 再次「开始记录」自动清空上一轮的缓冲与统计，一轮一个文件，互不串扰
- **重置** — 停止后可清空当前内容重新来

### 统计与导出

- **打字统计** — 每轮自动生成并写入 Markdown：
  - 总按键次数（含 Shift、方向键等特殊键）
  - 新增字符数、换行次数、退格次数
  - 输入法上屏字数（中文打字占比一目了然）
  - 平均速度（WPM，按 1 词 = 5 字符折算）
  - 最常按键 Top10（哪些字母用得最多）
  - **按应用分布**（通过前台窗口识别你在哪个软件里打字最多，如"VS Code×520 字符、微信×300 字符"）
- **双格式存档** — 每轮同时保存：
  - `.md` — 完整报告：元信息表格 + 打字统计 + 正文
  - `.txt` — 纯正文，一行不多，方便脚本二次处理
- **自动存盘** — 每 5 秒自动保存（间隔可配置），停止/退出时再保存一次

### 界面与体验

- **莫奈配色 UI** — 雾蓝 / 淡紫 / 柔粉 / 灰绿渐变背景，柔和朦胧的印象派视觉风格；按钮有 hover / 按压反馈
- **实时显示** — 字符数 + 已用时长 + 实时 WPM + 最近按键彩色轨迹标签（特殊键与普通键颜色区分）；Web 页面在未确认会话起点时显示「—」或「≥」，不伪造完整时长
- **Web 端工具** — 实时界面（可选）支持：开始/暂停/继续/停止/重置、录制中锁定时长、内容查找（选中首次匹配并显示行号）、一键复制全部文本；连接、录制与存档结果分开显示，断线只标状态未知
- **三种形态** — 全功能窗口（GUI）/ 无窗口系统托盘 / 纯后台服务 + Web 界面，按场景选用

### 隐私与稳健性

- **纯本地** — 键盘数据只写本地磁盘；HTTP/WebSocket 服务只绑定 127.0.0.1，且 HTTP 只提供前端页面，`recordings/` 等目录不可被下载
- **跨站连接防护** — WebSocket 只接受来自本机页面 `http://127.0.0.1:8000` / `http://localhost:8000` 的浏览器连接（精确 Origin 白名单，拒绝其他网站发起的连接）；不带 Origin 的本机程序仍可连接，因此这是浏览器侧的跨站防护，**不是客户端身份认证**，不防御本机上的恶意程序
- **测试** — `python -B -m pytest tests` 运行 63 项离线回归测试（仅 127.0.0.1 临时端口、虚构数据、fail-closed 假 `pynput`，不启动真实捕获/GUI；63 项为本机 Python 3.13.5 / websockets 17.4 下的实现者离线结果，非 CI、非独立实跑）
- **超长录制保护** — 缓冲上限 100 万字符（约几十 MB），不限时挂后台几天也不会吃满内存；超出丢弃最早内容并在统计表格中注明截断量
- **单文件 EXE（实验性，成品未启动验证）** — 构建为单文件、无需安装 Python；本版两个 EXE 只通过包内依赖/资源审计与隔离导入冒烟，**从未启动**，详见[本机构建事实](#本机构建事实2026-12-08如实记录)

## 🖼 界面预览

下面几张截图来自**真实 Web 前端页面与真实服务端 handler / WebSocket 协议**：页面由 `server.py` 的 `Handler` 在 `127.0.0.1` 回环端口提供，前端通过真实 WebSocket 收发消息，浏览器侧按 Origin 白名单放行。截图使用**桌面视口 1280×1000** 与**窄屏视口 320×900**（两张规格均为全页截图、设备像素比 1；全页 PNG 的物理高度是内容高度，不等于视口高度）。

> **录制后端已隔离，画面内为合成演示数据。** 截图时没有启动全局键盘钩子、没有读取真实前台窗口或输入法、没有写入项目既有 `recordings/`；合成按键由仓库内演示驱动 `docs/demo/run_isolated_demo.py` 注入到同一套 `Recorder` 逻辑（演示驱动的启动日志打印 `real_capture_started: false`，这是日志回执文字，不是 `isolated-demo-v3.json` 的结构化字段）。**这组图不代表「真实按键录制已在本机验证」**，只证明界面与前后端通信可用。图中「已用时间 / WPM」等数值由真实计时与真实收到的合成按键算出，不是预先写死的文案。
>
> 本版截图在 `docs/assets/screenshots/v3-2026-12-08/`；旧版截图原样保留在 `docs/assets/screenshots/v2-2026-12-05/` 与 `legacy-2026-12-04/` 以便对照，**旧图不代表当前界面**。v3 是修完背景分界与演示正文拼接问题后重新采集的一轮：6 张界面图（含 320 窄屏）全部由本轮隔离演示实拍，浏览器侧 8 项断言（无横向溢出、计时可用、正文无前导点/拼接、暂停、查找、停止三分结果、断线状态未知）全部通过。截图仍只是**静态外观**与页面状态核对，**不等于**真实录制、真实浏览器下载落盘或全面验收通过；复核记录见 `docs/visual-review-2026-12-08.md`。

**记录中** —— 已连接且后台正在录制；本页亲手发起该会话，因此计时可用。下方是已用时间、字符数、WPM 与最近的按键轨迹。正文是连贯的多行演示文本，没有循环回卷拼出来的前导点：

![记录中](docs/assets/screenshots/v3-2026-12-08/web-ui-live-full.png)

**已暂停** —— 收到服务端 `paused` 回执后状态变为「已暂停」、按钮变为「继续」：

![已暂停](docs/assets/screenshots/v3-2026-12-08/web-ui-paused-full.png)

**内容查找** —— 输入关键词后按 Enter 或点「查找」，选中首次匹配并显示行号：

![内容查找](docs/assets/screenshots/v3-2026-12-08/web-ui-search-full.png)

**已停止** —— 停止回执把三件事分开写：服务端存档结果、浏览器下载尝试、以及本页是否掌握完整会话。图中「已发起下载」只表示浏览器开始下载，不证明落盘成功。服务端存档一行来自停止回执里的 `saved` 布尔值：`true` 表示服务端保存函数返回成功，**不等于**磁盘持久性或回读校验；`false` 或缺失时页面明确写「未确认」，不会显示成功：

![已停止](docs/assets/screenshots/v3-2026-12-08/web-ui-stopped-result.png)

**断线状态未知** —— 后台服务中断后，连接标为「未连接」，录制状态明确写「状态未知」，不显示「已停止」；操作按钮全部禁用，页面每 2 秒重连：

![断线未知](docs/assets/screenshots/v3-2026-12-08/web-ui-disconnected-unknown.png)

**320 CSS 像素窄屏** —— 未出现横向溢出，主操作按钮仍可点到；长页面的渐变底色一直铺到页脚，不再出现白色硬分界：

![320 窄屏](docs/assets/screenshots/v3-2026-12-08/web-ui-width320.png)

## 🏗 系统架构

![keyboard-scan 系统架构](docs/assets/architecture.svg)

- 三个入口（`app.py` 窗口版、`app_tray.py` 托盘版、`server.py` 后台版）**共用同一个 `capture.Recorder` 内核**，捕获规则一致；只有 `server.py` 额外提供本机 Web 界面。
- 钩子线程持锁更新 `buffer + stats`，界面刷新与保存线程只读快照；产物只有本机 `recordings/` 下的 `.md` 与 `.txt`。
- 本版架构图由 [Archify](https://github.com/tt-a1i/archify) 基于**本轮实现提交 `916f4354e3f45f22d75fba033165e9bcaa5c0f02`** 的已提交源码重新生成：11 个组件、11 条连接，共 **20 处源码引用**逐条回查通过（`capture.py` / `server.py` / `app.py` / `app_tray.py` / `keyboard-recorder.html`），Archify 9/9 项产物检查通过，浏览器视觉检查 4 个视口 containment 全 pass。静态版为 [`docs/assets/architecture.svg`](docs/assets/architecture.svg)，交互版见 [`docs/architecture-keyboard-scan.html`](docs/architecture-keyboard-scan.html)。GitHub 的 README 与文件页都不会执行其中的 JavaScript，**下载到本地用浏览器打开**才能拖拽、缩放与查看节点详情。
- 节点第三行小标签（如 `各自 GUI 线程`）此前紧贴副标题：本轮把组件高度统一提到 72px、第三行基线随之下移，静态 SVG 中 `app.py` 节点三行 y 分别为 94 / 110 / 124。图例中 `buffer + stats` 与 `recordings/` 的类型标签从「数据库」改为「存储 / 状态」，不暗示生产环境存在数据库。`capture.Recorder` 等同类节点一致调整。
- **另：实施者的独立核验（不属于上面的控件矩阵）。** 静态 SVG 由交互页导出后，单独确认过：文件自包含（无外部字体/脚本/图片引用，内联 `<style>` 与字体子集）、`viewBox` 为 `0 0 1320 716`、含 11 个 `data-node-id` 节点，20 处源码引用来自 Archify validate 输出。
- 图里能直接对上本轮改动：`server.py` 的**每连接发送链**（FIFO、256 条预算、5s 绝对期限）、**淘汰与关闭**（关闭与取消共用 2s，未完任务保留追踪）、**`do_stop` + 保存回执**（旧定时句柄守卫、`stopped.saved` 布尔），以及 Web 前端的 `WS_URL` / `handleMessage` 协议入口。
- 交互版 HTML 的现有控件已逐项实测（headless Chrome 真实点击，不是读 DOM 推断）：主题切换与切回、放大/缩小/复位（缩放 100%→150%→100%，复位归零平移）、节点选择与详情面板（点击 `capture.Recorder` 后显示两条来源链接）、关闭详情、导出菜单、**导出 PNG 与下载 SVG 均成功落盘**、视觉风格切换、演示模式、节点查找。矩阵记录每条只保存链接数量与导出文件名/根节点/viewBox，见 `docs/assets/evidence/archify-controls-2026-12-08.json`。

## 📖 记录规则

不同按键的处理方式（三个版本行为一致）：

| 按键类型 | 是否入正文 | 说明 |
| --- | --- | --- |
| 英文字母 / 数字 / 标点 | ✅ 记录原字符 | 大小写与你实际输入一致 |
| 空格 | ✅ 记录为空格 | 界面标签显示为 `Space` |
| Enter | ✅ 记录为换行 | |
| Tab | ✅ 记录制表符 | 界面标签显示为 `Tab ⇥` |
| Backspace | ✅ 删除上一字符 | 见下方「净输入」说明 |
| 中文 IME 组字中（拼音） | ❌ 不记录 | 避免把拼音字母混进中文 |
| 中文 IME 上屏 | ✅ 记录整段中文 | 词组、整句一次性写入 |
| Ctrl+字母等控制组合 | ❌ 完全忽略 | 控制字符会变成乱码 |
| 方向键 / F1-F12 / Shift 等 | ❌ 不入正文 | 但计入「总按键次数」统计，界面显示彩色标签 |
| 暂停期间的所有按键 | ❌ 完全忽略 | 恢复后继续记录 |

**关于「净输入」语义**：退格会真实删除缓冲里已记录的上一字符（跨行也会删掉换行），与你在编辑器里按退格的效果一致。所以存档是"最终留下的文本"，而不是逐键日志。想留逐键痕迹的话，看 Web 界面的按键轨迹标签。

**应用识别方式**：取前台窗口标题，按 ` - ` 分隔取最后一段作为应用名（如 `README.md - Visual Studio Code` → `Visual Studio Code`）；没有分隔符的标题（如 `微信`）直接用标题。

## ⚙️ 工作原理

```
pynput 键盘钩子线程                    UI / 保存线程
────────────────────                ─────────────────────
_on_press(key)
  ├─ 检查 recording / paused ──否──▶ 忽略
  ├─ GetForegroundWindow()  → 前台窗口句柄 + 应用名（统计用）
  ├─ ImmGetCompositionStringW
  │    ├─ 组字中(GCS_COMPSTR) ────▶ 忽略原始字母
  │    └─ 已上屏(GCS_RESULTSTR) ──▶ 写入合成中文
  └─ 普通按键 _fmt(key) ──────────▶ 过滤控制字符后写入缓冲
        │
        ▼ （全程持锁）
   buffer + stats  ◀────────────── 定时读取 → 生成 .md / .txt
```

- **缓冲与统计**由钩子线程在锁保护下更新，界面刷新与文件保存线程只读快照，无竞态
- **自动保存**：GUI 版用 tkinter 定时器、托盘版用 `threading.Timer`、后台版用独立线程，均为追加式全量重写（文件小，开销可忽略）
- **WPM 计算**：`新增字符 ÷ 5 ÷ 分钟数`，是打字测速的通用折算口径

## 📦 快速使用

### 方式一：运行 EXE（实验性，成品未启动验证）

> ⚠️ **本版两个 EXE 是实验性 Windows 构建，从未被启动过。** 它们只通过了包内依赖/资源审计与隔离导入冒烟（探针不调用 `Listener.start()`），GUI 绘制、托盘交互、真实 IME 捕获、真实落盘均未验证，因此**不提供「双击即用 / 已可用」的保证**。想稳妥使用请按[方式二](#方式二从源码运行)运行源码。

1. 从 [Releases](../../releases) 下载 `keyboard-recorder-v1.1.0-preview.2.exe`（GUI 版）或 `keyboard-recorder-tray-v1.1.0-preview.2.exe`（托盘版）；旧版文件名 `keyboard-recorder.exe` 属于 `v1.0.0`
2. 运行前请知悉：`--uac-admin` 构建会在启动时**申请管理员权限**，程序随后立即安装**全局键盘钩子**开始捕获任意窗口的按键——这两点都在你双击后立刻发生
3. 若系统弹出安全警告，**不要为了运行未验证产物而关闭杀毒或绕过提示**；请先核对来源与 SHA256（见 Release 说明），存在告警就停止运行并自行排查
4. 选择时长 → 点击「开始记录」，切到任意窗口打字即可（以上为按源码推断的正常流程，本版**未在成品上实际走通**）

> **这两个 EXE 不是 Web 版。** 包内审计确认它们不含 `keyboard-recorder.html`、`websockets` 或 `server.py`，只有 GUI / 托盘入口。README 本页描述的 Web 界面与 `server.py` 停止链修复，须按[方式二](#方式二从源码运行)检出 `v1.1.0-preview.2` 源码运行 `server.py`；构建绑定 `310660e` 也不代表启动 GUI / 托盘就能用 Web。
>
> **`keyboard-recorder.exe` 这个文件名属于旧版 `v1.0.0` 的构建。** 本版新产物用独立文件名 `keyboard-recorder-v1.1.0-preview.2.exe` / `keyboard-recorder-tray-v1.1.0-preview.2.exe`，只挂在 `v1.1.0-preview.2` Release 下，**不覆盖**旧资产。构建与核查范围见[从源码打包 EXE](#-从源码打包-exe)。

### 方式二：从源码运行

```bash
# 0. 获取本轮源码：直接 clone 会落在旧 main（不含本版改动），需检出发布 tag
git clone https://github.com/cv-superding/keyboard-scan.git
cd keyboard-scan
git fetch --tags
git checkout v1.1.0-preview.2

# 已有旧 clone 时：安全获取并切换，不清理你已有的工作区
git fetch --tags origin
git checkout v1.1.0-preview.2

# 1. 创建虚拟环境并安装依赖
python -m venv venv
venv\Scripts\pip install pynput websockets pillow pystray

# 2. 按需选择运行方式
venv\Scripts\python app.py                    # 全功能 GUI 窗口版
venv\Scripts\python app_tray.py               # 系统托盘版（无主窗口）
venv\Scripts\python server.py                 # 无界面后台版（纯命令行）
venv\Scripts\python server.py --duration 300  # 录制 5 分钟后自动停止
venv\Scripts\python server.py --save-interval 10  # 每 10 秒存盘
```

### 三种版本怎么选

| 版本 | 适合场景 | 特点 |
| --- | --- | --- |
| `app.py` 窗口版 | 日常使用，想随时看进度 | 全功能界面：实时预览、按键轨迹、暂停、复制 |
| `app_tray.py` 托盘版 | 挂后台，偶尔瞄一眼状态 | 无窗口，仅托盘图标 + 右键菜单，tooltip 显示进度 |
| `server.py` 后台版 | 无 GUI 环境 / 想用浏览器看 | 纯命令行，配合 Web 界面（可选） |

### Web 界面（配合 server.py）

启动 `server.py` 后打开 <http://127.0.0.1:8000>。页面把**连接、录制、请求确认、浏览器下载、服务器存档**分开表达：

- **连接与录制独立。** 断线时连接显示「未连接」，录制显示「状态未知」，不会写成「已停止」；页面每 2 秒自动重连。
- **操作要等回执。** 开始、暂停/继续、停止、重置发送后进入「等待确认」，收到对应消息才更新状态；超时或断线提示未确认，不自动重试，也不重复发送。
- **录制中锁定时长。** 自定义时长必须是正整数（空值、0、负数、小数都会被拒绝并给出可见提示）。
- **正文只读且同源。** 显示、查找、复制与字符统计都取同一份已捕获正文；查找用 Enter 或按钮触发，选中首次匹配并显示行号。
- **停止结果分三行写清。** 服务端存档结果（以停止回执的 `saved` 为准）、浏览器下载尝试（只表示已发起）、以及本页是否掌握完整会话。
- **后台可能先行录制。** 服务启动即开始捕获，网页打开前就可能已在记录；关闭页面不代表停止。记录范围为任意窗口，内容以明文保存在本机 `recordings/`。

## 📁 项目结构

```
keyboard-scan/
├── app.py                    # GUI 桌面程序（tkinter + Pillow）
├── app_tray.py               # 系统托盘版（pystray，无主窗口）
├── capture.py                # 统一捕获内核（pynput + IME + 统计，三版共用）
├── server.py                 # 无界面后台服务（WebSocket + HTTP，仅监听本机）
├── keyboard-recorder.html    # Web 前端界面（可选，配合 server.py 使用）
├── recordings/               # 输出目录（运行时自动创建，.gitignore 已排除）
├── docs/
│   ├── assets/
│   │   ├── banner-v3/
│   │   │   └── banner-keyboard-scan.png    # README 横幅（v3，用户已确认采用）
│   │   ├── banner-v2/
│   │   │   └── banner-keyboard-scan.png    # 候选 v2（未通过，保留以便回滚）
│   │   ├── banner-keyboard-scan.png        # 初版横幅（保留以便回滚）
│   │   ├── architecture.svg                # 架构图静态版（README 用）
│   │   └── screenshots/                    # 真实 Web 界面截图（后端已隔离）
│   │       ├── legacy-2026-12-04/          # 旧版页面截图（原样保留，仅供对照）
│   │       │   ├── web-ui-live-full.png
│   │       │   ├── web-ui-paused-full.png
│   │       │   └── web-ui-search-full.png
│   │       ├── v3-2026-12-08/              # 本版页面与架构截图（本轮隔离实拍）
│   │       │   ├── web-ui-live-full.png        # 记录中
│   │       │   ├── web-ui-paused-full.png      # 已暂停
│   │       │   ├── web-ui-search-full.png      # 内容查找命中
│   │       │   ├── web-ui-stopped-result.png   # 停止：存档/下载/会话三分结果
│   │       │   ├── web-ui-disconnected-unknown.png  # 断线：录制状态未知
│   │       │   ├── web-ui-width320.png         # 320 CSS 像素窄屏
│   │       │   ├── architecture-html-1440.png  # 本版架构交互页（浅色全页）
│   │       │   └── architecture-svg-1100.png   # 本版静态 SVG 渲染
│   │       ├── v2-2026-12-05/              # 上一版页面截图（保留对照）
│   │       ├── architecture-html-1280.png  # 旧基线架构截图（保留对照，非本版）
│   │       └── architecture-svg-1100.png   # 旧基线架构截图（保留对照，非本版）
│   ├── architecture-keyboard-scan.html     # 架构图交互版（下载后本地打开）
│   ├── CHANGELOG.md                        # 版本变更记录
│   └── demo/
│       ├── run_isolated_demo.py            # 隔离演示驱动（合成数据，无真实捕获）
│       └── generate_banner_single_account.py  # 横幅生成薄封装（无密钥常量）
├── tests/                    # 离线回归测试（127.0.0.1 临时端口）
├── pytest.ini
├── LICENSE                   # MIT 许可证
├── dist/
│   └── keyboard-recorder.exe # 打包输出目录（执行打包命令后生成，未入库）
└── README.md
```

## 📄 输出格式

每轮记录在 `recordings/` 下生成两个同名文件。

**`keyboard-recording-YYYYMMDD-HHMMSS.md`** — 完整报告，长这样：

`````markdown
# 键盘输入记录（全局捕获 · 自动保存）

> 由「睡莲 · 全局键盘输入记录器」自动生成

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
| 换行次数 | 38 |
| 退格次数 | 66 |
| 输入法上屏 | 320 字符 |
| 平均速度 | 82.3 WPM |

**最常按键**：空格×98、e×76、t×63、a×52…
**按应用分布**：Visual Studio Code×520 字符、微信×300 字符…

## 输入内容

````text
（捕获到的输入正文）
````
`````

**`keyboard-recording-YYYYMMDD-HHMMSS.txt`** — 纯正文，与上面代码块里的内容完全一致，方便脚本处理 / 导入其他工具。

> 正文代码块使用 4 个反引号围栏：就算你录的内容里本身包含 \`\`\`（写代码时很常见），也不会截断报告结构。

## 🔨 从源码打包 EXE

```bash
venv\Scripts\pip install pyinstaller

# 窗口版
venv\Scripts\pyinstaller --noconsole --uac-admin --onefile --name keyboard-recorder app.py

# 托盘版
venv\Scripts\pyinstaller --noconsole --uac-admin --onefile --name keyboard-recorder-tray app_tray.py
```

`--uac-admin` 让 EXE 启动时自动请求管理员权限（全局钩子需要）。打包产物在 `dist/` 下。

### 本机构建事实（2026-12-08，如实记录）

- **补齐依赖**：此前构建失败是因为本机缺 `pynput` / `pystray`。本轮在仓库内新建专用隔离环境 `.work/venv-build`，从官方 PyPI 安装 `pynput 1.8.2`、`pystray 0.19.5` 及其声明依赖 `six 1.17.0`，并固定 `pillow 11.0.0`、`websockets 17.4`、`pyinstaller 6.22.2`。**全局与共享环境未改动**（全局 `pip list` 仍无 `pynput`/`pystray`）。
- **构建结果**：按 README 原有参数构建成功，两个入口都产出了单文件 EXE，`pynput`/`pystray` 不再出现在缺失模块警告里。
- **包内容审计**：GUI 包含 `pynput` Windows 后端、tkinter 与 Tcl/Tk 资源、Pillow；托盘包含 `pynput` 与 `pystray` Windows 后端。两者都不含 `websockets`（GUI/托盘入口本就不使用它）、不含测试/演示模块、不含 `keyboard-recorder.html`、`recordings/` 或 `docs/`。
- **隔离冒烟**：另建一个只导入依赖、从不调用 `Listener.start()` 的探针 EXE，在冻结环境下确认 `pynput` Windows 后端、`pystray` Windows 后端、Pillow、tkinter、`capture.Recorder` 都能从包内加载，`listener_installed: false`。
- **未验证**：**没有启动两个成品 EXE**——它们启动即调用 `rec.start_capture()` 安装真实全局键盘钩子。GUI 绘制、托盘交互、真实 IME 捕获、真实录制落盘均未验证。
- 版本、命令、SHA256、包内审计与未验证项见 [`docs/assets/evidence/build-2026-12-08.json`](docs/assets/evidence/build-2026-12-08.json)；构建日志与探针保留在 `.work/`（未入库，含本机绝对路径）。

## ❓ FAQ

**为什么建议管理员运行？**
全局键盘钩子要收到所有窗口的按键，普通权限收不到高权限窗口（如管理员身份开的终端）的输入；日常使用普通权限也能录到大部分场景。

**为什么有的按键没被记录？**
按[记录规则](#-记录规则)逐类排查：Ctrl+字母被过滤、方向键等特殊键只计统计不入正文、IME 组字中的拼音不录入、暂停期间全部忽略。

**中途按了退格，存档里还能找到打错的内容吗？**
不能——本工具是"净输入"语义，退格会真实删除。需要逐键痕迹的话用 Web 界面的按键轨迹。

**暂停之后，限时倒计时会停吗？**
不会。暂停只挂起捕获，选择时长的倒计时按实际时间继续走，到点照常自动停止保存。

**不限时挂后台好几天会出问题吗？**
缓冲上限 100 万字符，超出丢弃最早内容并在统计表格中注明截断量，内存占用有界。

**Web 页面打不开 / 显示未连接？**
确认 `server.py` 正在运行；端口是 8000（页面）和 8765（WebSocket），只监听本机；页面会每 2 秒自动重连。

**杀毒软件报毒怎么办？**
先核对来源与校验值：确认下载自本仓库 Release，并用 Release 说明里的 SHA256 比对。**若存在告警，停止运行并自行排查**，不要直接添加信任或绕过安全提示——本版 EXE 本身未经验证。想规避未验证产物，可用上面「从源码运行/打包」自行构建。

## 🐞 停止链：已修复与仍存在的边界

### 已修复（2026-12-05 / 2026-12-08 补）

**2026-12-08 素材层补修（不改捕获与协议）。**

- 长页面背景渐变与纯白硬分界：根因是 `background-attachment: fixed` 只覆盖视口。改为在 `html` 层铺一条不重复的线性渐变、`body` 层用 `background-size: 100% 100%` 的四层径向渐变，底色铺满整份文档。桌面 1280 与 320 窄屏实测 `tailGap` 分别为 48px / 30px，无横向溢出。
- 演示正文前导点 / 拼接：根因在演示驱动的打字循环无限回卷，把上一遍结尾的 `.` 拼到下一遍开头。改为有界重复（默认 3 遍）并用空行分隔，正文首行实测为 `Local keyboard capture demo.`，无前导点。
- 架构素材：旧 SVG/截图仍停在 `383f301`，且说明卡标题重复、页脚取景不全。已基于 `916f435` 重新生成 SVG 与交互 HTML，并重截无黑边、页脚完整的新图。

### 已修复（2026-12-05）

**`do_stop()` 的 `UnboundLocalError`。** 原实现读取并赋值模块级 `auto_stop_handle`，但函数内只声明了 `global recording`，于是第一行读取就抛 `UnboundLocalError`：捕获确实停了，但异常发生在保存与 `stopped` 广播之前，前端停在「记录中/已暂停」，本轮最终内容不落盘。

现已修复：`do_stop` 补上 `global auto_stop_handle`，并让到时回调携带**自己所属的定时句柄**做身份守卫——上一轮已入队、却在新会话开始后才执行的迟到回调，不会再停掉新一轮录制。回归覆盖手动停止、到时停止、无定时器、重复停止、空缓冲、旧句柄取消后越过到期点、迟到回调、多客户端 fan-out 与保存失败可见性（`tests/test_stop_chain.py`）。

**跨连接的过期 `stopped`。** 停止时若正有一条慢连接，旧的 `stopped` 可能晚于新会话的 `started` 到达，前端于是误报「已停止」。现为每条连接维护一条发送链：投递顺序在调用时同步登记，同一连接上消息到达顺序等于服务端发起顺序；慢连接只拖慢自己，广播等待有上限，控制流程不被单条连接卡死。新会话的 `started` 同时广播给所有连接并带 `fresh: true`，其余页面不再停留在过期状态。回归见 `tests/test_protocol_order.py`（含真实 `ws_handler` 的可控 `await` 交错反例，不是让测试串行）。

### 仍存在的边界（如实记录，不声称已解决）

- **保存结果只是一个布尔回执，不是端到端落盘保证。** `stopped` 现在携带 `saved: true/false`：`true` 表示 `save_markdown()` 的两次写入（`.md` 与 `.txt`）都没有抛异常；`false` 表示其中至少一次失败，页面显示「服务端回执：写入失败，存档结果未确认」。字段缺失时（旧客户端/旧服务端混用）页面显示「服务端保存结果未确认」。**这三种情况都不做磁盘持久性、fsync 或写后回读校验**，因此「已写入」只代表保存函数返回成功，不构成端到端落盘证明。新增字段只增不改，旧客户端会忽略它、行为与之前一致。
- **浏览器下载没有完成确认。** 停止后页面只发起下载，文案固定为「已发起下载；浏览器是否保存成功无法确认」。
- **重连不能补齐历史。** `connected` 会带回当前真实录制状态与时长配置，但**不提供开始时间**，也不回放历史正文；中途打开或断线重连的页面会把已用时间显示为「—」、字符数标为「≥」，不会把本地重新计时冒充完整会话时长。
- **暂停仍是 toggle。** `pause` 消息语义未改；页面在等待回执期间锁定按钮，超时或断线只提示「未确认」，不自动重试。
- **未做真实端到端。** 上述验证都在 fail-closed 假 `pynput`、合成缓冲与隔离目录下完成，没有加载真实键盘钩子，也没有在真实浏览器长跑中复现。
- **未验证的交付面（源码预发布保留）。** 真实键盘钩子在真实桌面上的行为、真实移动设备与辅助技术（读屏等）下的可用性、磁盘持久性与写后文件回读、浏览器下载是否真正落盘，均未验证。界面截图（`v3-2026-12-08`）已于 2026-12-08 由模型原生视觉逐张查看，并由隔离演示的浏览器断言核对状态；架构图已基于 `916f435` 重新生成并逐项实测交互控件——但这些都是**静态外观 / 隔离环境下的交互**核对，**不构成真实录制、真实钩子或全面生产验收通过**。测试 63 项于 2026-12-08 在含真实依赖的隔离环境中重跑通过（`63 passed`），仍非 CI、非独立实跑。EXE 已构建并通过包内审计与隔离导入冒烟，但**成品未启动**（启动即装真实钩子），详见[本机构建事实](#本机构建事实2026-12-08如实记录)。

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
- **杀毒告警**：Windows Defender 等可能对 PyInstaller 单文件 EXE 报警。本版 EXE 未经运行验证，出现告警请先核对来源与 SHA256，**停止运行并排查**，不要为了运行未验证产物而关闭杀毒或添加信任
- **中文输入法**：三版本均支持记录拼音/五笔等 IME 合成上屏的中文（原始拼音不录入）；个别输入法的非常规行为可能存在兼容差异
- **暂停与限时的关系**：暂停只挂起捕获，限时录制的选择时长（倒计时）仍按实际时间流逝计算
- **隐私提示**：这是记录自己键盘输入的工具，记录内容含敏感信息（密码等）时请自行妥善保管 `recordings/` 目录；暂停功能可用于临时跳过敏感输入
- **保存位置**：文件保存在 EXE 同目录下的 `recordings/` 文件夹中

## 🧪 文档素材的复现方式

README 里的截图和架构图都能在本地重新生成，全程不需要真实按键、不需要外网：

```bash
# 1) 隔离演示：真实页面 + 真实 handler/WebSocket，合成按键，录制目录指向临时位置
python -B docs/demo/run_isolated_demo.py --record-dir .work/demo-recordings --repeat 3
#    然后浏览器打开 http://127.0.0.1:8011/ ；结束方式：Ctrl+C 或创建 .work/stop 文件
#    演示正文默认重复 3 遍，每遍之间用空行分隔（--repeat 可调；--typing-delay 可延后开打）

# 2) 架构图：基于固定提交重新校验、交付并做浏览器视觉检查
#    注意：以下命令依赖本地 .archify/ 生成目录，该目录不入库。
#    未保留该目录时请先用 Archify 重新生成，或直接跳过此步——
#    仓库已提供 docs/assets/architecture.svg 与 docs/architecture-keyboard-scan.html 可直接阅读。
node <archify>/bin/archify.mjs validate architecture \
  .archify/architecture-keyboard-scan-v3/candidate.json \
  --repo-root . --quality showcase --json
node <archify>/bin/archify.mjs deliver architecture \
  .archify/architecture-keyboard-scan-v3/candidate.json \
  docs/architecture-keyboard-scan.html \
  --repo-root . --quality showcase --json
node <archify>/bin/archify.mjs visual-check \
  docs/architecture-keyboard-scan.html --json
```

> 静态 SVG 不再依赖独立的 `export-svg.mjs`（当前 Archify 版本没有这个入口）。请用浏览器打开 `docs/architecture-keyboard-scan.html`，点右上角「导出 → SVG」下载自包含 SVG，再覆盖 `docs/assets/architecture.svg`；导出菜单里的 PNG 同理。本版这两条导出路径都已在 headless Chrome 中实际点击验证过。

演示驱动的安全边界：导入 `capture` 之前先注入 fail-closed 的假 `pynput`（任何启动真实监听器的调用都会 `AssertionError`），前台窗口与 IME 查询替换为进程内合成桩，拒绝写入生产 `recordings/`。WebSocket 仍走生产代码的 Origin 精确白名单，只是把允许来源改为本次回环端口。

横幅由 `docs/demo/generate_banner_single_account.py` 封装调用（薄 wrapper，不含任何密钥常量），固定使用主账号与单一图像模型、不轮换备用账号；提示词只含公开项目摘要，不上传截图或输入日志。当前引用的是 **v3**（`docs/assets/banner-v3/`，提示词见 `docs/assets/evidence/banner-prompt-v3.txt`），**已由用户于 2026-12-05 确认采用**；v2 与初版分别保留在 `docs/assets/banner-v2/` 和 `docs/assets/banner-keyboard-scan.png` 以便回滚。该确认来自用户本人；此外 2026-12-08 的模型原生视觉复核已实际查看现行横幅，天空、草地与米白键盘及标题、副标题完整清楚，可保留（详见 `docs/visual-review-2026-12-08.md`）。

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
