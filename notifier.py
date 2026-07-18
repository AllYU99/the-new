"""
notifier.py — 推送通知模块
============================
本代码仅供个人学习交流，严禁用于商业倒卖、黄牛行为或非法牟利。

支持渠道:
  - Bark:  iOS 推送  https://api.day.app/{key}/{title}/{body}
  - Server酱: 微信推送 https://sctapi.ftqq.com/{key}.send
  - Console: 终端彩色输出 (默认)
"""

import asyncio
import sys
from datetime import datetime

import aiohttp


async def notify_bark(key: str, title: str, body: str) -> bool:
    """
    Bark iOS 推送。

    支持多设备: key1,key2,key3 → 逐一发送。
    单个失败不影响其他设备。
    """
    ok_count = 0
    keys = [k.strip() for k in key.split(",") if k.strip()]
    for k in keys:
        url = f"https://api.day.app/{k}/{title}/{body}"
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(url, timeout=aiohttp.ClientTimeout(total=5)) as r:
                    if r.status == 200:
                        print(f"  [Bark] -> {k[:8]}... OK")
                        ok_count += 1
                    else:
                        print(f"  [Bark] -> {k[:8]}... FAIL (HTTP {r.status})")
        except Exception as e:
            print(f"  [Bark] -> {k[:8]}... FAIL: {e}")
    return ok_count > 0


async def notify_serverchan(key: str, title: str, desp: str) -> bool:
    """
    Server酱 微信推送。

    支持多 key: key1,key2 → 逐一发送。
    """
    ok_count = 0
    keys = [k.strip() for k in key.split(",") if k.strip()]
    for k in keys:
        url = f"https://sctapi.ftqq.com/{k}.send"
        data = {"title": title, "desp": desp}
        try:
            async with aiohttp.ClientSession() as s:
                async with s.post(url, data=data,
                                  timeout=aiohttp.ClientTimeout(total=5)) as r:
                    if r.status == 200:
                        print(f"  [ServerChan] -> {k[:8]}... OK")
                        ok_count += 1
                    else:
                        print(f"  [ServerChan] -> {k[:8]}... FAIL (HTTP {r.status})")
        except Exception as e:
            print(f"  [ServerChan] -> {k[:8]}... FAIL: {e}")
    return ok_count > 0


async def send_alert(bark_key: str,
                     sc_key: str,
                     item_name: str,
                     perform_name: str,
                     sku_price: str,
                     sku_id: str,
                     sku_qty,
                     btn_status: str,
                     page_opened: bool = False) -> list[str]:
    """
    向所有已配置渠道发送抢票预警。

    Returns: 成功发送的渠道名列表
    """
    title = f"[有票] {sku_price} - {item_name[:20]}"

    lines = [
        f"演出: {item_name}",
        f"场次: {perform_name}",
        f"票档: {sku_price}",
        f"skuId: {sku_id}",
        f"状态码: {btn_status}",
    ]
    if sku_qty is not None:
        lines.append(f"余量: {sku_qty}")
    if page_opened:
        lines.append("\n>>> 下单页已自动打开，请手动完成支付 <<<")

    body = "\n".join(lines)

    # Server酱 Markdown 格式
    sc_desp = "# [有票] 大麦网监控告警\n\n"
    sc_desp += f"**时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
    for line in lines:
        if ":" in line:
            k, v = line.split(":", 1)
            sc_desp += f"- **{k.strip()}**: `{v.strip()}`\n"
        else:
            sc_desp += f"- {line}\n"

    results = []

    if bark_key:
        if await notify_bark(bark_key, title, body):
            results.append("Bark")

    if sc_key:
        if await notify_serverchan(sc_key, title, sc_desp):
            results.append("ServerChan")

    if not results:
        print("  [Notify] 未配置推送渠道，仅终端告警")
        print(f"  [Notify] 提示: 设置环境变量 BARK_KEY 或 SC_KEY")

    return results


def alert_console(message: str):
    """终端彩色告警"""
    print()
    print("!" * 62)
    for line in message.split("\n"):
        print(f"!!!  {line}")
    print("!" * 62)
    print()
