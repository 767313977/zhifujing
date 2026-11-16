# M6.7.4 B2：Research Backtest 服务级强制准入

## 1. 问题

M6.7.3 的准入只存在于两个正式 CLI；`services/research_backtest.py` 被标为 LIBRARY，
假设「调用方负责守卫」。全量调用图显示 12 个脚本直接调用 `run_signals` / `load_matrix`，
其中多数没有 CLI 守卫。只要其中一个脚本把结果写成报告，就能绕过 PIT/universe 准入。

## 2. 实施

核心改动集中在 `backend/app/services/research_backtest.py`：

1. `resolve_research_eligibility(...)`：服务级准入解析。**永远内部重算**
   `evaluate_backtest_eligibility`；外部传入的 eligibility 只做交叉核验，不能提高判定。
   冲突即降级：
   - `ELIGIBILITY_POLICY_MISMATCH` / `ELIGIBILITY_POLICY_UNKNOWN`（策略版本不一致）；
   - `ELIGIBILITY_STALE`（判定时刻缺失或超过 3600 秒）；
   - `ELIGIBILITY_CLAIM_CONFLICT`（外部声称 eligible 与内部结论不一致）；
   - `ELIGIBILITY_CONTEXT_MISMATCH`（as_of / known_at 与内部上下文不一致）。
2. `run_signals(...)` 新增 `research_mode` / `eligibility` / `as_of_date` / `known_at` /
   `status_quality` / `universe_decision`：
   - 守卫在**读取行情之前**执行；
   - `STRICT_PIT` 不合格直接抛 `NotBacktestEligible`；
   - 其它模式照常运行，但 `formal_report_allowed=False`，并写 `warnings`。
3. `BacktestResult` 新增 `research_mode` / `research_eligibility` / `formal_report_allowed`，
   所有返回路径（无信号、矩阵为空、正常）都携带。
4. `require_formal_backtest(result)`：正式报告落盘前的最后一道门。
5. 默认模式为 `NON_PIT_EXPLORATORY`：旧脚本不需要改代码，但产物天然不能作为正式报告。

## 3. 绕过测试

`tests/test_m674_research_service_guard.py` 覆盖：

| 场景 | 期望 |
| --- | --- |
| 默认库调用 | `formal_report_allowed=False`，`require_formal_backtest` 抛错 |
| strict 无历史状态源 | 在空库（无表）上也先抛 `STATUS_SOURCE_MISSING`，证明守卫早于数据读取 |
| 伪造 `eligible=True` 但内部缺证据 | strict 阻断 |
| 伪造结果缺 as_of/known_at | strict 阻断 |
| 过期 eligibility（6 小时前） | `ELIGIBILITY_STALE`，eligible=False |
| 旧策略版本 `pit-0` | `ELIGIBILITY_POLICY_MISMATCH`，eligible=False |
| as_of 上下文不一致 | `ELIGIBILITY_CONTEXT_MISMATCH` |
| 未知 research_mode | `UNKNOWN_RESEARCH_MODE`，不可正式出报告 |
| 结构测试 | `run_signals` 暴露守卫参数并调用 `resolve_research_eligibility` / `require_backtest_eligible` |

## 4. 兼容性

- 所有既有 `run_signals` 调用方不传新参数 → 行为不变，只是结果多了
  `formal_report_allowed=False` 与一条 warning。
- M6.7.3 的结构测试 `test_library_entry_has_no_formal_output` 已按新架构更新：
  仍断言库不写报告（无 `write_text` / `json.dump`），并新增断言准入已下沉。
  这是**需求变化导致的口径更新**，不是弱化断言。
- 未修改任何模型公式、成交模拟、费用或样本统计逻辑。

## 5. 结论

正式历史研究的唯一结果出口是 `run_signals`，且它自带准入；CLI 守卫从「唯一保护层」
降为「第一层」。API / scheduler 未 import 该库，保持 `N/A_CURRENT_ONLY`。
