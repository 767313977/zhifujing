# M6.7.3 B5：价格域对象边界与转换不变量

## 1. 对象矩阵

| 域 | 可构造 | 可执行 | 可信号 | 可正式回测 | 所需元数据 | 缺数据状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `RAW` | 是（`build_price_bar`） | **是**（`ExecutionBar`） | 否（`SIGNAL_POLICY` 禁止） | 否（信号域不合格） | 无 | — |
| `SYNTHETIC_RETURN_CHAIN` | 是（`build_return_chain_bars`） | 否 | 是（降级，`PARTIAL`） | 仅探索 | `is_estimated=True` | 缺失 OHLC/pct → 抛错 |
| `VERIFIED_QFQ` | 仅真实因子 | 否 | 是 | 是 | 五因子血缘 + `OK` | 因子缺失 → `PRICE_DOMAIN_UNAVAILABLE` |
| `VERIFIED_HFQ` | 同上 | 否 | 是 | 是 | 同上 | 同上 |
| `UNKNOWN` | 默认 | 否 | 否 | 否 | 无 | 拒绝缓存、拒绝信号 |

## 2. 转换不变量

| 不变量 | 实现 |
| --- | --- |
| 不得静默改变 price_domain | `metadata_from_bars` 只读；`ensure_series_domain` 只校验 |
| 不得丢 metadata | 3 处切片已显式传递（本阶段修复） |
| synthetic 不得改标 QFQ/HFQ | `validate_price_series` 标 `SYNTHETIC_CLAIMS_ADJUSTED`；`ensure` 抛错 |
| RAW 不得改标 VERIFIED | `build_verified_adjusted_series` 只接受 `VERIFIED_*` |
| 混合域合并拒绝 | `assert_compatible_price_domains` |
| 序列化保留域/质量 | `describe_price_domain` + JSON 元数据 |
| ExecutionBar 始终 RAW | `execution_close` → `build_price_bar` → `to_execution_bar` |

## 3. 工厂接口

`build_verified_adjusted_series` 已就绪：无完整因子血缘/非正因子 → `PriceDomainViolation`。
在真实因子接入前，不构造 `VERIFIED_*`，也不把合成链升级。

## 4. 测试

[tests/test_m673_price_domain_transform_invariants.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m673_price_domain_transform_invariants.py)（11 项）。
