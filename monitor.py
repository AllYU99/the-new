"""
monitor.py — 异步监控循环
===========================
本代码仅供个人学习交流，严禁用于商业倒卖、黄牛行为或非法牟利。

核心逻辑:
  1. 以随机间隔轮询 subpage?scenario=itemsku 接口
  2. 解析 JSON，判定目标票档是否可售
  3. 不可售 → 可售 转换时: 告警 + 通知 + 打开下单页
  4. Cookie 失效自动刷新 (Playwright headless)

风控规避:
  - 随机间隔 (慢启动 + 抖动)，避免固定频率
  - 使用 subpage 接口而非 MTOP，减少签名计算指纹
  - webbrowser.open() 而非模拟点击
  - 不自动下单、不自动支付
"""

import asyncio
import json
import os
import random
import sys
import time
from datetime import datetime

import aiohttp

from requester import subpage_request, UA_PC
from parser import parse_subpage, find_sku_by_id, is_sku_salable
from notifier import send_alert, alert_console
from opener import open_order_page


# ── Cookie 刷新 (Playwright headless) ──

COOKIE_REFRESH_SCRIPT = r"""
const { chromium } = require('playwright');
const fs = require('fs');

(async () => {
  const browser = await chromium.launch({ headless: true });
  const ctx = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
  });
  const page = await ctx.newPage();

  await page.goto(
    'https://detail.damai.cn/item.htm?id=' + process.argv[2],
    { waitUntil: 'networkidle', timeout: 30000 }
  );
  await page.waitForTimeout(3000);

  const cookies = await ctx.cookies();
  const jar = {}; const pairs = [];
  for (const c of cookies) {
    if (c.domain.includes('damai') || c.domain.includes('taobao') ||
        c.domain.includes('tmall') || c.domain.includes('alicdn')) {
      jar[c.name] = c.value;
      pairs.push(c.name + '=' + c.value);
    }
  }

  const result = { json: jar, header: pairs.join('; '),
    _m_h5_tk: cookies.find(c => c.name === '_m_h5_tk')?.value || '',
    count: Object.keys(jar).length };
  const outFile = process.argv[3] || '/tmp/damai-cookies.json';
  fs.writeFileSync(outFile, JSON.stringify(result, null, 2));
  console.log(JSON.stringify({status: 'ok', count: result.count}));
  await browser.close();
})();
"""


async def refresh_cookies(item_id: str,
                          cookies_file: str,
                          playwright_cwd: str) -> dict | None:
    """调用 Playwright headless 获取大麦网 cookies"""
    print(f"[{ts()}] [cookie] Refreshing via Playwright...")

    script_path = os.path.join(playwright_cwd, ".damai-refresh-cookies.js")
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(COOKIE_REFRESH_SCRIPT)

    t0 = time.time()
    proc = await asyncio.create_subprocess_exec(
        "node", script_path, item_id, cookies_file,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=playwright_cwd,
    )

    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=45)
    except asyncio.TimeoutError:
        proc.kill()
        print(f"[{ts()}] [cookie] TIMEOUT after 45s!")
        return None

    elapsed = int(time.time() - t0)
    print(f"[{ts()}] [cookie] Done in {elapsed}s")

    if stderr:
        err = stderr.decode("utf-8", errors="replace").strip()
        if err and any(kw in err.upper() for kw in ["ERROR", "FAIL"]):
            print(f"[{ts()}] [cookie] Playwright error: {err[:200]}")

    if not os.path.exists(cookies_file):
        print(f"[{ts()}] [cookie] FAILED (no output file)")
        return None

    with open(cookies_file, "r", encoding="utf-8") as f:
        data = json.load(f)
        print(f"[{ts()}] [cookie] OK ({data.get('count', 0)} cookies)")
        return data


# ── 监控核心 ──

async def monitor(item_id: str,
                  sku_ids: list[str],
                  perform_id: str = "",
                  bark_key: str = "",
                  sc_key: str = "",
                  min_interval: float = 0.5,
                  max_interval: float = 1.0,
                  jitter_ms: int = 100,
                  auto_open: bool = True,
                  open_platform: str = "h5",
                  cookies_file: str = "/tmp/damai-cookies.json",
                  playwright_cwd: str = "",
                  min_price: float = 0,
                  max_price: float = 99999,
                  ) -> None:
    """
    主监控循环。

    Args:
        item_id:        大麦商品 ID
        sku_ids:        目标票档 ID 列表
        perform_id:     场次 ID (空则自动取第一个)
        bark_key:       Bark 推送 key
        sc_key:         Server酱 key
        min_interval:   最小轮询间隔 (秒)
        max_interval:   最大轮询间隔 (秒)
        jitter_ms:      ±随机抖动 (毫秒)
        auto_open:      是否自动打开下单页
        open_platform:  下单页平台 (h5/alipay/pc)
        cookies_file:   Cookie 文件路径
        playwright_cwd: Playwright 安装目录
        min_price:      最低票价过滤
        max_price:      最高票价过滤
    """
    print("=" * 62)
    print("  Damai Ticket Monitor")
    print("  Item:      ", item_id)
    print("  Perform:   ", perform_id or "(auto-detect)")
    print("  SKU(s):    ", ", ".join(sku_ids))
    print("  Interval:  ", f"{min_interval}s ~ {max_interval}s "
                             f"(+-{jitter_ms}ms)")
    print("  Auto-open: ", f"{open_platform}" if auto_open else "disabled")
    channels = []
    if bark_key:
        channels.append("Bark")
    if sc_key:
        channels.append("ServerChan")
    print("  Notify:    ", ", ".join(channels) if channels else "(console only)")
    print("=" * 62 + "\n")

    # ── 第一阶段: 获取 cookie ──
    cookie_data = await refresh_cookies(item_id, cookies_file, playwright_cwd)
    if not cookie_data:
        print("FATAL: Cannot obtain initial cookies. Aborting.")
        return
    cookie_header = cookie_data.get("header", "")

    # ── 第二阶段: 进入监控循环 ──
    poll_count = 0
    consecutive_errors = 0
    was_salable: dict[str, bool] = {sid: False for sid in sku_ids}

    async with aiohttp.ClientSession() as session:
        while True:
            poll_count += 1

            # 发起请求
            data = await subpage_request(session, item_id, cookie_header)

            # 请求失败处理
            if data is None:
                consecutive_errors += 1
                if consecutive_errors >= 3:
                    cookie_data = await refresh_cookies(
                        item_id, cookies_file, playwright_cwd
                    )
                    if cookie_data:
                        cookie_header = cookie_data.get("header", "")
                        consecutive_errors = 0
                await jittered_sleep(min_interval, max_interval, jitter_ms)
                continue

            consecutive_errors = 0

            # 检查 API 返回码
            resp_info = data.get("responseInfo", {})
            ret_code = resp_info.get("code", "0")
            if ret_code != "0":
                print(f"[{ts()}] [ERR] API ret_code={ret_code} "
                      f"msg={resp_info.get('msg', '?')}")
                await jittered_sleep(min_interval, max_interval, jitter_ms)
                continue

            # 解析数据
            parsed = parse_subpage(data)

            # ── 遍历目标票档 ──
            line_parts = [f"[{ts()}] #{poll_count:>6}"]

            for sku_id in sku_ids:
                sku = find_sku_by_id(parsed, sku_id)
                if sku is None:
                    line_parts.append(f"sku={sku_id[-6:]} NOT_FOUND")
                    continue

                salable = is_sku_salable(sku, parsed)

                # ── 告警: 不可售→可售 转换 ──
                if salable and not was_salable.get(sku_id, False):
                    was_salable[sku_id] = True

                    alert_console(
                        f"TICKET AVAILABLE!\n"
                        f"  Item:    {parsed['item_name']}\n"
                        f"  Perform: {parsed['perform_name']}\n"
                        f"  Price:   {sku['price_name']}\n"
                        f"  SKU ID:  {sku_id}\n"
                        f"  Qty:     {sku.get('salable_quantity', '?')}"
                    )

                    # Push 通知
                    await send_alert(
                        bark_key=bark_key,
                        sc_key=sc_key,
                        item_name=parsed["item_name"],
                        perform_name=parsed["perform_name"],
                        sku_price=sku["price_name"],
                        sku_id=sku_id,
                        sku_qty=sku.get("salable_quantity"),
                        btn_status=parsed["btn_status"],
                        page_opened=auto_open,
                    )

                    # 打开下单页
                    if auto_open:
                        url = open_order_page(
                            item_id=item_id,
                            perform_id=parsed["perform_id"] or perform_id,
                            sku_id=sku_id,
                            platform=open_platform,
                            delay_before_open=1.5,  # 给通知推送留时间
                        )
                        print(f"  [Open] {url}")

                elif not salable:
                    was_salable[sku_id] = False

                # 单行状态
                line_parts.append(
                    f"sku={sku_id[-6:]} "
                    f"P={parsed['perform_salable']} "
                    f"S={sku['sku_salable']} "
                    f"st={sku['status']}/{sku['frontend_status']} "
                    f"qty={sku.get('salable_quantity', '?')}"
                )

            line_parts.append(
                f"btn={parsed['btn_status']}/{parsed['btn_text']}"
            )
            print(" | ".join(line_parts))

            await jittered_sleep(min_interval, max_interval, jitter_ms)


# ── 工具 ──

async def jittered_sleep(min_s: float, max_s: float, jitter_ms: int):
    """随机间隔 + 抖动"""
    base = random.uniform(min_s, max_s)
    jitter = random.uniform(-jitter_ms / 1000, jitter_ms / 1000)
    await asyncio.sleep(max(0.1, base + jitter))


def ts() -> str:
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]
