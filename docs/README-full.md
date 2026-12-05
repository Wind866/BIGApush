# A股自动化 · 选股 / 资讯 / 个股查询

A股量化选股 + 每日自动推送系统，通过 GitHub Actions 全自动运行，结果推送到飞书群。

> ## ⚠️ 安全提醒（请务必先看）
>
> 本仓库**曾经把真实飞书机器人 Webhook 明文提交进 `config/config.yaml`**。公开仓库会被爬虫抓取，
> 任何拿到该 Webhook 的人都能向你的群发消息。当前文件已清空，但 **Git 历史里仍然存在**。
>
> **必须做一次**：飞书群 → 设置 → 群机器人 → 删除并重建该自定义机器人 → 把新 Webhook 填进
> GitHub 仓库 `Settings → Secrets and variables → Actions → FEISHU_WEBHOOK`。
> 不要把 Webhook 写进任何会被提交的文件（包括 `config/config.yaml`）。

## 功能特性

- **收盘选股**：15 种量化选股策略，覆盖底部反转、趋势加速、形态突破
- **盘中选股**：12:53 基于实时量价与主力资金的强势股观察池（与收盘选股口径不同，见下）
- **大盘复盘 / 板块分析 / 资金流向 / 财经要闻**
- **新增去除对比**、**买入建议评分**（均线 / RSI / MACD / 量能）
- **精确交易日判断**：用行情时间戳比对北京日期，可识别法定节假日，非交易日自动跳过
- **飞书推送**：盘中为交互卡片（失败自动降级文本），收盘与新闻为文本消息
- **失败可见**：推送失败或任务异常会让 Actions 变红并推送告警，不再「假绿」

## 自动运行时间（北京时间）

| 时间 | 任务 | Workflow | 内容 |
|------|------|----------|------|
| **08:13**（每天） | 早间新闻 | `morning-news.yml` | 上个交易日大盘回顾 + 板块 + 财经要闻 |
| **12:53**（交易日） | **盘中选股** | `intraday-selection.yml` | 实时强势观察池 + 主力资金 + 板块共振 |
| **19:33**（交易日） | 收盘选股 | `selection.yml` | 15 种策略选股 + 复盘 + 板块 + 新闻 + 买入建议 |
| **21:53**（每天） | 晚间新闻 | `evening-news.yml` | 收盘行情 + 板块 + 晚间要闻 |
| 周二 01:03（每周） | 保持仓库活跃 | `keep-alive.yml` | 心跳提交，防止 GitHub 60 天后禁用定时任务 |

> GitHub Actions 的 cron 使用 **UTC**，换算规则：`UTC = 北京时间 − 8 小时`。
> 例如 12:53 → `53 4 * * 1-5`，19:33 → `33 11 * * 1-5`，08:13 → `13 0 * * *`，21:53 → `53 13 * * *`。
>
> **实测延迟远不止几分钟**：本账号 9 次 `schedule` 自动触发全部迟到，偏差
> 4h45m ~ 8h13m，还出现过整档丢弃（11-15 早间档完全没有 schedule 记录）。
> 因此准点推送由 `cloudflare/worker.js` 的 `PLAN` 通过 `workflow_dispatch` 负责，
> 每个业务 workflow 另外铺了 **2~3 档错开的 cron 兜底**（早间 08:13/09:13/10:13，
> 晚间 21:53/22:53/23:53，盘中 12:53/13:53/14:53，收盘 19:33/20:33/22:33）。
> 多档触发不会重复刷屏：脚本按「档期日期 + 台账」判重，只有先到的那次真的推。
> 改主档时间需同步修改 workflow 的 `schedule`、`EXPECT_HHMM` 与 Worker 的 `PLAN`。

所有 workflow 都设置了 `TZ: Asia/Shanghai`。这一点很关键：runner 默认 UTC，
早期版本用 `datetime.now()` 判断「是否收盘」，导致北京时间 15:10 被认为是 07:10
而**每天都跳过数据更新**，选股一直基于首次初始化的旧数据。现已修复。

## 盘中选股（12:53）说明

`intraday_selection.py` 是**独立的轻量脚本**，与主程序完全解耦：

- 只用 Python 标准库，不装 akshare、不读数据库、不做首次全量初始化，Actions 上约 10 秒跑完；
- 从东方财富拉当日实时全市场快照，按涨幅降序分页扫描强势股（通常 3~8 页即可覆盖全部涨幅 ≥3% 的标的）；
- 筛选条件：排除 ST / 退市 / 北交所，涨幅 ≥3%、主力资金净流入、成交额 ≥5000 万、
  流通市值 15~1500 亿、换手 ≥1%；
- 七因子加权评分：**涨幅动量 20% / 主力净流入 28% / 超大单 14% / 量比 12% /
  换手 8% / 板块共振 10% / 流通市值 8%**，再对已封板、高换手、异常放量扣分；
- 推送 Top10 + 板块共振，飞书卡片明确标注「盘中快照」，并附「查看本次运行日志」按钮。

**数据源容灾**：主源为东方财富实时行情（含量价、主力资金、超大单、行业）。
该接口偶发限流时，脚本会自动切换到新浪财经全市场涨幅榜，改用「纯量价」权重
（涨幅 32% / 成交活跃度 25% / 换手 15% / 流通市值 28%，资金与板块权重归零），
并在卡片里明确标注「本期不含主力资金与板块共振」，
不会因为一个接口抖动就收不到 12:53 的卡片。
分页失败时也会用已获取的数据继续，只有两个数据源都不可用才让任务失败并告警。

**与收盘选股的区别**：收盘选股是「已收盘 K 线 + 15 种形态策略」的定稿信号；
盘中选股是「实时量价 + 资金流」的强势股跟踪，午后可能变盘。
盘中脚本**不写入主程序数据库**，因此不会污染收盘选股的「与上一交易日对比」和历史记录。

本地试跑：

```bash
python intraday_selection.py --dry-run            # 真实行情，只打印卡片不推送
python intraday_selection.py --check-trading-day  # 仅判断今天是否交易日
FEISHU_WEBHOOK=https://... python intraday_selection.py   # 实推一次
```

## 15 种收盘选股策略

| # | 策略名称 | 核心逻辑 | 适用场景 |
|----|---------|--------|--------|
| 1 | **底部趋势拐点** | 深度下跌后的反转拐点 | 极端底部 |
| 2 | **涨停回马枪策略** | 涨停后缩量回调，选股日放量再启动（涨幅 > 2%、量能放大 50%、站上 5 日线） | 短期强势 |
| 3 | **涨停横盘策略** | 涨停后横盘整理突破 | 突破选股 |
| 4 | **启明星策略** | 长阴 + 小实体 + 长阳三根K线，长阳涨幅 ≥ 5%（可配）且放量站上 5 日线 | 底部反转 |
| 5 | **多金叉共振** | 均线/KDJ/MACD金叉共振 | 多头共振 |
| 6 | **多方炮策略** | 两阳夹一阴K线组合 | 短期反弹 |
| 7 | **阻力位突破策略** | 股价突破关键阻力位 | 突破选股 |
| 8 | **强势洗盘弱转强** | 强势股洗盘后转强 | 趋势反转 |
| 9 | **趋势加速拐点** | 上升趋势中的加速拐点 | 趋势加速 |
| 10 | **仙人指路策略** | 长上影线突破形态 | 突破选股 |
| 11 | **W底策略** | W底双底反转形态 | 双底反转 |
| 12 | **趋势起点策略** | 趋势启动初期识别 | 趋势启动 |
| 13 | **2560战法** | 基于特定K线形态的选股策略 | 形态突破 |
| 14 | **金三角策略** | MA5/10/20 依次金叉成三角，且 MA60 向上 | 趋势拐点 |
| 15 | **金叉不绿策略** | 金叉形态 + 绿色K线过滤提升信号质量 | 精准金叉 |

### 策略口径变更（2026-12 对齐 KHunter）

与兄弟分支 [KHunter](https://github.com/ling-0729/KHunter) 逐行 diff 后，**只移植经确认有实质改进的部分**，未做整文件覆盖：

| 策略 | 变更 | 影响 |
| --- | --- | --- |
| 启明星 | 长阳线涨幅阈值参数化为 `third_candle_rise_pct`（默认 5%），三处硬编码同步；**修复 MA5 与量比恒为 NaN**：二者都在倒序数据上直接 `rolling`/`shift`，位置 0 前面没有数据 | **该策略此前一条信号都出不来**（`pd.isna(ma5)` 恒真，「收盘价突破 5 日线」永不成立）。修复后信号由 0 变为有值，这是从无到有的变化，出现信号属预期 |
| 金三角 | 新增 MA60 向上过滤 `ma60_rise_required`（默认开）：选股日 MA60 须高于前一交易日 | 只在 60 日均线上行时出信号，剔除下跌趋势中的金三角，信号量下降 |
| 涨停回马枪 | 新增选股日确认：当日涨幅 > 2%、量能较前一日放大 1.5 倍、收盘 > MA5（`selection_day_*` 可配） | 剔除「回调后仍在阴跌」的假启动，信号量下降 |
| 策略基类 | 停牌判定的日期比较归一化为 `YYYY-MM-DD`；入参为升序时自动归一为降序；`selection_date` 经 `inspect` 透传给声明了该参数的子类 | 修掉 `'2026-10-20' < '2026-10-20 09:35:50'` 恒真的隐患（停牌检查当前关闭，暂无实际影响）；升序归一为防御性，现有调用方均传倒序 |

> **停牌检查本身仍保持关闭**（避免非交易日选股为 0），上述日期修复是为将来重新启用时不再误杀。

**刻意未采纳**：`resistance_breakout` 在 KHunter 已整体重写为「70 日窄幅平台 + 当日放量长阳」，参数与条件全变，属另一策略而非同步；`multi_party_cannon` / `multi_golden_cross` 的市值回填（`close * 2e8` 假值）本仓库已修正为真实市值，保持现状。

## 买入建议评分标准

| 评分 | 建议 | 说明 |
|------|------|------|
| 🟢 70分以上 | 建议买入 | 技术面多项指标向好 |
| 🟡 55-69分 | 可以关注 | 部分指标良好 |
| ⚪ 40-54分 | 建议观望 | 指标中性 |
| 🔴 40分以下 | 建议回避 | 技术面走弱 |

分析维度：均线排列、RSI指标、MACD趋势、成交量变化、涨跌幅

## 快速开始

1. **Fork 仓库**（或 Push 到自己的空仓库）。若用网页拖拽上传，务必包含隐藏目录 `.github/workflows/`，漏传就没有任何定时任务。
2. **配置飞书 Webhook**：群设置 → 群机器人 → 添加自定义机器人 → 复制 Webhook →
   仓库 `Settings → Secrets and variables → Actions` 新建 Secret **`FEISHU_WEBHOOK`**。
3. **启用 Actions**：仓库 Actions 页点 "Enable workflow"。
4. **手动测试**：Actions → 「盘中选股」→ Run workflow。想快速验证推送链路，
   可跑「收盘选股」并勾选 `skip_update`（跳过耗时的全量数据更新，用缓存数据库）。
5. 手动测试通过后再等定时触发。GitHub 要求仓库 60 天内有活动，已内置每周心跳 workflow。

> **未配置 `FEISHU_WEBHOOK` 时**一律视为配置错误并让任务变红 ——
> 「运行页绿色但群里没消息」是最难排查的状态，而且旧版 `intraday_selection.py`
> 会把它当成推送成功写进台账，导致后续所有兜底档期被幂等守卫跳过（当天彻底漏推）。
>
> | 脚本 | 未配 webhook 时 | Actions 状态 |
> |------|----------------|--------------|
> | `intraday_selection.py` | 生成观察池，`::error::` 后退出 1 | 🔴 红 |
> | `main.py run`（收盘选股） | 生成结果，`::error::` 后退出 1 | 🔴 红 |
> | `daily_news.py` / `evening_news.py` | **取数前**就退出，`::error::` | 🔴 红 |
>
> 只想在本地看排版时用 `--dry-run`，不推送也不写台账。配置后推送失败同样会让任务变红。
> 所有失败告警统一走 `scripts/alert.py`（见下方 Secrets 表）。

### 飞书 Secrets

| Secret | 用途 |
|--------|------|
| `FEISHU_WEBHOOK` | 业务机器人 webhook（必配，否则不推送） |
| `FEISHU_SECRET` | 业务机器人的「加签」密钥；**机器人开启加签时必配** |
| `ALERT_WEBHOOK` | 独立告警机器人，避免业务 webhook 故障时告警一起哑掉 |
| `ALERT_SECRET` | 告警机器人的加签密钥，未配时回落 `FEISHU_SECRET` |

> **加签要么两个机器人都开，要么都不开。** 只开一半的后果不是「部分失效」而是全链路静默：
> 业务推送被拒（`19021`，HTTP 仍 200）→ 触发 `if: failure()` 告警 → 告警机器人同样要求
> 加签 → 告警也发不出去。运行页只剩一条 error，群里一条消息都没有。
>
> 改完机器人设置先自查一次（只读环境变量、不发消息、不回显密钥）：
> `python scripts/alert.py --check`

```bash
gh secret set FEISHU_SECRET --body '<业务机器人加签密钥>' --repo Wind866/BIGApush
gh secret set ALERT_SECRET  --body '<告警机器人加签密钥>' --repo Wind866/BIGApush
```

> 旧版 7 个工作流的失败告警是裸 `curl` 发文本：不带 `sign` 字段，也不解析飞书
> 响应体。机器人一旦开启加签，飞书返回 `{"code":19021}` 但 HTTP 仍是 200，
> curl 会当成发送成功 —— 告警在最需要它的时候静默哑掉。现在业务推送与告警
> 共用 `utils/feishu_webhook.py`，支持加签、网络重试、业务码校验；不配 Secret
> 时行为与旧版一致，可平滑升级。Worker 侧同样需要 `npx wrangler secret put ALERT_SECRET`。

### 内容闸门（防静默漏推）

`daily_news.py` / `evening_news.py` 要求「指数行情 / 板块数据 / 财经要闻」三块中
**至少 2 块取到真实数据**才推送。旧版三源全挂时也会发出一条 130 字的空壳消息，
随后把「本档期已推送」写进台账，后面几档 cron 补跑全被幂等守卫跳过 —— 当天
就静默漏推了。现在不合格时直接判红、不推送也**不写台账**，留档期给兜底任务重试；
应急可用 `FORCE_PUSH=1` 强制推送。

消息标题使用**档期日期**而非运行日期，并显式写出「数据时点」：GitHub cron
实测常迟到 5~8 小时甚至跨过午夜，用运行日会把前一天的档期标成新的一天。

## 配置说明

Webhook 只通过环境变量 / Secrets 提供，`config/config.yaml` 中的 `feishu.webhook_url` 保持为空：

```yaml
data_dir: data

feishu:
  webhook_url: ""        # 留空；程序优先读环境变量 FEISHU_WEBHOOK

update:
  lookback_days: 10
  skip_failed: true

filters:
  min_market_cap: 40     # 最小市值（亿）
  max_market_cap: 5000   # 最大市值（亿）
  exclude_st: true       # 排除 ST
```

`config/config.yaml` 既是入库的默认配置，也是唯一的模板来源（原先并存的
`.template` 已删除）。需要本地私有配置时，复制为 `config/config.local.yaml`
（该文件已被 `.gitignore` 忽略）。其它策略参数在 `config/strategy_*.yaml` 中调整。

**关于收盘选股的数据更新**：修复时区后，`main.py` 会在 19:33 真正执行每日增量更新
（此前因 UTC 误判一直被跳过）。首次运行需 `python main.py init` 全量初始化，约 30~45 分钟；
之后每日增量更新耗时取决于数据库规模，workflow 已放宽到 90 分钟。
若遇到超时或想快速验证推送，可在手动触发时勾选 `skip_update`（设置 `SKIP_DATA_UPDATE=1`）。
注意 GitHub 免费账号每月 Actions 额度 2000 分钟，全量更新较耗时，请按需取舍。

## 本地运行

```bash
pip install -r requirements.txt

python main.py init                      # 首次全量初始化
python main.py run                       # 收盘选股并推送
python intraday_selection.py --dry-run   # 盘中选股（不推送）
python daily_news.py --dry-run           # 早间新闻排版预览（不推送、不写台账）
python evening_news.py --dry-run         # 晚间新闻排版预览
python check_sources.py                  # 数据源健康自检（纯标准库）
python check_sources.py --markdown       # 生成可贴进 CI Summary 的体检报告
python run_scheduled.py --list           # 本地定时兜底（Actions 不可用时）
python main.py web                       # 启动 Web 界面
```

## 数据源与容灾

所有实时取数统一走 `utils/biga_sources.py` + `utils/market_sources.py`
（与 [limit-up-relay](https://github.com/Wind866/limit-up-relay) 同源，纯标准库、
零新增依赖）。单家供应商被限流、改字段或下线时自动切到下一层，不会再让整条
流水线只剩「空消息」或历史假数据。

| 链路 | 主源 | 备用源（按顺序） |
|------|------|------------------|
| 盘中强势股池 | 东财 `clist` 多域名（含主力/超大单/行业/量比）·**先过 2 秒探针** | 新浪全市场涨幅榜 → 同花顺涨停池 |
| 备用池字段补齐 | 东财 `ulist.np` 多域名（可恢复完整同口径） | 腾讯行情（量比/换手/流通市值）→ 新浪资金流（口径不同） |
| 个股资金流历史（近 20 交易日） | 新浪 `MoneyFlow.ssl_qsfx_zjlrqs` | 取不到就整块不出（不猜数、不画空框） |
| 交易日判断 | 东财指数时间戳（多域名） | 腾讯指数行情时间戳 |
| 早/晚新闻要闻 | 新浪滚动 2516 | 同花顺快讯 → 新浪 2515 → 新浪 2517 → 同花顺次页 |
| 大盘指数 | 腾讯批量行情 | 新浪指数 → 东财 `ulist.np` 多域名 |
| 行业/概念板块 | 新浪行业 / 概念 | 东财板块榜（多域名） |
| 收盘选股实时行情 | 腾讯 `qt.gtimg.cn` | `sqt.gtimg.cn` → `http://qt.gtimg.cn`（同口径三域名） |
| 历史 K 线 | AKShare / 东财 / TickFlow | 腾讯 K 线（原有链路保持不变） |

同供应商内的冗余：东财 `push2` 有 `push2 / 82.push2 / push2delay` 三个域名，
`push2ex` 另有 http 降级；实测某一域名被限流时换域名即可恢复。

**东财通道探针（`em_probe`）**：东财 `push2` 对数据中心 IP、部分宽带出口不是
「超时」而是**直接 RST**——包被服务器立刻断掉，日志里只看到 `RemoteDisconnected`。
这种情况下把 4 个域名逐个撞一遍、每个 8 秒 × 2 次重试，白等几十秒才肯换新浪，
而结论早在第一个请求就定了。所以现在每次取数前先打**一个 2 秒探针**：

- 探针判死 → 整轮跳过东财（不碰 `clist`、不碰 `ulist.np`），直接走新浪/腾讯，
  容灾轨迹里写明 `东财通道熔断（RemoteDisconnected: ...）`；
- 探针判活 → 行为与改动前完全一致，仍以东财为主源、保留全口径评分；
- 结论在进程内缓存 5 分钟，一次运行只真探一次；
- 开关：`config/multi_source.json → eastmoney_probe: false`（或环境变量
  `BIGA_SOURCE_EASTMONEY_PROBE=0`）可退回旧行为。

**降级时的涨停家数交叉校验**：涨停池走 `push2ex`，与 `push2` 行情通道不是同一组
域名，行情被拦时它常常还通。降级口径下会用东财涨停池核对「按涨幅阈值判出来的
涨停家数」，一致就写「一致」，差异超过 20% 就如实标出差异百分比——降级口径的
绝对家数不可全信，趋势可看。

**质量分级与口径红线**

| 质量 | 含义 | 评分处理 |
|------|------|----------|
| `full` | 东财完整口径，字段齐全 | 七因子含主力资金、超大单、板块共振，可与历史比较 |
| `partial` | 备用源补齐部分字段 | 量价口径；行业字段不可用时跳过板块共振 |
| `minimal` | 仅量价 | 量价口径，分数仅用于当日内部排序 |

- 任何缺失字段一律为 `None`，**绝不用 0 或猜测值冒充真实行情**；
- 只有东财口径的资金参与评分。备用源（新浪）补到的资金数据**仅作展示参考**，
  卡片会标注「口径不等价、未计入评分、不可与历史比较」；
- 主力资金是按成交单笔金额推断的统计量，不是交易所席位真实资金。

**健康自检与故障演练**

```bash
python check_sources.py                 # 逐项探测 18 个接口，按链路汇总
python check_sources.py --markdown      # Markdown 报告（CI Step Summary 用）
BIGA_SOURCE_EASTMONEY=0 python intraday_selection.py --dry-run   # 模拟东财全挂
BIGA_SOURCE_EASTMONEY=0 BIGA_SOURCE_SINA=0 python check_sources.py  # 多级演练
```

涨停池两项探针会**自动回看最近的交易日**：自检固定在周一 07:13（开盘前）跑，
那时当天的涨停池必然是空的，周末更是必然为空，按「今天」判会把每周一次的自检
变成固定假故障。现在取到的是 `37 只（回看 2026-11-13）` 这种写明日期的结果；
只有今天这个请求本身报错、或最近 8 天全空，才算真故障照常报错。

开关在 `config/multi_source.json`（注意：`config/data_sources.json` 是原仓库
`data_fetcher.py` 的供应商优先级配置，两者互不干扰）；环境变量
`BIGA_SOURCE_EASTMONEY / SINA / THS / TENCENT = 0` 可临时覆盖。
每周一 07:13 的「数据源健康自检」工作流会把报告写进 Run Summary。

## 数据可信度（三道硬约束）

这三条都是为了消灭「程序跑完了、卡片也发出去了、但结论是错的」这类静默失真。
改动都有回归测试（`tests/test_data_integrity.py`），不要再改回去。

**1. 绝不编数据**
`utils/stock_data_fetcher.py` 里两个数据源都拿不到时，早期版本会调用
`_generate_mock_data()` 用 `np.random` 造一段随机游走行情，`kline_initializer`
分辨不出真假，会把它当真实 K 线写进数据库 —— 之后 15 个策略、买入建议、筹码分析
全部在假数据上跑，而且**永远不会自愈**。现在该函数已彻底删除，取不到就是取不到：
返回 `None`，计入 `failed_stocks`。初始化时若一条都没写入，直接返回失败；
失败率超过 20% 会在日志和进度里显式告警。

**2. 退市股 / 停牌股不得参与选股**
选股热路径为了性能绕过了 `BaseStrategy._validate_data`，那里唯一的时效判断是
「最新数据距今不超过 5 年」，于是 600001（邯郸钢铁，K 线止于 2009-12-15）、
600002（齐鲁石化，2006-04-06）都会被当成今天的有效标的。现在统一由
`utils/universe_guard.py` 把关：

- 基准日 = 本批股票最新日期的**众数**（不是 max，避免个别脏数据把整池带偏）；
- 落后基准日超过 `DEFAULT_MAX_LAG_DAYS`（3 天）的剔除；
- K 线日期晚于基准日的（未来日期/时区错位的脏数据）同样剔除；
- 剔除数量、最老日期、样例代码都会打进日志，**不静默丢弃**。

**3. 推送卡片必须标明数据基准日**
卡片头现在会写「数据截至 YYYY-MM-DD」，非当日数据会额外标 ⚠️。
同时 0 只结果不再只有一句「今日无信号」：策略大面积抛异常、可用股票池为 0
这两种情况会分别给出不同的提示，避免把「代码坏了」看成「今天没机会」。

> 推送幂等按**目标档期小时**归并（`slot_hour`：早间 8 / 盘中 12 / 收盘 19 / 晚间 21），
> 而不是固定的 08:00 换日。GitHub cron 实测会延迟 7~9 小时，旧口径下
> 「昨晚的档期、今早 11:20 才跑到」会被记成今天的档期，导致当晚的档期被静默跳过。
> 台账里已经写错的旧记录也会被自动识别并忽略，不需要手工清库。

## 安全边界

这个项目没有账号体系，所以「谁能访问」就是唯一的安全边界。

**密钥不得入库（有 CI 硬门禁）**

`config/config.yaml` 是**入库文件**（全新 clone 要能直接跑），对它写 `.gitignore` 不生效。
所以真正的防线不是「记得别写」，而是 `tests/test_smoke.py::test_no_real_webhook_committed`：
它扫描仓库里所有会被提交的文本文件，发现形如真实飞书 webhook、`ghp_` / `github_pat_`
GitHub token、`AKIA…` AWS key 的串就让 CI 变红。占位符（`xxxxx`、`<你的域名>`）不算。

**Web 界面（`python main.py web`）**

- 默认只监听 `127.0.0.1:5000`，同网段的设备访问不到；
- 请求守卫会校验 `Host` 头（挡 DNS rebinding）与写操作的 `Origin` 头（挡跨站提交）；
- 确实要局域网访问时，必须**同时**两件事：`--host 0.0.0.0` +
  `WEB_ALLOWED_HOSTS="192.168.1.10:5000"`。只做前者会被全部 403。
  提醒：这等于把「改策略参数 / 启停数据任务 / 读全部选股结果」交给同网段所有人。

```bash
# 仅本机（默认，推荐）
python main.py web

# 局域网访问（显式放行）
WEB_ALLOWED_HOSTS="192.168.1.10:5000" python main.py web --host 0.0.0.0
```

**Cloudflare Worker 运维端点**

`/test`（可触发真实推送）、`/feishu/poll`（会回显群消息内容）、
`/feishu/selftest`（会往群里发消息）、`POST /feishu`（事件回调）
过去完全没有鉴权，域名一旦泄露别人就能消耗你的 Actions 额度、伪造群消息。
现在这些端点**默认关闭**：

```bash
cd cloudflare
npx wrangler secret put ADMIN_TOKEN    # 自定义一个足够长的随机串
```

不配就一律返回 503（并附上配置说明）。配好后访问时带 `?key=<ADMIN_TOKEN>`
或 `X-Admin-Token` 请求头。`/health` 是只读探活，保持开放。
定时触发与定时轮询走 `scheduled` 入口，不受影响。

> 若你启用了飞书事件回调（`POST /feishu`），需要在飞书后台把请求地址改成
> `https://<你的域名>/feishu?key=<ADMIN_TOKEN>`，否则会被 403。

## 项目结构

```
BIGApush/
├── main.py                  # 主程序入口（收盘选股）
├── intraday_selection.py    # 盘中选股（独立、纯标准库）
├── daily_news.py            # 早间新闻
├── evening_news.py          # 晚间新闻
├── check_sources.py         # 数据源健康自检（只读、纯标准库）
├── run_scheduled.py         # 本地定时兜底（不依赖 GitHub Actions）
├── simple_analyzer.py       # 买入建议分析
├── sector_data.py           # 板块数据获取（新浪 → 东财降级）
├── web_server.py            # Web 服务器
├── config/                  # 配置文件（含 multi_source.json）
├── strategy/                # 15 种选股策略
├── trading/                 # 交易 / 回测相关
├── utils/                   # 工具函数
│   ├── biga_sources.py      # 多源接入层（本项目链路映射）
│   └── market_sources.py    # 多源容灾底座（与 limit-up-relay 同源）
├── web/                     # Web 前端
├── data/                    # 数据文件（db 不上传）
└── .github/workflows/       # 10 条 GitHub Actions 流水线
```

## GitHub Actions 流水线

| Workflow | 说明 | 触发时间（北京时间） |
|----------|------|----------|
| `intraday-selection.yml` | 盘中选股观察池 | 交易日 12:53 |
| `selection.yml` | 收盘选股 + 复盘 | 交易日 19:33 |
| `morning-news.yml` | 早间新闻 | 每天 08:13 |
| `evening-news.yml` | 晚间新闻 | 每天 21:53 |
| `keep-alive.yml` | 保持仓库活跃 | 每周二 01:03 |
| `check-sources.yml` | 数据源健康自检（只读） | 每周一 07:13，也可手动运行 |
| `stock-query.yml` | 个股深度分析（查任意股 → 策略信号 + 买入建议 → 推飞书图片卡片：K 线 MA5/10/20/60 + 16 项指标 + 筹码分布 + 近 20 交易日资金净流入 + 结论） | 仅手动 |
| `verify-valuation.yml` | 真实数据取自检（估值/资金流/行情/指标，只打日志不推送） | 仅手动 |
| `ci.yml` | 代码门禁：语法/单测/Action 固定版本/注入检查 | PR 与代码 push |
| `schedule-audit.yml` | 档期对账：核对各任务「应到/实到」 | 每天 22:33 |

所有流水线都配置了最小权限 `permissions: contents: read`、
`concurrency` 防重复运行、`TZ: Asia/Shanghai` 与失败告警。
选股类任务在装依赖前先用纯标准库脚本做交易日预检，节假日直接跳过，
不会白白消耗 Actions 额度或推送空消息。

## GitHub Actions 被停用时的本地兜底

如果仓库页面出现红字 **"GitHub Actions is currently disabled for this
repository. Please reach out to GitHub Support for assistance."**，说明是
GitHub 平台侧的禁用（常见于风控/滥用检测或额度限制），**不是 workflow 写错，
也无法在 Settings → Actions 里自行重新打开**。可参考下面两条路径：

1. 打开 `Settings → Actions → General` 与 `Settings → Billing and plans` 确认，
   检查账号绑定邮箱有无 GitHub 通知，然后到 <https://support.github.com/request>
   提交工单申请复核（附仓库地址与完整报错）。社区反馈这类限制有时无法解除。
2. 若短期无法恢复，把定时任务移到本机/服务器，`run_scheduled.py` 会按同一张
   时间表分发，飞书 Webhook 仍从环境变量 `FEISHU_WEBHOOK` 读取：

```bash
# 一次性确认时间表 / 当前状态
python run_scheduled.py --list
python run_scheduled.py --status

# Linux：每 10 分钟调用一次（脚本自己判断该不该跑、同一时点当天只跑一次）
*/10 * * * * cd /path/to/BIGApush && /usr/bin/python3 run_scheduled.py >> data/scheduler.log 2>&1
```

Windows 用「任务计划程序」新建任务：程序 `python.exe`、参数 `run_scheduled.py`、
起始位置填仓库根目录，触发器设为每天每 10 分钟重复。
也可以把代码推到一个新建的仓库，在 Actions 恢复正常后重新启用 6 条流水线。

> 注：`keep-alive` 的自动提交是常见的风控触发点之一。若准备申诉，建议先停用
> 该工作流（Settings → Actions → 对应 workflow → Disable），或删除后改用本地兜底。

## 常见问题

| 现象 | 处理 |
|------|------|
| Actions 绿色但飞书没消息 | 检查 Secret `FEISHU_WEBHOOK` 是否配置、机器人是否被移除或重置；日志会打印 `::warning::` |
| 收盘选股运行很久 / 超时 | 首次全量初始化较慢；手动触发可勾选 `skip_update`，或检查 `data/stock_selection.db` 缓存是否命中 |
| 想改推送时间 | 编辑对应 workflow 的 `cron`，记得 `UTC = 北京时间 − 8 小时`，改完 push 即生效 |
| 节假日仍收到推送 | 交易日预检依赖东方财富行情时间戳；接口临时不可用时按周末规则放行，可手动禁用当天任务 |
| 选股结果几天不变 | 旧版本 UTC 时区 bug 导致跳过数据更新；更新到本版本后按 19:33 正常增量更新 |
| 手动重跑旧失败记录 | 请点 **Run workflow** 而不是失败运行里的 Re-run，后者会沿用旧提交时的 workflow 定义 |
| Actions 页显示 `GitHub Actions is currently disabled for this repository` | 平台侧禁用，不是配置错误，需联系 GitHub Support 复核；见上一节的本地兜底方案 |
| 卡片出现「量价口径 / 资金仅作参考」 | 东财主接口被限流，容灾链已自动切到新浪/腾讯/同花顺；可跑 `python check_sources.py` 查看具体哪个源挂了 |
| 日志出现 `东财行情通道不可达（RemoteDisconnected）` | 正常现象：这是探针判死后的主动熔断，本轮直接走新浪，不再逐个域名硬撞；换网络环境或东财解封后会自动恢复，无需改代码 |
| 卡片「容灾轨迹」里出现 `交叉校验：东财涨停池 N 家，本池判定 M 家` | 降级口径的家数核对结果；标「一致」可放心看，标百分比差异说明新浪榜单覆盖不全，看趋势别抠绝对值 |
| 降级当天的分数和历史对不上 | 设计如此：备用源资金口径与东财不等价，不参与评分，分数只用于当日内部排序 |

## 参考项目

本项目基于以下开源项目开发：

- [KHunter](https://github.com/ling-0729/KHunter) - A股量化交易系统，提供选股策略和数据分析框架

## 免责声明

本工具仅用于学习和研究，基于公开数据与规则化评分，**不构成任何投资建议**。
主力资金为按成交单笔金额推断的统计量，并非交易所席位真实资金；盘中快照午后可能变盘，
与收盘信号不等价；策略未经样本外寻优，历史表现不预示未来收益。
股市有风险，投资需谨慎，任何决策请结合自身风险承受能力独立判断，必要时咨询持牌专业机构。

## License

MIT
