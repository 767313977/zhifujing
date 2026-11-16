# M6.7.3 B2：PIT / Universe 统一准入守卫

## 1. 统一入口

复用 `trend_engine/pit_guard.py`，不新增第二套规则：

```python
result = evaluate_backtest_eligibility(
    mode=ResearchMode.STRICT_PIT,          # / CURRENT_SNAPSHOT_ONLY / NON_PIT_EXPLORATORY
    as_of_date="2026-09-30",
    known_at="2026-10-01",
    status_quality="VERIFIED",             # 由 security_status 查询提供；无源时 None
    universe_decision=decision,            # universe.build_historical_universe
    total_samples=...,
)
```

输出：`mode/status/eligible/formal_report_allowed/reasons/metrics`。

## 2. 覆盖的研究入口

见 [02-research-entrypoint-inventory.csv](02-research-entrypoint-inventory.csv)。

| 类型 | 入口 | 守卫 |
| --- | --- | --- |
| 正式回测 | `scripts/backtest_patterns.py` | `evaluate_backtest_eligibility` + `require_backtest_eligible` |
| 正式回测 | `scripts/backtest_trend_engine.py` | 同上；报告目录写入 `m6_research_eligibility.json` |
| 研究库 | `services/research_backtest.py` | 库本身不读取用户请求，由调用方守卫 |
| 当前页/任务 | `api/research.py`、`api/pools.py`、`api/patterns.py`、`jobs/scan_*` | `N/A_CURRENT_ONLY`（只返回当前数据） |
| 历史脚本 | `backtest_etf/order/relay/research/reversal/sector_stock`、`forward_*`、`factor_ic`、`run_m61_*`、`m62/m63` 审计 | `EXPLORATORY_ONLY`（不产出正式准入报告） |

## 3. 不合格数据

- `STRICT_PIT`：缺 `known_at` / 无状态源 / universe unknown / 越界覆盖 → 阻断（抛 `NotBacktestEligible`）；
- `CURRENT_SNAPSHOT_ONLY`：永远 `PIT_UNVERIFIED`，不得用于历史；
- `NON_PIT_EXPLORATORY`：可运行，`formal_report_allowed=False`，报告必须标注。

## 4. 绕过风险

| 风险 | 处理 |
| --- | --- |
| 直接调用 `research_backtest.run_signals` | 库文档声明不产出正式报告；调用方负责守卫 |
| `--render-only` 重生成旧报告 | 不重新计算，只渲染既有 summary；不新增结论 |
| 历史脚本未接守卫 | 标记 `EXPLORATORY_ONLY`，不得进入验收统计 |
| API 当前页被当成历史证据 | `N/A_CURRENT_ONLY`，报告不得引用为 PIT 证据 |

## 5. 测试

[tests/test_m673_all_research_entrypoints_guard.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m673_all_research_entrypoints_guard.py)（5 项）：正式入口调用统一守卫、不是只在 CLI 层、严格无源阻断、矩阵完整、库无正式输出。
