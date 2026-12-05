#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""单账号单模型薄 wrapper：加载 zcode-gpt-image2 的 generate_assets.py。

为什么需要它：技能脚本的 load_accounts 会构造「主账号 + 备份账号」池，并在
401/403/429 时自动轮换到备份账号及其 model。本任务只授权主账号
（pool[0]）＋ agnes-image-2.5-flash，因此这里用 runpy 加载原脚本、仅在内存中
包装 load_accounts：取原逻辑得到的 pool[0]，断言 model 确为目标值，并只返回
这一个账号（池长为 1，轮换分支不会触发）。

本文件不含任何密钥常量；凭据只在技能脚本内部从既有配置读取并用于该账号
的 API 认证。不修改技能、不改全局配置、不写任何含 key 的文件。

用法（与技能脚本参数一致）：
    python -B docs/demo/generate_banner_single_account.py --name ... --dry-run
"""
import io
import json
import os
import re
import runpy
import sys
import contextlib

SKILL_SCRIPT = os.path.join(
    os.path.expanduser("~"), ".orca", "bots", "git", "skills",
    "zcode-gpt-image2", "scripts", "generate_assets.py",
)
REQUIRED_MODEL = "agnes-image-2.5-flash"

_KEY_RE = re.compile(r"sk-[A-Za-z0-9_\-]{6,}")
_AUTH_RE = re.compile(r"(?i)(authorization\s*[:=]\s*)(\S+)")


def scrub(text):
    """过滤凭据：去掉 sk- 形式的 key 与 Authorization 头值。"""
    text = _KEY_RE.sub("sk-***", text)
    return _AUTH_RE.sub(lambda m: m.group(1) + "***", text)


def main():
    if not os.path.isfile(SKILL_SCRIPT):
        print("error: skill script not found", file=sys.stderr)
        return 1

    g = runpy.run_path(SKILL_SCRIPT, run_name="generate_assets_module")
    orig_load_accounts = g["load_accounts"]

    def single_account_pool(cfg, args):
        pool = orig_load_accounts(cfg, args)
        if not pool:
            raise SystemExit("error: 未配置任何可用账号")
        acc = pool[0]
        model = acc.get("model") or ""
        if model != REQUIRED_MODEL:
            raise SystemExit(
                f"error: 主账号 model 为 {model!r}，不是 {REQUIRED_MODEL!r}；"
                "按授权停止，不切备用账号/其他模型"
            )
        # 只保留主账号：池长 1，技能内的 failover 分支不会触发。
        return [acc]

    g["load_accounts"] = single_account_pool

    dry_run = "--dry-run" in sys.argv
    buf_out, buf_err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
        try:
            rc = g["main"]()
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else 1

    out, err = buf_out.getvalue(), buf_err.getvalue()

    if dry_run:
        # 安全 dry-run：只回报 apiKeyConfigured / model / 尺寸，不打印 baseUrl。
        try:
            data = json.loads(out)
            print(json.dumps({
                "apiKeyConfigured": data.get("apiKeyConfigured"),
                "model": data.get("model"),
                "assets": [{"type": a["type"], "size": a["size"]} for a in data.get("assets", [])],
            }, ensure_ascii=False, indent=2))
        except Exception:
            print(scrub(out), end="")
    else:
        print(scrub(out), end="")
    if err:
        print(scrub(err), file=sys.stderr, end="")
    return rc


if __name__ == "__main__":
    sys.exit(main())
