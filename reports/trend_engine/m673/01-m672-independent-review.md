# M6.7.3 B1：M6.7.2 独立复核

复核 `1b0d1c9` 的实际代码与行为，不引用报告结论。

## 1. 十项核实

| # | 检查 | 结论 | 证据 |
| --- | --- | --- | --- |
| 1 | 7 个消费者是否真的调用 `build_return_chain_bars` | **是** | `api/stock.py:667`、`jobs/intraday_b1.py:157`、`jobs/scan_patterns.py:1005`、`pools.py:554`、`research_screen.py:673`、`stock_phase.py:195`、`trend.py:153` |
| 2 | 绕过价格域策略的路径 | **存在 4 处**：直接构造 `Bars` 的切片 | `pools._slice_bars`、`risk_engine._state_at`、`scripts/backtest_patterns._upto`、`scripts/backtest_trend_engine`（数组入口） |
| 3 | `ExecutionBar` 是否仅 RAW、有限、>0 | **是** | `price_series.execution_close` → `build_price_bar` 校验 OHLC/有限/正数 |
| 4 | 切片/排序/合并/重采样是否丢 metadata | **切片会丢** | 上述 3 处 `Bars(...)` 未传 `price_domain/price_metadata`（本阶段已修） |
| 5 | 混合域、UNKNOWN、空序列是否 fail closed | **是** | `assert_compatible_price_domains`、`ensure_series_domain`、空序列抛 `ValueError` |
| 6 | `evaluate_backtest_eligibility` 是否同时查 PIT 与 universe | **是** | `pit_guard.py` 同时检查 known_at/status 与 universe.unknown |
| 7 | `formal_report_allowed=False` 是否被报告入口尊重 | **部分** | 仅 CLI 日志；`backtest_trend_engine` 未写 eligibility（本阶段已补） |
| 8 | coverage 边界与非交易日 | **基本正确** | `check_coverage` 用日期区间；非交易日不在覆盖集合内即 `OUTSIDE_COVERAGE` |
| 9 | 旧 cache key 是否绕过新身份 | **否** | research/pools/patterns/stock_phase 键都追加身份元组 |
| 10 | 是否只在测试接线而生产未调用 | **否** | 7 个消费者与成交价均在真实代码路径调用 |

## 2. 本阶段修复

1. `pools._slice_bars`、`risk_engine._state_at`、`backtest_patterns._upto` 保留 `price_domain/price_metadata` 与量额掩码；
2. `backtest_trend_engine` 增加研究准入守卫并把 `research_eligibility` 写入报告目录；
3. `backtest_trend_engine` 不再把 NaN `pct` `nan_to_num` 成 0（改为过滤该行）；
4. 量额缺失改为显式掩码（`Bars.volume_missing/amount_missing`）；
5. `data_revision.install` 为已存在表补种 revision=0 行，避免「安装后无行」。

## 3. 未解决

- `PriceBar/SignalBar` 仍未构造（无真实因子）；
- 16 个 N/A 缓存以「非研究数据/配置/外部展示」为依据，见 B3 复审；
- 体检缓存仍无 `data_revision`（缺 session 上下文）。
