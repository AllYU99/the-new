#!/usr/bin/env python3
"""
main.py — 大麦网门票监控与抢票辅助 入口
==========================================
本代码仅供个人学习交流，严禁用于商业倒卖、黄牛行为或非法牟利。

用法:
    # 基础 (YAML 配置)
    python main.py

    # 命令行覆盖
    python main.py --sku-id 1234567890 --bark-key "yourkey"

    # 仅探测 (dry-run)
    python main.py --dry-run

    # 高频模式 (200ms ~ 500ms)
    python main.py --min-interval 0.2 --max-interval 0.5

架构:
    requester.py → MTOP签名 + subpage HTTP 请求
    parser.py    → JSON 解析 + 可售判定
    monitor.py   → 异步监控循环
    opener.py    → webbrowser 打开下单页
    notifier.py  → Bark/Server酱 推送
    config.yaml  → 可配置参数
"""

import argparse
import asyncio
import os
import sys

# Windows 控制台 UTF-8 兼容
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def load_config(path: str) -> dict:
    """加载 YAML 配置 (无需 PyYAML，简单的 key: value 解析)"""
    if not os.path.exists(path):
        print(f"[WARN] Config file not found: {path}, using defaults")
        return {}

    cfg = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("-"):
                continue
            if ":" in line and not line.startswith(" "):
                key, _, val = line.partition(": ")
                # Remove quotes
                val = val.strip().strip('"').strip("'")
                # Skip nested (handled by CLI args)
                if val and not val.startswith("{"):
                    cfg[key] = val
    return cfg


async def main():
    parser = argparse.ArgumentParser(
        description="Damai.cn Ticket Monitor (educational use only)"
    )

    # 目标
    parser.add_argument("--item-id", default="", help="大麦商品ID")
    parser.add_argument("--perform-id", default="", help="场次ID")
    parser.add_argument("--sku-id", default="",
                        help="目标票档ID (逗号分隔多票档)")

    # 轮询
    parser.add_argument("--min-interval", type=float, default=0.5)
    parser.add_argument("--max-interval", type=float, default=1.0)
    parser.add_argument("--jitter", type=int, default=100)

    # 通知
    parser.add_argument("--bark-key", default="", help="Bark推送key")
    parser.add_argument("--sc-key", default="", help="Server酱SendKey")

    # 下单页
    parser.add_argument("--no-open", action="store_true",
                        help="不自动打开下单页")
    parser.add_argument("--platform", default="h5",
                        choices=["h5", "alipay", "pc"])

    # Cookie
    parser.add_argument("--cookies-file", default="C:\\tmp\\damai-cookies.json")
    parser.add_argument("--playwright-cwd",
                        default=r"C:\Users\123\.claude\skills\playwright")

    # 其他
    parser.add_argument("--dry-run", action="store_true",
                        help="仅探测一次，打印状态后退出")
    parser.add_argument("--config", default="config.yaml", help="配置文件路径")

    args = parser.parse_args()

    # 从环境变量读取推送 key
    bark_key = args.bark_key or os.environ.get("BARK_KEY", "")
    sc_key = args.sc_key or os.environ.get("SC_KEY", "")

    # 目标票档
    sku_ids_str = args.sku_id or os.environ.get("TARGET_SKU_IDS", "")
    sku_ids = [s.strip() for s in sku_ids_str.split(",") if s.strip()]

    item_id = args.item_id or os.environ.get("ITEM_ID", "")
    perform_id = args.perform_id or os.environ.get("PERFORM_ID", "")

    # ── 参数校验 ──
    if not item_id:
        print("ERROR: --item-id is required")
        print("  Example: python main.py --item-id 1065987334662 "
              "--sku-id 6114460020975")
        return 1

    if not sku_ids:
        print("WARNING: --sku-id not set. Will monitor all skus found.")
        print("  Use --sku-id to specify target tickets.")

    # ── Dry-run: 单次探测 ──
    if args.dry_run:
        from requester import subpage_request
        from parser import parse_subpage, extract_status_summary
        from monitor import refresh_cookies
        import aiohttp

        print("\n[Dry-run] Refreshing cookies...")
        cookie_data = await refresh_cookies(
            item_id, args.cookies_file, args.playwright_cwd
        )
        if not cookie_data:
            print("[Dry-run] FAILED to get cookies")
            return 1

        async with aiohttp.ClientSession() as session:
            data = await subpage_request(
                session, item_id, cookie_data.get("header", "")
            )
        if data is None:
            print("[Dry-run] FAILED to fetch data")
            return 1

        parsed = parse_subpage(data)
        print("\n" + extract_status_summary(parsed))
        print(f"\n[Dry-run] Item: {parsed['item_name']}")
        print(f"[Dry-run] PerformID: {parsed['perform_id']}")
        print(f"[Dry-run] All performs: {len(parsed['all_performs'])}")
        for p in parsed["all_performs"]:
            print(f"  - {p['perform_id']}  {p['perform_name']}")
        print(f"[Dry-run] Saleable: {parsed['perform_salable']}")
        print(f"[Dry-run] Skus: {len(parsed['skus'])}")
        for s in parsed["skus"]:
            print(
                f"  - {s['price_name']:>10s}  "
                f"skuId={s['sku_id']}  "
                f"salable={s['sku_salable']}  "
                f"status={s['status']}/{s['frontend_status']}"
            )

        # 构造下单 URL 预览
        if sku_ids:
            from opener import build_order_url
            print(f"\n[Dry-run] Order URL preview:")
            for sid in sku_ids:
                url = build_order_url(
                    item_id, parsed["perform_id"] or perform_id, sid, args.platform
                )
                print(f"  {url}")
        return 0

    # ── 正式监控 ──
    from monitor import monitor as run_monitor

    print("\n" + "=" * 62)
    print("  COMPLIANCE NOTICE")
    print("  This tool ONLY opens a browser tab with a prepared URL.")
    print("  It does NOT: click buttons, fill forms, submit orders,")
    print("  bypass CAPTCHA, or automate payments.")
    print("  All purchasing actions are manual by the user.")
    print("=" * 62 + "\n")

    try:
        await run_monitor(
            item_id=item_id,
            sku_ids=sku_ids,
            perform_id=perform_id,
            bark_key=bark_key,
            sc_key=sc_key,
            min_interval=args.min_interval,
            max_interval=args.max_interval,
            jitter_ms=args.jitter,
            auto_open=not args.no_open,
            open_platform=args.platform,
            cookies_file=args.cookies_file,
            playwright_cwd=args.playwright_cwd,
        )
    except KeyboardInterrupt:
        from monitor import ts
        print(f"\n[{ts()}] Stopped by user.")
    except Exception as e:
        print(f"\nFATAL: {e}")
        import traceback
        traceback.print_exc()
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
