"""
opener.py — 浏览器下单页打开模块
==================================
本代码仅供个人学习交流，严禁用于商业倒卖、黄牛行为或非法牟利。

核心设计原则:
  - 绝不模拟点击、填写、提交
  - 仅通过 webbrowser.open() 打开预构造好的下单 URL
  - 用户手动完成: 勾选观演人 → 点击提交 → 支付

风控说明:
  webbrowser 调用系统默认浏览器，使用用户的真实浏览器环境和已登录的
  Cookie/Session，避免了 Playwright/Selenium 的行为指纹检测风险。
"""

import webbrowser
import time

# ── 下单页 URL 模板 ──

# 大麦网 H5 确认页 (推荐，直达场次+票档)
URL_H5_CONFIRM = (
    "https://m.damai.cn/damai/confirm/item.html"
    "?itemId={item_id}"
    "&performId={perform_id}"
    "&skuId={sku_id}"
    "&from=app"
)

# 支付宝小程序下单页 (风控更弱，推荐手机端)
URL_ALIPAY = (
    "https://render.alipay.com/p/s/s"
    "?itemId={item_id}"
    "&performId={perform_id}"
    "&skuId={sku_id}"
)

# PC 端确认页
URL_PC_CONFIRM = (
    "https://buy.damai.cn/confirm"
    "?itemId={item_id}"
    "&performId={perform_id}"
    "&skuId={sku_id}"
)


def build_order_url(item_id: str, perform_id: str, sku_id: str,
                    platform: str = "h5") -> str:
    """
    构造直达下单页的 URL。

    此 URL 打开后直接定位到确认订单页，跳过场次选择、票档选择步骤。
    用户仅需: 勾选观演人 → 提交订单 → 支付。

    Args:
        item_id:    演出项目 ID
        perform_id: 场次 ID
        sku_id:     票档 ID
        platform:   "h5" (默认) / "alipay" / "pc"

    Returns:
        构造好的下单页 URL
    """
    templates = {
        "h5": URL_H5_CONFIRM,
        "alipay": URL_ALIPAY,
        "pc": URL_PC_CONFIRM,
    }
    template = templates.get(platform, URL_H5_CONFIRM)
    return template.format(
        item_id=item_id,
        perform_id=perform_id,
        sku_id=sku_id,
    )


def open_order_page(item_id: str, perform_id: str, sku_id: str,
                    platform: str = "h5",
                    delay_before_open: float = 0.0) -> str:
    """
    使用系统默认浏览器打开下单页。

    Args:
        item_id:    演出项目 ID
        perform_id: 场次 ID
        sku_id:     票档 ID
        platform:   "h5" / "alipay" / "pc"
        delay_before_open: 打开前等待秒数 (给通知推送留时间)

    Returns:
        打开的 URL 字符串 (供日志记录)
    """
    url = build_order_url(item_id, perform_id, sku_id, platform)

    if delay_before_open > 0:
        time.sleep(delay_before_open)

    webbrowser.open(url)

    return url


def quick_open_all(item_id: str, perform_id: str,
                   sku_ids: list[str]) -> list[str]:
    """
    批量打开多个票档的下单页 (用于同时抢多票档时逐个打开)。

    注意: 会打开多个标签页，用户需要逐个完成下单。
    建议只监控 1-2 个目标票档，避免手忙脚乱。
    """
    urls = []
    for sku_id in sku_ids:
        url = open_order_page(item_id, perform_id, sku_id, delay_before_open=0.5)
        urls.append(url)
    return urls
