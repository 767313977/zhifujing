# M6.7.2 B10：端到端与回归报告

## 1. 测试矩阵

| 序 | 命令 | 退出码 | 结果 |
| --- | --- | --- | --- |
| 1 | `pytest -q -p no:cacheprovider tests/test_m672_*.py` | 0 | **57 passed** |
| 2 | `pytest -q -p no:cacheprovider tests/test_m671_*.py` | 0 | **53 passed** |
| 3 | `pytest -q -p no:cacheprovider tests/test_trend_m6*.py` | 0 | **179 passed** |
| 4 | `pytest -q -p no:cacheprovider -k "pattern or trend or pool or trade or phase or rps or sector or build_bars"` | 0 | **648 passed, 1472 deselected** |
| 5 | `pytest -q -p no:cacheprovider`（全量） | 0 | **2128 passed, 4 skipped, 50 warnings**（467.12s） |
| 6 | `ruff check backend/app tests scripts` | 0 | All checks passed |
| 7 | `mypy` | — | **NOT_RUN**（未安装，未新增依赖） |

## 2. 端到端 12 条链路

[tests/test_m672_end_to_end.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m672_end_to_end.py)：

1. raw daily → Bars → PriceSeriesMetadata → SIGNAL 策略；
2. 合成链 → DISPLAY 文案（不含「前复权」）；
3. 合成链 → EXECUTION → 拒绝；
4. UNKNOWN 域 → 缓存 → 拒绝；
5. 缺 data revision → `CacheIdentityUnavailable`；
6. 当前名称启发式 → 非历史；`CURRENT_SNAPSHOT_ONLY` → `PIT_UNVERIFIED`；
7. universe unknown → 严格回测不合格；
8. 概念覆盖前日期 → `OUTSIDE_COVERAGE`；
9. 缺失收益率 ≠ 零收益率；
10. RAW 成交价 → 账本 `cash + value == equity`；
11. 公开 `StockDailyRow` 字段未变（无 `price_domain`）；
12. 相同输入/版本 → 缓存键一致。

## 3. 交易模拟器不变量

- M6.3/M6.6 既有测试（`test_trend_m63_simulator`、`test_trend_m66_ledger`）全部通过；
- 本阶段只把成交价包装为 `ExecutionBar`，未改 T+1、涨跌停、费用、整手、仓位或账本公式；
- 端到端用例验证 `cash + 持仓市值 == equity`。

## 4. 兼容性

| 项 | 结论 |
| --- | --- |
| 旧 `build_bars` | 仍可用（弃用警告），数值一致 |
| `Bars` 结构 | 兼容（默认字段） |
| 公开 API schema | **未修改** |
| 指标公式 | **未修改** |
| `_trap_cache` 内部键 | 增加身份后缀；同步修正 1 处测试取值方式（未弱化断言） |
| 交易账本 | 未修改 |

## 5. 副作用

全量测试仍只重写 `reports/s6/s62/migration-report.json`（既有行为，不提交）。
未复制测试产物到受保护目录。

## 6. 性能

- 新增校验为 O(股票数) 的轻量 dataclass/策略判断；`stock_phase` 批量 3000 只增加的开销远小于其 14 秒判定；
- 缓存键新增常数元组，不改变缓存命中语义；
- 全量测试耗时 467s（M6.7.1 为 455s），差异在环境波动范围。
