# M6.7.4 B7：PriceBar / SignalBar 有证据门槛的工厂

## 1. 现状与目标

M6.7.3 的 `PriceBar/SignalBar` 仍未构造，且库里没有复权因子与公司行为表。
本轮不调用供应商、不生成因子，只建立**拒绝不完整证据**的工厂边界。

## 2. 证据对象

`backend/app/services/trend_engine/adjustment_evidence.py`

`AdjustmentEvidence` 字段：

- `source_kind`（`PROVIDER` / `FIXTURE`）
- `factor_source` / `factor_version` / `factor_direction` / `factor_base_date`
- `factor_algorithm` / `factor_cumulative_rule`
- `corporate_action_coverage`（必须 `COMPLETE`）
- `known_at` / `effective_date`
- `provider_id` / `dataset_id` / `data_revision`
- `price_domain`（`VERIFIED_QFQ` / `VERIFIED_HFQ`）
- `is_synthetic`

## 3. fail-closed 规则

| 条件 | 结果 |
| --- | --- |
| 方向未知 | `FACTOR_DIRECTION_MISSING_OR_UNKNOWN` |
| 方向与域不一致（FORWARD↔QFQ / BACKWARD↔HFQ） | `DIRECTION_DOMAIN_MISMATCH` |
| 基准日缺失 | `FACTOR_BASE_DATE_MISSING` |
| 公司行为覆盖非 COMPLETE | `CORPORATE_ACTION_COVERAGE_INCOMPLETE` |
| known_at 缺失 | `KNOWN_AT_MISSING` |
| 供应商/数据集/revision 缺失 | `*_MISSING` |
| synthetic 标记或 synthetic 域 | `SYNTHETIC_CANNOT_UPGRADE` |
| RAW / UNKNOWN 域 | `PRICE_DOMAIN_NOT_VERIFIED` |
| fixture 证据 | `FIXTURE_NOT_REAL_DATA`（生产路径拒绝） |
| 因子 ≤ 0 / 非有限 | 抛 `AdjustmentEvidenceError` |

只有全部通过才构造 `SignalBar`（复权价 = raw × factor）与 `PriceSeriesMetadata`
（`quality_status=OK`，含因子血缘字段）。执行价通过 `execution_close_from_raw`
只取 raw，传入 factor 也不改变成交价。

## 4. 与既有对象的关系

- `pricing.PriceBar` / `SignalBar` / `ExecutionBar`：复用，不重复建模；
- `pricing.PriceSeriesMetadata` / `validate_price_series`：复用校验；
- `price_series.execution_close`：保留为生产执行价入口；
- 本模块是**正式构造入口**，不是新的价格域定义。

## 5. 测试

`tests/test_m674_adjustment_evidence_factory.py`（13 项，全部 synthetic fixture）：

- 完整 provider 证据可构造（数值 = raw × factor）；
- 缺方向/基准日/覆盖/known_at/身份 → 拒绝；
- 方向与域不一致 → 拒绝；
- synthetic / RAW / UNKNOWN → 拒绝；
- fixture 证据生产路径拒绝，`allow_fixture=True` 仅用于测试规则；
- 非正因子 → 拒绝；
- 执行价不乘因子。

## 6. 边界声明

- **没有真实复权因子，因此生产环境仍不能产出 `VERIFIED_QFQ/HFQ`**；
- 本工厂完成 ≠ G9-PRICE PASS；
- `PriceSeriesMetadata` 不会因为工厂存在而被任何生产数据自动填充。
