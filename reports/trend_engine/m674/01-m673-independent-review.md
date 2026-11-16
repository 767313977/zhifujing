# M6.7.4 B1：M6.7.3 独立代码复核与风险重建

复核方式：逐份阅读源码与测试，不复制上一阶段报告结论；`git grep` + AST 现场枚举；
发现与 M6.7.3 文本不一致之处以现场为准。

## 1. 两个 CLI 守卫位置

| CLI | 守卫 | 是否早于数据读取 | 结论 |
| --- | --- | --- | --- |
| `scripts/backtest_patterns.py` | `evaluate_backtest_eligibility` + `require_backtest_eligible`（约 L1877） | 是（守卫后才建会话/加载行情） | 合格 |
| `scripts/backtest_trend_engine.py` | 同上（约 L825） | 是（守卫后才 `open_readonly`） | 合格 |

两处都只在 `strict_pit` 抛错；`current_snapshot` / `non_pit_exploratory` 继续运行，
但 `backtest_trend_engine` 把 eligibility 写进 `m6_research_eligibility.json`，
`backtest_patterns` 只写日志（它的产物没有正式报告目录概念）。

## 2. `research_backtest.py` 的绕过面

现场追踪到 12 个脚本直接 import 该库，其中 8 个调用 `run_signals`，均无 CLI 守卫。
库本身在 M6.7.3 是「由调用方守卫」——**这是一个真实的 P0 绕过面**：
任意脚本把 `run_signals` 结果写盘即可产出无准入的研究结论。

本轮已修：准入下沉到 `run_signals` / `resolve_research_eligibility`（见 `02-*`）。
API / scheduler **没有** import 该库，保持展示层边界。

## 3. `formal_report_allowed` 传播

M6.7.3 只在 `backtest_trend_engine` 的 JSON 里保留 eligibility；`backtest_patterns`
只记日志；CSV / manifest 无门禁。结论：资格会随导出路径丢失。本轮用 B3 manifest
在写盘处补门禁。

## 4. 42 条缓存清单与代码不一致（重要）

M6.7.3 报告文本写「16 N/A + 19 常量」，但其 CSV 实际统计为：

| 处置 | M6.7.3 文本 | 现场 CSV/复核 |
| --- | --- | --- |
| WIRED_IDENTITY | 6 | 6 |
| PARTIAL_WIRED | 1 | 1 |
| NOT_APPLICABLE | 16 | **15** |
| CONST_NOT_CACHE | 19 | **20** |

另有 **8 个条目的符号名与当前代码不一致**（`_starts`→`_START_CACHE`、
`_map`→`_MAP_CACHE`、`trend_flags`→`_TREND_CACHE`、`fund_types`→`_FUND_TYPES_CACHE`、
`split`→`split_codes`、`oversold`→`_OVERSOLD_CACHE` 等）。本轮生成
`05-cache-42-sites-final-audit.csv` 记录真实符号与当前行号，并以 15/20/6/1 为准。

## 5. 16 个 N/A 的 AST 证据

15 个 N/A 条目所在文件均未导入 `research_backtest` / `pit_guard` / `data_revision` /
`universe` / `pricing` / `price_series`；函数作用域内也未出现 `Bars` / `price_domain` /
`volume_missing` / `amount_missing` / `known_at` / `universe_revision`。
本轮新增 `test_m674_cache_regression_guards.py` 固化这些约束。

## 6. 体检缓存（C-23 PARTIAL_WIRED）

- 键 = `code + synthetic_key_parts("trap","trap-1")`，含价格域/算法/PIT，**无 revision**；
- TTL 600s，仅 `api/stock.py` 的展示/批量徽章调用；
- `trap.base_check` 在 `services/` 其他模块无调用，不参与选股/打分/回测；
- 结论：可接受为展示缓存；不得升级为研究缓存。已加专项测试。

## 7. volume / amount 掩码

- `Bars` 有 `volume_missing/amount_missing`，切片（`pools._slice_bars`）与
  `risk_engine` 切片保留掩码；
- 但 **pattern 内 42 处直接读 `bars.volume/amount`**（数值仍是 0 占位），
  `_safe_mean` 会忽略 NaN；mask 缺失时没有任何 fail closed；
- `volume_price.py`、`research_screen._amount_ratio` 同样直接读。
→ 真实 P0：占位 0 会被当成真实观测。本轮已改为统一访问器。

## 8. PriceSeriesMetadata 保留

`Bars` 的切片路径保留 `price_domain/price_metadata`（有 M6.7.3 测试）；
`patterns.build_*` 固定 `SYNTHETIC_RETURN_CHAIN`，没有伪装复权。

## 9. data_revision 实验覆盖面

M6.7.3 的 10 项实验未覆盖：savepoint、bulk 失败、并发、crash、migration 中断、
WAL 备份、恢复后单调性、行损坏/缺失、只读连接、空事务、同事务多 DML。
本轮补到 18 项，并顺带加固 `status()` 对缺行/损坏行的 fail-closed。

## 10. 质量状态被吞的风险

- `data_revision.status` 捕获所有异常 → fail closed（可接受）；
- `backtest_patterns` 只把 eligibility 写日志，失败后仍继续跑（探索模式可接受，
  但不能产出正式报告）；
- 没有统一退出码 → 本轮 B11 增加分类与退出码。

## 11. 结论

| 级别 | 数量 | 说明 |
| --- | --- | --- |
| P0 | 3 | 库无服务级准入、量额占位被当观测、eligibility 无过期/伪造防护 |
| P1 | 5 | API 历史展示分类错误、manifest 缺失、PriceBar 无工厂、data_revision 覆盖不足、formal 资格随导出丢失 |
| P2 | 4 | 缓存计数不一致、符号漂移、体检缓存无 revision、状态无退出码 |

全部 P0/P1 在本轮修复或建立门禁；P2 记录并固化测试。
