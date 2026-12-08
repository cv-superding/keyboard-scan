# 变更记录

本文件记录各版本相对上一版的改动，只写**实际做过并留证**的内容；未验证的部分单独标出。

## v1.1.0-preview.2 — 2026-12-08（源码预发布）

相对 `v1.1.0-preview.1`（tag 内源码提交 `b5f9c51`）。

### 修复

- **长页面背景硬分界**：`keyboard-recorder.html` 原用 `background-attachment: fixed`，固定背景只覆盖视口，长页面下半段露出纯白。改为 `html` 层不重复线性渐变 + `body` 层 `background-size: 100% 100%` 的四层径向渐变，底色铺满整个文档。桌面与 320 窄屏均无横向溢出，文档尾部留白分别为 48px / 30px。
- **演示正文前导点与拼接**：`docs/demo/run_isolated_demo.py` 的打字循环按 `SCRIPT[i % len]` 无限回卷，把上一遍结尾的 `.` 拼到下一遍的 `The ...` 前。改为有界重复（`--repeat`，默认 3 遍）+ 空行分隔，新增 `--typing-delay` 便于页面先建立会话。
- **架构素材过期**：`docs/assets/architecture.svg` 与架构截图仍基于 `383f301`。已按本轮实现提交 `916f435` 重新生成，修正说明卡标题重复、页脚取景不全与截图黑边。

### 文档与素材

- 新增 `docs/assets/screenshots/v3-2026-12-08/`：6 张 Web 界面截图 + 2 张架构截图，全部本轮实拍。
- 新增 `docs/assets/evidence/archify-controls-2026-12-08.json`：架构交互页控件实测矩阵（13/13 通过）。
- 新增 `docs/assets/evidence/isolated-demo-v3.json`：隔离演示采集结果与 8 项浏览器断言。
- 更新 `README.md`：新截图、架构基线 `916f435` + 20 处源码引用、构建事实、复现命令。
- 更新 `docs/visual-review-2026-12-08.md`：追加 v3 素材的原生视觉复核结论。

### 验证范围（如实记录）

| 项目 | 结果 | 性质 |
| --- | --- | --- |
| 离线回归 | `63 passed`（Python 3.13.5，本机） | 实现者本地，非 CI |
| 隔离演示 | 6 张截图，8/8 断言通过，`real_capture_started: false` | 合成按键 + 真实 handler/WebSocket |
| 架构产物 | Archify validate 9/9、deliver 成功、visual-check 4 视口 pass | 自动化 + 浏览器 |
| 架构控件 | 主题/缩放/复位/节点详情/导出 PNG+SVG/风格/演示/查找 13/13 | headless Chrome 真实点击 |
| EXE 构建 | 首轮缺 `pynput`/`pystray`，未产出可用产物；**第二轮已补齐依赖并构建**（见下文） | 构建成功，成品未启动 |
| 真实键盘钩子 | 未验证 | 明确未做，不在本版声明范围内 |

### 未变

- `main` 分支、`v1.0.0` 与 `v1.1.0-preview.1` 的 tag / Release / 资产均保持原样。
- 捕获内核、WebSocket 协议、停止链与有界投递的实现逻辑未改；本轮只改前端样式、演示驱动与文档素材。

## v1.1.0-preview.2 后续图文修订 — 2026-12-08（第二轮）

在 `310660e` 之后追加的**图文提交**，不改变 tag `v1.1.0-preview.2` 的指向，也不改变应用源码。

### 架构排版

- 组件高度统一由 60/56 提到 **72**，第三行小标签基线从 `y=112` 下移到 `y=124`，与副标题 `y=110` 拉开行距；`app.py / app_tray.py`、`capture.Recorder`、`buffer + stats`、`recordings/`、`server.py`、`do_stop`、`淘汰与关闭` 等同类节点一致调整。
- 静态 SVG `viewBox` 由 `1320×700` 调整为 `1320×716`，为图例留出空间。
- 图例中 `buffer + stats` 与 `recordings/` 的类型标签由「数据库」改为「存储 / 状态」，不暗示生产环境存在数据库。
- 重新执行 Archify validate（9/9）、deliver、visual-check（4 视口 pass），并重跑 13 项控件实测（13/13）。

### 证据与文案口径

- `docs/assets/architecture.svg`、`docs/architecture-keyboard-scan.html`、两张架构预览图与 visual-check 产物已按新 blob 重生成；**6 张 Web 界面截图字节未变**。
- README 截图规格改为「桌面视口 1280×1000 + 窄屏视口 320×900，均全页、DPR1」，不再把全页 PNG 物理高度当视口。
- 视觉复核记录区分 6 张 Web 隔离合成演示实拍与 2 张架构 HTML/SVG 渲染；控件描述收窄为「显示两条来源链接 / 下载 SVG」，矩阵只记链接数与导出文件名/根节点/viewBox。
- 20 处源码引用回查、SVG 自包含检查列为实施者独立核验（`docs/assets/evidence/archify-audit-v4.json`），不算作小 UI 复核。
- `real_capture_started: false` 明确标注为演示驱动启动日志的回执文字，不是 `isolated-demo-v3.json` 的结构化字段。

### 打包

- 在仓库内专用隔离环境 `.work/venv-build` 安装 `pynput 1.8.2`、`pystray 0.19.5`、`six 1.17.0`，固定 `pillow 11.0.0`、`websockets 17.4`、`pyinstaller 6.22.2`；全局环境未改动。
- 构建 `keyboard-recorder.exe`（14,990,319 字节）与 `keyboard-recorder-tray.exe`（11,961,899 字节），绑定提交 `310660e`；包内审计确认含 Windows 后端、无测试/演示/HTML/recordings 残留。
- 独立导入冒烟探针在冻结环境确认依赖可加载，`listener_installed: false`；**成品 EXE 未启动**。
- 证据见 `docs/assets/evidence/build-2026-12-08.json`。

### 未变

`main`、`v1.0.0`、`v1.1.0-preview.1` 与 `v1.1.0-preview.2` 的 tag 指向均未改动；旧 EXE 资产未覆盖。

## v1.1.0-preview.2 发布文案一致性修正 — 2026-12-08（第三轮）

纯文案修正，不改源码、不重构建、不重传资产、不移动 tag。

- Release 正文顶部新增「当前状态」段：两个 EXE 已附、成品未启动验证、tag 未移动；首次发布时的「未附带 EXE / 缺 `pynput`、`pystray`」原文保留，但标注为补齐依赖前的历史状态。
- README「方式一」去掉「推荐 / 双击即用」的可用性暗示，改为「实验性 Windows 构建，成品未启动验证」，并说明启动即申请管理员权限、立即安装全局键盘钩子；FAQ 与注意事项中的杀毒条目改为「核对来源与 SHA256，存在告警即停止运行并排查」，不再建议直接添加信任。
- README 与 Release 明确：两个 EXE 仅 GUI / 托盘入口，不含 Web 界面、`websockets` 或 `server.py`；Web 与停止链修复须检出 tag 源码运行 `server.py`。构建绑定 `310660e` 不代表成品能提供 Web。
