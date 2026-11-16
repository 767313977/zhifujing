# M6.7.2 B6：历史 Universe 生产接线（R-05）

## 1. 生产入口

| 入口 | 现状 | 本阶段处置 |
| --- | --- | --- |
| `scripts/backtest_patterns.py` | 按当日 `stock_daily` 全量取样，无历史状态 | 接入 `evaluate_backtest_eligibility`；严格模式遇 `unknown` 阻断 |
| `services/pools.build_pool` | 当日 `rps_daily ∩ stock_daily` | 不改选股逻辑（当前口径）；输出只代表当前池 |
| `services/research_screen` | 当日/窗口 `stock_daily` | 不改 API；研究报告需标注非 PIT |
| `jobs/scan_rps` | 当日横截面 + 覆盖率闸 | 已按交易日，无当前池过滤 |
| `trend_engine/universe.py` | 契约 | 被回测守卫使用；输出 included/excluded/unknown/coverage |

## 2. 缺数据时的行为

- 无历史状态仓库 → 所有证券进 `unknown`，**不默认 included/excluded**；
- 严格回测 → `NOT_BACKTEST_ELIGIBLE`；
- `universe_revision` 缺失 → `PARTIAL` 且 `excluded` 标记 `UNIVERSE_REVISION_MISSING`；
- 当前快照只能用于 `CURRENT_SNAPSHOT_ONLY`。

## 3. 真实覆盖统计

本阶段**没有**授权历史状态数据：included/excluded/unknown 的真实统计为 **N/A**。
不编造任何数字；接入真实源后按同一契约重新计算。

## 4. 幸存者偏差诊断

| 检查 | 结论 |
| --- | --- |
| 历史样本是否只来自当前上市股票 | 回测按当日有日线的票取样，但库内是否包含退市股无法证明 |
| 退市股票是否完全缺失 | 无退市名单历史，无法确认 |
| 当前板块成员是否用于历史成分 | 广度有 manifest 闸门；覆盖仅 60 交易日 |
| 代码变化造成实体错配 | 无映射表；建议稳定 `security_id` |
| 池覆盖期早于数据源覆盖起点 | 无覆盖证明，严格模式阻断 |

## 5. 测试

[tests/test_m672_universe_production_guard.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m672_universe_production_guard.py)（4 项）。
