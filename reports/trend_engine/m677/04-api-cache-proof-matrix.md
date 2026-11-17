# M6.7.7 B4：API Cache 逐项证明矩阵

- 复审对象：`reports/trend_engine/m676/06-api-cache-migration-inventory.csv` + 全仓扫描
- 重新扫描结论：**M6.7.6 的“20 个缓存点”实际只有 19 行**；本轮新发现 5 个
  未列入的缓存/memo，共 **24 个点**。这不是数字凑整，而是逐项证据。
- 明细：`04-api-cache-20-point-reaudit.csv`
- 最终处置：`05-api-cache-final-migration-matrix.csv`

## 1. 20 vs 19 vs 24

| 来源 | 数量 | 说明 |
| --- | --- | --- |
| M6.7.6 报告表述 | 20 | 报告文字 |
| M6.7.6 CSV 实际行数 | 19 | 少 1 行，未解释 |
| 本轮全仓扫描 | 24 | 新增 `stock_phase._PHASE_CACHE`、`_OVERSOLD_CACHE`、`research_screen._CACHE`、`research_backtest._cache`、`pools.trend_cache` |

其中 `research_backtest._cache` 与 `pools.trend_cache` 是**实例/请求内 memo**，
不是跨请求缓存；列入清单是为了证明“不是遗漏”，而不是要求迁移。

## 2. 每个缓存点的证明方式

| 证明类型 | 适用点 | 方法 |
| --- | --- | --- |
| key 源码审查 | 全部 | 读取 key 构造函数，确认日期/symbol/参数是否进入 |
| 端点分类 | 服务层缓存 | 与 `api_endpoint_inventory` 50/106 对照，确认对应端点无历史 as_of |
| 旧值隔离 | 已迁移 9 项 | 旧 tuple/裸值/schema 不符 → miss（测试） |
| revision fail-closed | pools / trap / research_screen | revision 不可用 → 不共享缓存（测试） |
| 跨进程隔离 | 全部进程内缓存 | 子进程写入不共享、key 跨进程确定（测试） |
| 指纹敏感性 | anomaly / market / patterns.trend / etf | fingerprint 变化 → 换键（测试） |

## 3. fingerprint 的准确边界

- 定义：`MAX(trade_date)`、行数、最新 RPS 日、最新份额日等**可观测数据状态**；
- 用途：current-only 缓存的失效信号；
- **不覆盖**：同一天、同一行数下值被原地修订（复权因子回填、字段修正）；
- 因此 fingerprint **不是** data_revision，不能用于 PIT、正式报告或跨版本审计；
- 已迁移的 9 个点均在字段名上写 `_dataset_fingerprint`，不写 revision。

## 4. 三个高风险点的结论

1. `patterns._TREND_CACHE`：服务 `/patterns/hits`（可带 `date`）。已改为
   `query_mode=HISTORICAL_RAW_DISPLAY` + `as_of=day`，历史/当前键隔离。
2. `market._INDUSTRY_CACHE`：服务 `/market/industry-breadth`（无日期参数），
   key 含 `day|rows` fingerprint；current only。
3. `anomaly.start/map`：服务 `/anomaly-map`（仅 `days`），key 含 `end|signature`；
   `/anomaly-map/industry`（带 date）**不使用这两个缓存**（直接 build）。

## 5. 未迁移点的证明

- `etf_flow` / `etf_track` / `etf_screen`：key 含 `db bind + 最新日 + 参数`，
  对应端点无历史日期参数；属 current dataset cache。
- `stock_phase`：阶段/乖离是“最新数据”派生，无 request-date 维度；既有行为，
  本轮不改变。
- `research_screen`：R5-01 已 revision fail-closed，证明测试见
  `test_research_screen_cache_disabled_without_revision`。
- `jobs.*` / `egress` / `settings`：非 API 数据缓存。

## 6. 仍未证明的项

- 多 worker 下**没有共享后端**，因此 invalidation 天然不跨进程；这是架构限制，
  不是本轮可修的 bug；
- fingerprint 无法发现值级修订；若未来接入 data_revision，需要重新评估 9 个
  已迁移点是否升级为 revision-based identity；
- `stock_phase` 在历史 `patterns/hits` 请求下展示“最新阶段”，属既有语义，
  不在缓存层修复（会改变 API 结果）。
