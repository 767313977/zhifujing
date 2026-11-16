# M6.7.3 B8：质量状态传播

## 1. 状态字典

实现：[status_codes.py](file:///c:/Users/76731/Documents/trae_projects/fupan/backend/app/services/trend_engine/status_codes.py)

包含：`PRICE_DOMAIN_UNKNOWN`、`PRICE_DOMAIN_UNAVAILABLE`、`PIT_UNVERIFIED`、`NOT_BACKTEST_ELIGIBLE`、
`OUTSIDE_COVERAGE`、`NO_COVERAGE_DATA`、`CACHE_IDENTITY_INCOMPLETE`、`DATA_REVISION_UNKNOWN`、
`VOLUME_MISSING`、`AMOUNT_MISSING`、`DATA_QUALITY_INVALID`，以及 `PASS/PARTIAL/NON_PIT_EXPLORATORY/IN_COVERAGE`。

每个状态定义：含义、可重试、能否进入正式报告、能否缓存、下一步。

## 2. 传播路径

```
数据读取 → coverage/check → status
价格序列 → price_series/ensure → PARTIAL / 抛错
研究准入 → pit_guard → PASS/PIT_UNVERIFIED/NOT_BACKTEST_ELIGIBLE
缓存 → cache_identity → 抛 CacheIdentityUnavailable / 拒绝 UNKNOWN
量额 → Bars 掩码 → VOLUME_MISSING/AMOUNT_MISSING
报告 → backtest_trend_engine 写 m6_research_eligibility.json
```

## 3. 禁止

- 把 `OUTSIDE_COVERAGE`/`NO_COVERAGE_DATA` 变成空数组；
- 把 `PIT_UNVERIFIED` 变成普通成功；
- 把 `UNKNOWN` 变成 `RAW`/`NORMAL`/`included`；
- 把 `VOLUME_MISSING` 变成真实 0 展示。

## 4. 消费者矩阵

见 [08-quality-status-consumer-matrix.csv](08-quality-status-consumer-matrix.csv)。

## 5. 测试

[tests/test_m673_quality_status_propagation.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m673_quality_status_propagation.py)（6 项）。
