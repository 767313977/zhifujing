# M6.7.3 B3：42 条缓存复审与 N/A 处置

## 1. 复审结果

现场逐行核对 [03-cache-42-sites-re-audit.csv](03-cache-42-sites-re-audit.csv)：

| 处置 | 数量 | 说明 |
| --- | --- | --- |
| `WIRED_IDENTITY` | 6 | 形态跟踪、趋势模板、选股池、研究筛选、阶段、超跌 |
| `PARTIAL_WIRED` | 1 | 体检缓存（价格域+算法，无 revision） |
| `NOT_APPLICABLE` | 16 | 见下 |
| `CONST_NOT_CACHE` | 19 | TTL/容量/锁/统计/版本常量 |

## 2. 16 个 N/A 的证据

| 类别 | 缓存 | 证据 |
| --- | --- | --- |
| 配置/出口 | `egress_policy._cache` | 值类型为配置对象，键为文件签名；不读行情 |
| 运维统计 | `api/admin._coverage_cache` | 表行数/覆盖统计，TTL 60s |
| 异动展示 | `anomaly_map._START_CACHE/_MAP_CACHE` | 仅用 `is_st` 名称判断；不构造 Bars |
| 行业映射 | `api/auction._industry_cache` | `dict[str,str]` 名称映射 |
| 行业广度 | `api/market._INDUSTRY_CACHE` | `IndustryBreadthOut` 展示对象 |
| ETF 展示 | `api/etf._track_cache` | ETF 独立域，不读个股 Bars |
| ETF 采集 | `jobs/collect_etf_bar._SHARE_CODES_CACHE/_FUND_TYPES_CACHE` | 采集侧代码/类型集合 |
| ETF 流量 | `services/etf_flow._USABLE_CACHE/_SPLIT_CACHE` | 日期/拆分集合 |
| ETF 数据 | `services/etf_track._DATA_CACHE` | ETF 数据集单例 |
| 新闻 | `api/stock._news_cache` | 外部新闻，值为 `StockNewsOut` |
| 交易日记 | `services/trade_journal._LEVELS_CACHE` | 日记价位映射 |
| 人气榜 | `services/trap._HOT_CACHE` | 外部展示项，10min TTL |

测试 `test_na_modules_do_not_import_trend_price_contracts` 用 AST 证明这些模块不导入 `Bars/build_return_chain_bars/PriceSeriesMetadata`，也不导入 `price_series`。

## 3. 体检缓存（部分接入）

- 值：`trap.TrapResult`，包含 60 日涨幅、换手、连板、新闻等；
- 键：`code + consumer + SYNTHETIC + trap-1 + pit-1`（`_trap_key`）；
- **未含 data_revision**：调用点没有 session 上下文，且 TTL 600s；
- 结论：保留 `PARTIAL_WIRED`。反例条件：同一进程内 10 分钟内日线被修订，可能复用旧体检；这是展示/诊断项，不进入研究统计；
- 后续：若接入 revision，需要把 session 传入 `_trap_key` 或改为请求级缓存。

## 4. 常量

19 个常量（TTL/容量/锁/统计）已用运行时类型断言证明不是缓存对象。

## 5. 测试

[tests/test_m673_cache_na_proofs.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m673_cache_na_proofs.py)（7 项）。
