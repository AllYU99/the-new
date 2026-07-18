"""
requester.py — MTOP 签名 + HTTP 请求层
========================================
本代码仅供个人学习交流，严禁用于商业倒卖、黄牛行为或非法牟利。

MTOP 签名公式 (经验证):
    sign = md5(token + "&" + t + "&" + appKey + "&" + data_json)
    其中 data_json 是原始 JSON 字符串，不 URL-encode
    token 取自 cookie _m_h5_tk 中下划线前面的部分
"""

import hashlib
import json
import time
import urllib.parse
from typing import Optional

import aiohttp


# ── 常量 ──

APP_KEY = "12574478"
API_BASE = "https://mtop.damai.cn/h5"
SUBPAGE_BASE = "https://detail.damai.cn/subpage"

# 移动端 H5 UA
UA_H5 = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/17.0 Mobile/15E148 Safari/604.1"
)

# PC 端 UA (subpage 接口用)
UA_PC = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0.0.0 Safari/537.36"
)


# ── MTOP 签名 ──

def mtop_sign(m_h5_tk: str, t: int, app_key: str, data: dict) -> str:
    """
    计算 MTOP 接口 sign 参数。

    Args:
        m_h5_tk: Cookie _m_h5_tk 的完整值，形如 "token_timestamp"
        t:       毫秒级 UNIX 时间戳 (int)
        app_key: MTOP appKey，大麦网 H5 固定 "12574478"
        data:    业务参数字典

    Returns:
        32 位小写 MD5 hex 字符串

    算法: md5(token + "&" + t + "&" + appKey + "&" + data_json)
          其中 data_json 是紧凑 JSON（不编码！）
    """
    token = m_h5_tk.split("_")[0]
    data_str = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    sign_src = f"{token}&{t}&{app_key}&{data_str}"
    return hashlib.md5(sign_src.encode("utf-8")).hexdigest()


def mtop_sign_from_cookie(cookie_jar: dict, t: int, data: dict) -> str:
    """从 cookie dict 中提取 token 并计算签名"""
    m_h5_tk = cookie_jar.get("_m_h5_tk", "")
    if not m_h5_tk:
        raise ValueError("_m_h5_tk not found in cookies")
    return mtop_sign(m_h5_tk, t, APP_KEY, data)


# ── MTOP 接口请求 (需要签名) ──

def build_mtop_url(api: str, v: str, data: dict, sign: str, t: int) -> str:
    """构造完整的 MTOP 请求 URL"""
    data_raw = json.dumps(data, separators=(",", ":"))
    params = {
        "jsv": "2.7.5",
        "appKey": APP_KEY,
        "t": str(t),
        "sign": sign,
        "api": api,
        "v": v,
        "H5Request": "true",
        "type": "json",
        "timeout": "10000",
        "dataType": "json",
        "valueType": "string",
        "forceAntiCreep": "true",
        "AntiCreep": "true",
        "data": urllib.parse.quote(data_raw, safe=""),
    }
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return f"{API_BASE}/{api}/{v}/?{query}"


async def mtop_request(session: aiohttp.ClientSession,
                       api: str,
                       v: str,
                       data: dict,
                       cookies: dict,
                       t: int = None,
                       referer: str = "",
                       timeout: int = 8) -> Optional[dict]:
    """
    发起带 sign 的 MTOP 请求。

    Args:
        session:  aiohttp session
        api:      API 路径, 如 "mtop.damai.item.detail.getdetail"
        v:        版本, 如 "1.0"
        data:     业务参数
        cookies:  cookie 字典 (必须包含 _m_h5_tk)
        t:        毫秒时间戳, 不传则自动生成
        referer:  Referer 头
        timeout:  超时秒数

    Returns:
        API 返回的 JSON dict, 或 None
    """
    if t is None:
        t = int(time.time() * 1000)

    sign = mtop_sign_from_cookie(cookies, t, data)
    url = build_mtop_url(api, v, data, sign, t)

    headers = {
        "User-Agent": UA_H5,
        "Accept": "application/json",
    }
    if referer:
        headers["Referer"] = referer

    cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())

    try:
        async with session.get(url, headers=headers,
                               cookies=cookies,
                               timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status == 302:
                return None
            text = await resp.text()
            if not text or len(text) < 20:
                return None
            return json.loads(text)
    except (aiohttp.ClientError, asyncio.TimeoutError,
            json.JSONDecodeError, ValueError):
        return None

import asyncio  # noqa: E402  (import for the except above)


# ── Subpage 接口 (无需签名，仅需 cookie) ──

def build_subpage_url(item_id: str) -> str:
    """构造 itemsku 数据接口 URL"""
    return (
        f"{SUBPAGE_BASE}"
        f"?itemId={item_id}"
        "&apiVersion=2.0"
        "&dmChannel=pc@damai_pc"
        "&bizCode=ali.china.damai"
        "&scenario=itemsku"
        "&dataType=&dataId=&privilegeActId="
    )


async def subpage_request(session: aiohttp.ClientSession,
                          item_id: str,
                          cookie_header: str,
                          timeout: int = 8) -> Optional[dict]:
    """
    请求 PC 端 subpage 接口获取场次/票档/库存数据。

    此接口不需要 MTOP 签名，仅需标准 HTTP Cookie。

    Returns:
        解析后的 JSON dict, 或 None (cookie 失效/网络错误等)
    """
    url = build_subpage_url(item_id)
    headers = {
        "User-Agent": UA_PC,
        "Referer": f"https://detail.damai.cn/item.htm?id={item_id}",
        "Cookie": cookie_header,
    }

    try:
        async with session.get(url, headers=headers,
                               timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status == 302:
                return None
            text = await resp.text()
            if not text or len(text) < 50:
                return None

            # 剥离 JSONP 包装:  null({...}); 或  __jp0({...});
            json_str = text.strip()
            if json_str.startswith("/**/"):
                json_str = json_str[4:]
            lp = json_str.find("(")
            rp = json_str.rfind(")")
            if lp >= 0 and rp > lp:
                json_str = json_str[lp + 1:rp]
            json_str = json_str.rstrip(";").strip()

            if not json_str.startswith("{"):
                return None

            return json.loads(json_str)

    except (aiohttp.ClientError, asyncio.TimeoutError,
            json.JSONDecodeError, ValueError):
        return None
