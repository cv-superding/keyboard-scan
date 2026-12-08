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
| EXE 构建 | PyInstaller 机制可用，但缺 `pynput`/`pystray`，产物不可启动 | **未发布 EXE** |
| 真实键盘钩子 | 未验证 | 明确未做，不在本版声明范围内 |

### 未变

- `main` 分支、`v1.0.0` 与 `v1.1.0-preview.1` 的 tag / Release / 资产均保持原样。
- 捕获内核、WebSocket 协议、停止链与有界投递的实现逻辑未改；本轮只改前端样式、演示驱动与文档素材。
