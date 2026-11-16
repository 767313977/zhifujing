# M6.7.2 B5：PIT 历史状态服务与回测准入（R-04）

## 1. 生产查询路径审计

| 路径 | 现状 | 处置 |
| --- | --- | --- |
| `services/limit_rules.limit_pct` | 用当前简称判 ST | 保留为 `CURRENT_SNAPSHOT_HEURISTIC`；历史回测由守卫标记 `PIT_UNVERIFIED` |
| `api/patterns._trend_flags` | 用当前 `stock_basic.name` 过滤 ST | 仅当前展示；不进入历史统计 |
| `services/trend.load_bars` | 不含 ST 判定 | 无历史状态依赖 |
| `services/research_screen` | `exclude_st` 用当前名称 | 页面筛选；历史研究需守卫 |
| `scripts/backtest_patterns.py` | 无 PIT 守卫 | **本阶段接线** |

## 2. 三种模式

| 模式 | 语义 | 能否进入正式统计 |
| --- | --- | --- |
| `STRICT_PIT` | 要求 `as_of_date` + `known_at` + 历史状态来源 | 是（全部证据齐全时） |
| `CURRENT_SNAPSHOT_ONLY` | 当前快照，非历史 | 否（`PIT_UNVERIFIED`） |
| `NON_PIT_EXPLORATORY` | 探索性运行 | 否（`formal_report_allowed=False`） |

## 3. 实现

`trend_engine/pit_guard.py`：

- `evaluate_backtest_eligibility(...)`：同时检查 PIT 证据与 universe 的 `unknown`；
- `require_backtest_eligible(...)`：不合格直接抛 `NotBacktestEligible`；
- 结果带 `status`：`PASS / PARTIAL / PIT_UNVERIFIED / NOT_BACKTEST_ELIGIBLE / NON_PIT_EXPLORATORY`。

## 4. 接入

`scripts/backtest_patterns.py` 新增：

- `--research-mode strict_pit|current_snapshot|non_pit_exploratory`（默认探索）；
- `--as-of`、`--known-at`；
- 启动时评估并记录：探索模式可跑但标记非正式；`strict_pit` 无历史源直接阻断。

没有真实历史源时，`strict_pit` 的结果是 `PIT_UNVERIFIED`，**不会**把当前名称当成历史状态。

## 5. 未解决

- 无授权历史 ST/退市/停牌数据；
- `limit_rules` 的历史档位仍不确定；
- API/报告没有统一的 PIT 质量字段（等待 B9 批准）。

## 6. 测试

[tests/test_m672_pit_backtest_guard.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m672_pit_backtest_guard.py)（7 项）。
