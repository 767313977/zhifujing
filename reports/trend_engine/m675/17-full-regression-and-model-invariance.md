# M6.7.5 B17：全量回归与模型不变性

测试：`tests/test_m675_model_invariance.py`（4 项）
矩阵：`17-model-invariance-matrix.csv`、`17-test-matrix.csv`

## 1. 模型不变性

以 M6.7.4 提交 `ae9f7a8` 为基线（换行归一化后 SHA256）：

| 文件 | 分类 |
| --- | --- |
| `patterns.py` | UNCHANGED |
| `limit_rules.py` | UNCHANGED |
| `research_backtest.py` | UNCHANGED |
| `trend_engine/breakout_model.py` | UNCHANGED |
| `trend_engine/continuation_model.py` | UNCHANGED |
| `trend_engine/config.py` | UNCHANGED |
| `trend_engine/indicators.py` | UNCHANGED |
| `trend_engine/trade_sim.py` | UNCHANGED |
| `trend_engine/risk_engine.py` | UNCHANGED |
| `trend_engine/scoring.py` | UNCHANGED |
| `trend_engine/market_regime.py` | UNCHANGED |
| `scripts/backtest_trend_engine.py` | CHANGED_NON_FORMULA（slice_bars 保留掩码/价格域 + 退出码钩子） |
| `scripts/backtest_patterns.py` | CHANGED_NON_FORMULA（退出码钩子） |

结论：Model A/B/A+B 公式、参数、训练样本、交易成本/执行规则未改变。

## 2. 本轮行为变化（必须说明）

1. 体检缓存：revision 不可用时禁用跨请求缓存（性能变化，响应内容不变）；
2. 退出码契约：内部映射按任务书重排（尚未影响默认 CLI 行为）；
3. 预检脚本：新增 symlink/硬链接/URI/schema 指纹拒绝；
4. artifact：新增 schema/算法/key_id，默认 SHA256 行为兼容；
5. `stock.py` 缓存值损坏时 fail closed。

这些变化导致 4 个既有测试需要更新（`test_risk_badges`、`test_audit_fixes_20261023`、
`test_devin_review_fixes`、`test_m674_cache_regression_guards`）：fixture 安装
data_revision、缓存键改为带 session 的真实键、m674 断言改为新契约。
**没有删除测试或弱化断言**。

## 3. 测试执行

- M6.7.5 定向：见 `17-test-matrix.csv`；
- 全量：见最终验收报告第 19 节；
- Ruff：All checks passed；
- mypy：NOT_RUN（未安装）。
