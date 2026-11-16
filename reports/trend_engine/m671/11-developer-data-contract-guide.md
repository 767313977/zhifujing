# M6.7.1 B11：开发者数据契约指南

## 1. 价格域怎么用

```python
from app.services.trend_engine.pricing import (
    PriceDomain, PriceSeriesMetadata, SIGNAL_POLICY, EXECUTION_POLICY,
    require_price_domain, validate_price_series, describe_price_domain,
)

meta = PriceSeriesMetadata(price_domain=PriceDomain.SYNTHETIC_RETURN_CHAIN)
require_price_domain(meta, SIGNAL_POLICY)      # 允许，但必须传播 PARTIAL
# require_price_domain(meta, EXECUTION_POLICY) # 抛 PriceDomainViolation
```

规则：

1. 新建序列**不能**默认 `RAW` 或 `QFQ`；不知道就是 `UNKNOWN`；
2. 执行路径只接受 `RAW`；
3. `SYNTHETIC_RETURN_CHAIN` 只能作为信号域降级输入，必须带 `quality_status=PARTIAL`；
4. 展示层用 `describe_price_domain` 取文案，不要手写「前复权」；
5. 同一计算禁止混域（`assert_compatible_price_domains`）。

## 2. 复权因子接入前置条件

只有同时满足以下条件才允许构造 `VERIFIED_QFQ/HFQ`：

- 因子来源、版本、方向、基准日、累计规则五项齐全；
- 因子为正、顺序正确、无重复/倒序/突变；
- 公司行为明细（除权除息日）可核对；
- 除权日复权序列连续性通过容差校验（`adjusted_series_is_continuous`）；
- 有真实样本对照，不得用 synthetic fixture 充当验证。

未满足时：`build_verified_adjusted_series` 直接抛错，**没有静默 fallback**。

## 3. 历史证券状态契约

```python
from app.services.trend_engine.security_status import (
    InMemoryStatusRepository, get_security_status,
)

snapshot = get_security_status(
    repository=repo,
    security_id="600000.SH",
    as_of_date="2024-06-30",
    known_at="2024-07-01",
    strict_pit=True,
)
# snapshot.status: ST / NORMAL / ... / UNKNOWN
# snapshot.quality_status: VERIFIED / PARTIAL / PIT_UNVERIFIED / CONFLICT
```

- 严格 PIT 缺 `known_at` → `PIT_UNVERIFIED`；
- 无来源 → `UNKNOWN`，**永远不是 NORMAL**；
- 当前简称只能用于当前展示：`current_name_heuristic` 明确返回 `historical_usable=False`。

## 4. 历史 universe

```python
from app.services.trend_engine.universe import build_historical_universe, is_backtest_eligible

decision = build_historical_universe(..., universe_revision="u-2026-11")
assert decision.coverage["unknown_ratio"] == 0  # 否则不能宣称完整
is_backtest_eligible(decision)
```

- `excluded` 必须带 `reason`；
- `unknown` 必须保留并统计；
- 报告必须打印 `universe_revision + known_at + coverage`。

## 5. 缓存身份

```python
from app.services.trend_engine.cache_identity import build_feature_cache_key

key = build_feature_cache_key(
    db_sha256=db_sha, code_sha=code_sha, params={"window": 20},
    price_domain="SYNTHETIC_RETURN_CHAIN",
    data_revision="rev-42",
    algorithm_version="rps-1.0.0",
    pit_policy_version="pit-1",
    universe_revision="u-2026-11",
    sector_taxonomy_version="kph_selected",
)
```

- `price_domain=UNKNOWN` → 抛错，不缓存；
- 缺必填字段 → fail closed；
- 新键前缀 `m671:`，旧 `m63:` 键不共享；
- 进程内 TTL 缓存暂未接入本函数。

## 6. 错误码 / 状态

| 值 | 含义 |
| --- | --- |
| `PriceDomainViolation` | 价格域或元数据不满足消费者要求 |
| `PRICE_DOMAIN_UNKNOWN` | 价格口径未知 |
| `SYNTHETIC_CLAIMS_ADJUSTED` | 合成链错误声明复权 |
| `PIT_UNVERIFIED` | 严格 PIT 缺 `known_at` 或来源 |
| `NO_STATUS_SOURCE` | 无状态来源 |
| `CONFLICT` | 同一时点多状态 |
| `NO_MATCHING_EVENT` / `NO_MATCHING_RECORD` | 无匹配历史记录 |
| `UNIVERSE_REVISION_MISSING` | 历史池缺版本 |
| `CacheIdentityError` | 缓存身份缺失或非法 |

## 7. 数据启用流程（授权前后）

1. **授权前**：只允许契约、离线测试、人工 fixture；Gate 保持关闭；
2. **拿到授权**：先落 staging，记录来源/版本/可得时间；
3. **隔离库验证**：安装 revision 触发器，跑 `m671_freeze_baseline.py` 对比哈希；
4. **小样本对照**：真实样本对齐除权日、ST 生效日；
5. **接线**：把 repository / factor provider 注入生产路径，保留旧路径；
6. **放行**：只有 G3/G9 的真实数据验收通过后才更新 Gate 状态。

## 8. 缺失数据如何保持 Gate 关闭

- 任何缺失 → `UNKNOWN` / `PIT_UNVERIFIED` / `PARTIAL`，不得填 0 或 NORMAL；
- 供应商失败 → 异常向上抛或显式空结果 + 覆盖率不足，不得当成功；
- 报告必须写出「未接入 / 覆盖不足」，不得用 schema 存在代替数据覆盖。

## 9. 前端 / 报告展示

| 状态 | 展示 |
| --- | --- |
| `RAW` | 不复权 |
| `VERIFIED_QFQ` | 前复权（已验证） |
| `VERIFIED_HFQ` | 后复权（已验证） |
| `SYNTHETIC_RETURN_CHAIN` | 收益链合成（非正式复权） |
| `UNKNOWN` | 价格口径未知 |
| `PIT_UNVERIFIED` | 历史状态未验证 |
| `PARTIAL` | 数据部分可用（需标注原因） |
