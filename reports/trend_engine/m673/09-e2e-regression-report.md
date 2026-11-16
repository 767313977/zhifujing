# M6.7.3 B9：端到端与回归报告

## 1. 测试矩阵

| 序 | 命令 | 退出码 | 结果 |
| --- | --- | --- | --- |
| 1 | `pytest -q -p no:cacheprovider -k m673` | 0 | **62 passed** |
| 2 | `pytest -q -p no:cacheprovider -k "m672 or m671"` | 0 | **110 passed** |
| 3 | `pytest tests/test_trend_m6*.py` | 0 | **179 passed** |
| 4 | `pytest -k "pattern or trend or pool or trade or phase or rps or sector or build_bars"` | 0 | **650 passed, 1544 deselected** |
| 5 | `pytest -q -p no:cacheprovider`（全量） | 0 | **2190 passed, 4 skipped, 50 warnings**（453.40s） |
| 6 | `ruff check backend/app tests scripts` | 0 | All checks passed |
| 7 | `mypy` | — | **NOT_RUN**（未安装） |

## 2. 16 条端到端链路

[tests/test_m673_e2e.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m673_e2e.py)：

1. RAW/Bars → metadata → 趋势计算；
2. 合成链 → 研究分析允许；
3. 合成链 → 执行拒绝；
4. UNKNOWN → 缓存拒绝；
5. 缺 revision → no-cache；
6. strict PIT 无源 → 阻断；
7. current snapshot → strict 阻断；
8. unknown universe → 正式回测阻断；
9. 覆盖外日期 → `OUTSIDE_COVERAGE`；
10. 无覆盖记录 → `NO_COVERAGE_DATA`；
11. volume 0 vs 缺失；
12. amount 0 vs 缺失；
13. API schema 未变；
14. disposable DB commit/rollback；
15. revision 变化 → cache miss；
16. 同输入/版本 → 确定性；
附加：量额缺失时账本恒等。

## 3. 交易模拟器不变量

- `test_trend_m63_simulator`、`test_trend_m66_ledger` 全部通过；
- T+1、涨跌停/停牌、滑点/佣金/印花税、整手/仓位、买入不使用当日收盘权益、已实现/未实现分离均未改动；
- 仅把成交价包装为 `ExecutionBar`，并修正 `amount_ratio` 的缺失处理。

## 4. 测试副作用

全量测试仍只重写 `reports/s6/s62/migration-report.json`（既有行为，不提交）。
`test_install_data_revision` 与 `test_research_screen` 的断言已适配「install 补种 revision=0」的新行为，未弱化语义。

## 5. 新增/修复测试

| 文件 | 数量 | 内容 |
| --- | --- | --- |
| `test_m673_all_research_entrypoints_guard.py` | 5 | 正式入口守卫、矩阵完整 |
| `test_m673_cache_na_proofs.py` | 7 | 42 条复审、N/A 证据、常量 |
| `test_m673_volume_amount_semantics.py` | 9 | 0/NULL/NaN/inf/切片 |
| `test_m673_price_domain_transform_invariants.py` | 11 | 域/元数据不变量 |
| `test_m673_quality_status_propagation.py` | 6 | 状态字典与传播 |
| `test_m673_data_revision_disposable_db.py` | 10 | 安装/DML/回滚/恢复 |
| `test_m673_e2e.py` | 17 | 16 条链路 + 账本 |
