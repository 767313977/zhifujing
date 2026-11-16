# M6.7.3 B10：开发者与运维手册

## 1. 研究准入（所有正式入口）

```bash
# 探索（默认）：可跑，但 formal_report_allowed=False
python scripts/backtest_patterns.py --research-mode non_pit_exploratory
python scripts/backtest_trend_engine.py --db <path> --research-mode non_pit_exploratory

# 严格：无历史状态源会直接阻断（预期）
python scripts/backtest_patterns.py --research-mode strict_pit --as-of 2026-09-30 --known-at 2026-10-01
```

- 统一入口：`trend_engine.pit_guard.evaluate_backtest_eligibility`；
- 不允许只在 CLI 参数层检查；
- 当前页/任务（research/pools/patterns/scan_*）为 `N/A_CURRENT_ONLY`，不得当历史证据。

## 2. 42 条缓存

- 6 处已接身份（形态跟踪、趋势模板、选股池、研究筛选、阶段、超跌）；
- 1 处部分（体检，无 revision）；
- 16 处 N/A 有结构性证据（配置/外部/ETF/展示）；
- 19 处是常量，不是缓存。

新增缓存必须调用 `cache_identity.synthetic_key_parts` 或 `build_guarded_feature_key`，缺身份则 no-cache。

## 3. 量额缺失

```python
from app.services.patterns import has_missing_volume, has_missing_amount

if has_missing_volume(bars):
    ...  # 量能指标返回不可用，不得当 0
```

- `Bars.volume/amount` 的 0 可能是缺失占位，**必须看掩码**；
- `trade_sim.amount_ratio` 在缺失时返回 `None`。

## 4. 价格域对象

| 对象 | 用途 | 禁用 |
| --- | --- | --- |
| `Bars` + `PriceSeriesMetadata` | 信号/研究（合成链，PARTIAL） | 执行、正式复权声明 |
| `ExecutionBar` | 成交价（RAW） | 信号指标 |
| `PriceBar/SignalBar` | 等真实因子后构造 | 现在不得伪造 |

## 5. data_revision（仅 disposable）

- 预演脚本/测试：`tests/test_m673_data_revision_disposable_db.py`；
- DDL：`06-data-revision-proposal.sql`；回滚：`06-data-revision-rollback.sql`；
- **未在四个原始库或 staging 安装**；
- 真实库启用前需用户批准，并先备份（含 `-wal/-shm`）。

## 6. API Phase 1/2

- 状态 `NOT_IMPLEMENTED_PENDING_APPROVAL`；
- Phase 1 响应头、Phase 2 可选 `price_meta`；
- 代理缓存必须把 header 纳入键，或禁用共享缓存；
- 未修改任何公开契约。

## 7. 状态字典

| 状态 | 可重试 | 正式报告 | 缓存 |
| --- | --- | --- | --- |
| `PRICE_DOMAIN_UNKNOWN` | 否 | 否 | 否 |
| `PRICE_DOMAIN_UNAVAILABLE` | 否 | 否 | 否 |
| `PIT_UNVERIFIED` | 否 | 否 | 否 |
| `NOT_BACKTEST_ELIGIBLE` | 否 | 否 | 否 |
| `OUTSIDE_COVERAGE` | 否 | 否 | 否 |
| `NO_COVERAGE_DATA` | 否 | 否 | 否 |
| `CACHE_IDENTITY_INCOMPLETE` | 是 | 否 | 否 |
| `DATA_REVISION_UNKNOWN` | 是 | 否 | 否 |
| `VOLUME_MISSING` | 是 | 否 | 是 |
| `AMOUNT_MISSING` | 是 | 否 | 是 |
| `DATA_QUALITY_INVALID` | 否 | 否 | 否 |

## 8. 无数据源时的运行限制

- G3/G9 冻结；`strict_pit` 会失败；
- 不做正式研究结论；
- 不调用真实供应商；
- 不把 fixture 写成真实证据；
- 不修改公开 API。
