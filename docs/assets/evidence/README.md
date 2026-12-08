# 证据文件

本目录存放 README 与视觉复核中各项结论的可复核证据，均为本地生成、不含凭据。下表只列**已入库**的文件；更早一轮的历史回执（如横幅生成回执、修复前 `do_stop` 回溯、旧版演示启动日志）只保留在本地，不入库。

| 文件 | 内容 | 复现方式 |
| --- | --- | --- |
| `banner-prompt-v3.txt` | 现行 v3 横幅实际发送的英文 prompt | 仅含公开项目摘要与风格描述 |
| `isolated-demo-v3.json` | **本轮**隔离演示采集结果：6 张截图对应的页面状态 + 8 项浏览器断言 + 版式测量 | `python -B docs/demo/run_isolated_demo.py --repeat 1 --typing-delay 20`，再由 headless Chrome 驱动采集 |
| `archify-controls-2026-12-08.json` | **本轮**架构交互页控件实测矩阵（13/13）：主题、缩放、复位、节点详情、导出 PNG/SVG、风格、演示模式、节点查找 | headless Chrome CDP 真实点击，逐项读取计算样式与下载文件 |
| `sha256sums-v3.txt` | **本轮**架构 SVG、交互 HTML、8 张 v3 截图与两份证据 JSON 的哈希 | `sha256sum` |

## 未包含的内容

- 不含 API key、Authorization 头、base URL 或任何账号配置。
- 不含真实按键录制、真实前台窗口标题或用户输入日志。
- `isolated-demo-v3.json` 对应的画面内容均为合成演示数据，启动回执为 `real_capture_started: false`。
- 更早一轮的横幅生成回执与历史回溯文件未入库，只在本地保留。
