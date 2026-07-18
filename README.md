# Damai Ticket Monitor 大麦网门票监控

> **本代码仅供个人学习交流，严禁用于商业倒卖、黄牛行为或非法牟利。 ps:这是我自己用AI写的一个小小的监控，希望各位大佬批评指正**

## 原理

```
┌─────────────────────────────────────────────────────────────┐
│  1. asyncio 轮询 subpage?scenario=itemsku                   │
│      ↓                                                      │
│  2. 解析 skuSalable / performSalable / btnStatus            │
│      ↓                                                      │
│  3. 不可售 → 可售 转换时:                                   │
│     ├─ Bark / Server酱 推送通知                              │
│     └─ webbrowser.open() → 下单页 → 人工支付                │
└─────────────────────────────────────────────────────────────┘
```

**不做什么**: 自动点击、自动填表、自动提交订单、破解验证码、自动支付。

**做什么**: 毫秒级检测 → 自动打开页面 → 通知你 → 你手动支付。

---

## 快速开始

### 1. 安装依赖

```bash
pip install aiohttp
```

Playwright 用于首次获取/刷新 cookie（需提前安装）：

```bash
cd /path/to/playwright/skill
npm install
npx playwright install chromium
```

### 2. Dry-run 探测

先跑一次 dry-run，确认场次/票档数据正确，并复制 `performId`、`skuId`：

```bash
python main.py --item-id 1065987334662 --dry-run
```

输出示例：

```
[Dry-run] All performs: 1
  - 277849146  2026-08-22 周六 【沙一汀】
[Dry-run] Skus: 1
  -      339元  skuId=6114460020975  salable=true  status=1/1
```

### 3. 启动监控

```bash
# 基础监控
python -u main.py \
  --item-id 1065987334662 \
  --perform-id 277849146 \
  --sku-id 6114460020975

# 开启推送 + 高频轮询
python -u main.py \
  --item-id 1065987334662 \
  --perform-id 277849146 \
  --sku-id 6114460020975 \
  --bark-key "your_bark_key" \
  --sc-key "your_serverchan_key" \
  --min-interval 0.3 --max-interval 0.6

# 支付宝下单页 + 不自动打开
python -u main.py \
  --item-id 1065987334662 \
  --sku-id 6114460020975 \
  --platform alipay --no-open
```

**注意**: `-u` 参数禁用 Python 输出缓冲，确保终端实时显示。

---

## 人工预热 Checklist

> **开票前必做，缺一不可！**

### 环境
- [ ] 使用**常用主力账号**（新号/IP 易触发风控）
- [ ] 连接**稳定家庭 WiFi 或 5G**，关闭 VPN/代理
- [ ] 关闭浏览器多余插件（特别是广告拦截、Tampermonkey）
- [ ] 关闭其他占用带宽的软件（下载、视频、云同步）

### 账号
- [ ] **提前绑定实名观演人**（大麦 → 我的 → 观演人）
- [ ] 开启**小额免密支付**或指纹/面容支付
- [ ] 支付宝/微信**保持登录**，余额充足
- [ ] 提前设置**默认收货地址**

### 链接校验
- [ ] 开票前用 `--dry-run` 跑一次确认 `performId` / `skuId`
- [ ] 手动访问构造好的下单 URL，确认直达确认订单页：
  ```
  https://m.damai.cn/damai/confirm/item.html?itemId=XXX&performId=YYY&skuId=ZZZ
  ```
  **预期**: 页面直接显示场次、票档已选中，只需勾选观演人 → 提交。

### 时机
- [ ] **开票前 5 分钟**: 切换到高频轮询模式
  ```bash
  python -u main.py --min-interval 0.2 --max-interval 0.5
  ```
- [ ] **开票后持续监控 20-30 分钟**: 回流票窗口期
- [ ] **15 分钟未付款订单自动取消**: 这是最佳回流时机

### 策略
- [ ] 优先抢**高价票档**（竞争小，虽然贵但成功率翻倍）
- [ ] 如果目标票档秒空，盯住 **15 分钟回流窗口**
- [ ] 多设备协作：一台手机守回流，一台电脑监控

---

## 风控信号与排查

| 返回信息 | 含义 | 处理 |
|---------|------|------|
| `FAIL_SYS_TOKEN_EMPTY` | Cookie 中缺少 `_m_h5_tk` 或已过期 | 脚本自动刷新 cookie |
| `FAIL_SYS_SESSION_EXPIRED` | 登录态过期 | 手动刷新 cookie, 重新登录大麦 |
| `FAIL_SYS_ILLEGAL_ACCESS` | 请求被风控拦截 | 降低轮询频率，检查 UA |
| 弹出滑块验证码 | 请求频率过高/IP 异常 | 切换网络, 加大间隔, 勿手动过验证 |
| `ret: []` (空数组) | 接口限流 | 冷却 30 秒后自动恢复 |
| 下单页显示"已售罄" | 真实无票 (非风控) | 监控回流票 |
| `forceAntiCreep=true` 参数 | MTOP 反爬标记 | 已自动携带，无需手动处理 |

### 签名验证

MTOP 签名公式:

```
sign = md5(token + "&" + t + "&" + appKey + "&" + data_raw_json)
```

- `token` = `_m_h5_tk` cookie 中 `_` 前面的部分
- `data` = 原始 JSON 字符串，**不编码**
- `appKey` = `12574478` (大麦 H5 固定值)
- `t` = 毫秒级 UNIX 时间戳

---

## 工程结构

```
damai/
├── config.yaml       # 配置文件
├── main.py           # 入口
├── requester.py      # MTOP 签名 + HTTP 请求
├── parser.py         # JSON 解析 + 可售判定
├── monitor.py        # 异步监控循环
├── opener.py         # webbrowser 打开下单页
├── notifier.py       # Bark / Server酱 推送
└── README.md         # 本文件
```

---

## 常见问题

**Q: 为什么不用 Selenium/Playwright 自动点击？**
A: 自动化点击会被大麦网风控系统检测到行为指纹（鼠标轨迹、点击速度、浏览器特征），轻则滑块验证，重则封 IP/封号。`webbrowser.open()` 打开的是你的真实浏览器，使用的是你的真实 Cookie 和 Session。

**Q: 为什么只监控 subpage 接口而不直接监控 MTOP getdetail？**
A: subpage 不需要 MTOP 签名，请求体积小、风控检测弱，且直接返回 `skuSalable` 字段。getdetail 接口返回的数据反而没有 sku 层级的详细库存状态。

**Q: 能同时监控多个票档吗？**
A: 可以。`--sku-id "id1,id2,id3"` 逗号分隔，每个票档独立追踪可售状态变化。

**Q: Cookie 多久过期？**
A: 通常 30-60 分钟。脚本检测到连续 3 次请求失败会自动调用 Playwright headless 刷新。

---

> **最后提醒**: 抢票靠的是耐心 + 时机 + 一点点运气。工具只是消除信息不对称和人类反应延迟，祝你抢到心仪的票！
