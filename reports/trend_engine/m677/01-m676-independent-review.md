# M6.7.7 B1：M6.7.6 独立源码复核

- 复核对象：`fff46c881c8b0409eecc4d9032a5b7dd56e9de7c`
- 方式：直接读源码 + `git grep` + 现有 CSV/测试，不引用报告自述作为证据
- 结论：M6.7.6 的功能事实基本成立；但存在 6 类可验证缺口，构成本轮 B2–B13 范围。

## 1. 复核问题逐条回答

### Q1 17 个未迁移缓存的理由是否由源码证明

大部分成立，但需分级：

| 类型 | 数量 | 源码证据 |
| --- | --- | --- |
| 键已含数据签名/日期窗口（current） | 8 | `anomaly_map._theme_signature`（max date + count）、`_MAP_CACHE` 键 `(days,end,signature)`、`market._INDUSTRY_CACHE` `(day,rows,time)`、`patterns._TREND_CACHE` `(bind,start,end,date,days)`、`etf_flow`、`etf_track._DATA_CACHE`、`etf_screen._RAW_CACHE`、`stock._news_cache (code,limit)` |
| 静态/单槽配置型 | 2 | `auction._industry_cache`（日期键、行业映射）、`egress_policy._cache`（文件签名） |
| 非 API / 采集侧 | 4 | `collect_etf_bar` 两个缓存、`get_settings` lru_cache |
| 已合规 / 特殊策略 | 3 | `pools._effective_key` revision fail-closed、`stock._trap_key` A-lite、`patterns._TRACK_CACHE` 已迁移 |

结论：理由成立，但 `anomaly_map`、`market`、`patterns._TREND_CACHE` 与 `etf_*`
的键只含「数据日 + 行数 / 参数」，属于 **fingerprint 级**证据；它们服务的都是
current-only 端点，不能用于历史 as_of。B4 需逐项复核并给出 proof test。

### Q2 是否存在“看似含日期但缺 symbol/market/price domain/query mode”的键

存在结构性缺口，但不构成跨 symbol 污染：

- `anomaly_map._MAP_CACHE` / `_START_CACHE`：全局结果，键不含 symbol（不需要），
  但**不含 price domain / query mode**；
- `market._INDUSTRY_CACHE`：全局结果，键 `(day, rows, time)`，同样无 price domain；
- `patterns._TREND_CACHE`：键 `(bind, start, end, date, days)`，无 price domain；
- `stock._news_cache`：`(code, limit)`，无日期维度，属外部新闻内容。

这些键都不会被历史请求复用（对应端点无历史日期参数），但若未来端点增加
`trade_date`，当前 key 会静默复用 → B4/B5 必须加 proof test 与守卫。

### Q3 dataset fingerprint 在底层修订后是否保持不变

**会保持不变**。`MAX(trade_date)` + `COUNT(*)` 对「同一天同一行数、值被修订」
不敏感；`_theme_signature` 的注释也明确承认这一点（只能发现补行）。
因此 fingerprint 不能作为 data_revision，也不能作为 PIT 证据。

### Q4 Scheduler 事务是否覆盖 claim 与 attempt 创建

是。`SqliteJobStore.claim` 在 `BEGIN IMMEDIATE` 内完成：状态条件更新、
`attempt_number+1`、`job_attempts` 插入、`job_transitions` 插入，任一失败回滚。

### Q5 多进程下是否可能双 claim / lease 误判 / 状态覆盖

代码层面已用 `BEGIN IMMEDIATE` + 条件 UPDATE + `rowcount==1` 防双 claim，
但 **M6.7.6 只有同进程线程测试，没有真正的多进程证据**。
`busy_timeout` 行为、SIGTERM 中断、WAL 恢复均未验证（B2/B3 补齐）。

### Q6 Shadow 中间件是否影响 streaming / exception / background task

- 纯 ASGI，`send_wrapper` 原样转发所有 message；
- app 抛异常时不会执行中间件后半段，异常原样上抛；
- background task 在 app 调用内执行完毕后才返回，再评估诊断；
- streaming 未被消费或缓冲。

但 **未测试** chunked/streaming/disconnect/after-response-start 异常（B7 补齐）。

### Q7 4 个额外路由是否应纳入正式 registry

| 路由 | 注册位置 | 结论 |
| --- | --- | --- |
| `/api/health` GET | `main.py:401` `@app.get` | operational health，应登记为 current-only |
| `/api/health` HEAD | `main.py:437` `@app.head` | 同上（同一 handler 语义） |
| `/api/ready` GET | `main.py:447` `@app.get` | operational readiness |
| `/api/market/sentiment/next-day` | `market.py:414` `@sentiment_router.get` | current snapshot（`days/group/metric`，无日期） |

AST 盘点漏计原因：
- 扫描器只遍历 `backend/app/api` 且只认装饰器接收者为字面量 `router`；
- `main.py` 的 `@app.get/@app.head` 不在扫描范围；
- `sentiment_router` 接收者不叫 `router`，被跳过。

B6 将增加显式 registry + 静态/运行时 parity 测试，而不是仅改数字。

### Q8 3 个 status unknown 是合法未知、缺映射还是错误分类

3 个 unknown 来自 **CLI 分类启发式**，不是运行时状态字符串：

| 脚本 | 现状 | 结论 |
| --- | --- | --- |
| `prod_readonly_audit.py` | unknown | 应为 diagnostics_audit（规则未覆盖 `prod_`） |
| `rescan_patterns.py` | unknown | 应为 data_ingestion（派生重扫） |
| `ifind_skill.py` | unknown | 应为 data_ingestion（供应商封装/工具） |

属于**规则缺口**，不是合法未知；B10 需给出 owner、分类、证据与测试。
状态 registry 本身（15/17/7/3/3）无 unknown 状态值。

### Q9 9 项 INCONCLUSIVE 的噪声来源

原始 CSV 显示：

- `cache_hit/miss/request_memo/cache_invalidation`：亚微秒级，Windows 计时器分辨率主导；
- `artifact_hmac_sign/verify`、`cli_typed_result`、`shadow_evaluate`：微秒级，CV 受调度抖动；
- `scheduler_enqueue_claim_succeed`：每次 3 个事务 + fsync + 文件增长，p99 235ms；
- `ledger_register`：每次 append + meta 更新 + fsync，CV 2.29。

M6.7.6 harness 把 setup 与测量混在一起，且单项样本在同一进程连续采集，
无法区分 timer noise、GC、DB 增长。B8/B9 用独立进程 session + warm-up + MAD 重做。

### Q10 测试是否只验证 mock 而没有真实 adapter

- Scheduler：**单进程线程**；未验证多进程（本轮重点）；
- Shadow：真实 ASGI 调用，但未验证 streaming/disconnect；
- API cache：真实模块函数，但未做跨进程；
- Artifact ledger/key：真实 SQLite/内存实现，但多进程未测；
- CLI：真实子进程（PowerShell/CMD）；
- 性能：真实操作，但同进程连续采样。

## 2. 与 M6.7.6 报告的差异

| # | 报告表述 | 源码事实 | 影响 |
| --- | --- | --- | --- |
| 1 | 17 个缓存“已含日期/配置维度” | 多数属实，但 fingerprint 对原地修订不敏感 | B4/B5 需 proof test |
| 2 | “多进程可靠”未声明 | 实际只测线程 | B2/B3 补 |
| 3 | 4 个额外路由 fail closed | 正确，但未登记 operational 分类 | B6 补 registry |
| 4 | shadow ASGI 安全 | 基本成立，streaming/异常未测 | B7 补 |
| 5 | 9 项 INCONCLUSIVE 为噪声 | 方向正确，未分离 setup/timer | B8 补 |
| 6 | 3 个 unknown | 实为 CLI 启发式规则缺口 | B10 补 |

明细见 `01-m676-claims-vs-source.csv` 与 `01-risk-register.csv`。
