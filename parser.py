"""
parser.py — 接口数据解析层
===========================
本代码仅供个人学习交流，严禁用于商业倒卖、黄牛行为或非法牟利。

解析 subpage (itemsku) 或 mtop getdetail 返回的 JSON，
提取: 场次列表、票档列表、库存状态、可售判定。
"""

from typing import Optional


def parse_subpage(data: dict) -> dict:
    """
    解析 subpage?scenario=itemsku 返回的数据。

    Returns:
        {
            "item_name": str,        # 项目名称 (从 perform 推断)
            "perform_id": str,       # 当前场次 ID
            "perform_name": str,     # 场次名
            "perform_salable": bool,
            "presale": bool,
            "btn_status": str,       # 204=可购 202=下架 201=未开售
            "btn_text": str,
            "skus": [{
                "sku_id": str,
                "price_name": str,
                "price": str,        # "339.00"
                "status": str,       # "1"=在售
                "frontend_status": str,  # "1"=前端显示
                "sku_salable": bool,
                "clickable": Optional[bool],
                "salable_quantity": Optional[int],
            }],
            "all_performs": [{
                "perform_id": str,
                "perform_name": str,
                "checked": bool,
            }],
        }
    """
    perf = data.get("perform", {})
    calendar = data.get("performCalendar", {})
    views = calendar.get("performViews", [])
    btn = data.get("itemBuyBtn", {})
    basic = data.get("itemBasicInfo", {})

    return {
        "item_name": basic.get("itemName", perf.get("performName", "")),
        "price_range": basic.get("priceRange", ""),
        "project_status": basic.get("projectStatus", ""),
        "perform_id": perf.get("performId", ""),
        "perform_name": perf.get("performName", ""),
        "perform_salable": perf.get("performSalable", False),
        "presale": perf.get("presale", False),
        "sale_form": perf.get("saleForm", ""),
        "btn_status": btn.get("btnStatus", ""),
        "btn_text": btn.get("btnText", ""),
        "skus": [
            {
                "sku_id": s.get("skuId", ""),
                "price_name": s.get("priceName", ""),
                "price": s.get("price", ""),
                "ori_price": s.get("oriPrice", 0),
                "status": s.get("status", ""),
                "frontend_status": s.get("frontEndStatus", ""),
                "sku_salable": s.get("skuSalable", False),
                "clickable": s.get("clickable"),
                "salable_quantity": s.get("salableQuantity"),
                "has_promotion": s.get("hasPromotion", False),
                "tags": s.get("tags"),
            }
            for s in perf.get("skuList", [])
        ],
        "all_performs": [
            {
                "perform_id": v.get("performId", ""),
                "perform_name": v.get("performName", ""),
                "checked": v.get("checked", False),
                "perform_type": v.get("performType", ""),
                "begin_time": v.get("performBeginDTStr", ""),
            }
            for v in views
        ],
    }


def is_sku_salable(sku: dict, parsed: dict) -> bool:
    """
    综合判定某个票档是否可售。

    判定条件:
        1. project_status == 1  (项目正常)
        2. perform_salable == True  (场次可售)
        3. sku.sku_salable == True  (票档可售)
        4. btn_status == "204"  (购买按钮可点击)

    注意: 每个层级都可能独立变为不可售，且后端可能在
    performSalable 仍为 true 时已将 skuSalable 置为 false。
    """
    if parsed["project_status"] != "1":
        return False
    if not parsed["perform_salable"]:
        return False
    if parsed["btn_status"] != "204":
        return False
    if not sku.get("sku_salable", False):
        return False
    if sku.get("status") != "1":
        return False
    return True


def find_sku_by_price(parsed: dict, min_price: float = 0,
                      max_price: float = float("inf")) -> list:
    """按价格区间筛选可售票档"""
    results = []
    for s in parsed["skus"]:
        try:
            p = float(s.get("price", 0))
        except (ValueError, TypeError):
            continue
        if min_price <= p <= max_price and is_sku_salable(s, parsed):
            results.append(s)
    return results


def find_sku_by_id(parsed: dict, sku_id: str) -> Optional[dict]:
    """按 skuId 查找票档"""
    for s in parsed["skus"]:
        if s["sku_id"] == sku_id:
            return s
    return None


def extract_status_summary(parsed: dict) -> str:
    """生成可读的状态摘要字符串"""
    lines = [
        f"项目: {parsed['item_name'][:40]}",
        f"场次: {parsed['perform_id']} {'[可售]' if parsed['perform_salable'] else '[不可售]'}",
        f"按钮: {parsed['btn_status']}/{parsed['btn_text']}",
    ]
    for s in parsed["skus"]:
        salable = "O" if s["sku_salable"] else "X"
        lines.append(
            f"  票档: {s['price_name']:>10s} "
            f"({s['sku_id'][-8:]}) "
            f"[{salable}] "
            f"st={s['status']}/{s['frontend_status']} "
            f"qty={s.get('salable_quantity', '?')}"
        )
    return "\n".join(lines)
