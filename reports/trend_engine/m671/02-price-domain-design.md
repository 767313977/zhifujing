# M6.7.1 B2：统一价格域模型与正式价格入口

- 实现文件：[pricing.py](file:///c:/Users/76731/Documents/trae_projects/fupan/backend/app/services/trend_engine/pricing.py)（追加 M6.7.1 段，旧 `PriceBar/SignalBar/ExecutionBar` 保持不变）
- 测试：[test_m671_price_domain.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m671_price_domain.py)（9 项）

## 1. 价格域枚举

| 值 | 含义 | 允许来源 |
| --- | --- | --- |
| `RAW` | 原始未复权 OHLC | 供应商当日行情 |
| `VERIFIED_QFQ` | 方向/基准日/累计规则/因子血缘均验证通过的前复权 | 仅真实、已核验因子 |
| `VERIFIED_HFQ` | 同上条件的后复权 | 仅真实、已核验因子 |
| `SYNTHETIC_RETURN_CHAIN` | 由 `pct_chg` 复利构造的合成收益链 | `build_return_chain_bars` |
| `UNKNOWN` | 无法确认语义（**默认值**） | 缺失/未声明 |

约束：

- `PriceSeriesMetadata()` 默认 `price_domain=UNKNOWN`，**不存在**默认 RAW/QFQ 的构造路径；
- `SYNTHETIC_RETURN_CHAIN` 与 `VERIFIED_*` 不可互相冒充；
- 枚举之外的值在 `validate_price_series` 中被标记 `PRICE_DOMAIN_INVALID`。

## 2. 元数据字段

`PriceSeriesMetadata` 携带：

- `price_domain`、`adjustment_type`
- `factor_source`、`factor_version`、`factor_direction`、`factor_base_date`、`factor_effective_date`、`factor_cumulative_rule`
- `data_revision`、`quality_status`、`available_at`、`ingested_at`、`is_estimated`

缺失字段一律 `None`，**不允许**用默认值伪造。`FACTOR_FIELDS` 常量固定了五个因子血缘字段。

## 3. 消费者策略

| 策略 | required | accepted | forbidden | 缺失行为 |
| --- | --- | --- | --- | --- |
| `EXECUTION_POLICY` | `RAW` | `{RAW}` | QFQ / HFQ / SYNTHETIC | REJECT |
| `SIGNAL_POLICY` | `VERIFIED_QFQ` | `{VERIFIED_QFQ, SYNTHETIC}` | `RAW` | REJECT |
| `DISPLAY_POLICY` | 无 | 全部 | 无 | DEGRADE_WITH_STATUS |

说明：`SIGNAL_POLICY` 允许合成链是**降级可用**，不是等价于正式复权；调用方必须把 `quality_status` 一并向上传播。

## 4. 校验与构造

| 函数 | 行为 |
| --- | --- |
| `validate_price_series(metadata)` | 返回 `{valid, flags, price_domain, quality_status}`，不抛异常，便于批量审计 |
| `require_price_domain(metadata, policy)` | 不满足即抛 `PriceDomainViolation`（含消费者名与域值） |
| `assert_compatible_price_domains(domains)` | 同一计算出现多域或 UNKNOWN 即抛 |
| `build_verified_adjusted_series(raw_prices, factor, metadata)` | 仅 `VERIFIED_QFQ/HFQ` 且血缘完整、因子为正时构造；否则抛 |
| `mark_synthetic_return_chain(metadata)` | 清空一切复权声明并置 `is_estimated=True` |
| `describe_price_domain(metadata)` | 输出展示文案，禁止把 UNKNOWN/synthetic 写成「前复权」 |

校验规则：

1. `VERIFIED_*` 必须 `adjustment_type ∈ {FORWARD, BACKWARD}` 且五个因子字段齐全、`quality_status=OK`；
2. `RAW` 不允许携带 `FORWARD/BACKWARD` 的 `adjustment_type`；
3. `SYNTHETIC` 不得声明 `FORWARD/BACKWARD`；
4. `UNKNOWN` 一律带 `PRICE_DOMAIN_UNKNOWN` 标记。

## 5. 价格变换规则（明确边界，不实现猜测）

- OHLC 四价必须同一语义：合成链用同一 `ratio`；正式复权用同一因子；
- `pre_close`、成交价、涨跌幅、成交额分别定义：成交额不缩放；`pct_chg` 视为已按除权调整的真实收益率；
- 因子缺失/非正/方向不明/基准日不明 → 拒绝构造 `VERIFIED_*`，不 fallback；
- 不同基准日的复权序列不予比较（`assert_compatible_price_domains` + 元数据基准日核对由调用方声明）；
- 停牌日与非交易日不补价、不前值填充；
- 复权后价格与 raw 的数量关系只允许「同因子线性缩放」，由 `build_verified_adjusted_series` 保证。

## 6. 本阶段**没有**做的事（明确声明）

- 没有接入任何真实复权因子，不构造正式 adjusted series；
- 没有把 M6.6 的有限样本吻合（1.8883bp）升级为因子验证；
- 没有猜测因子方向或自动适配供应商；
- 没有改变任何指标公式；
- 没有在生产 API 里新增 `price_domain` 字段（列为 breaking-change candidate，见 B4 报告）。
