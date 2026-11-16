# M6.7.5 B6：API 历史缓存身份契约

实现：`backend/app/services/trend_engine/historical_api_cache.py`
测试：`tests/test_m675_api_cache_identity.py`（11 项）
审计：`06-api-cache-identity-audit.csv`（13 个实际缓存）

## 1. 新身份

`HistoricalApiCacheIdentity`：endpoint_id、query_mode、as_of、known_at、data_revision、
price_domain、pit_policy_version、universe_revision、stock_code、params、timezone、
schema_version。

键 = `m675-api-cache-1:<sha256(canonical)>`。

## 2. 规则

1. 历史模式必须提供 as_of；
2. `CURRENT_SNAPSHOT_ONLY` 与历史模式永不共享；
3. `HISTORICAL_RAW_DISPLAY` revision 缺失 → 显式 `NO_REVISION`（不得与 current 共享）；
4. `HISTORICAL_PIT_DISPLAY` 必须有可信 revision / known_at / PIT 策略 / 价格域，
   `NO_REVISION/UNKNOWN` 直接拒绝；
5. 参数排序无关；时区变化换键；
6. schema 版本不匹配、键不匹配、PIT 条目无 revision → fail closed。

## 3. 现有 API 缓存审计结论

| 类别 | 例子 | 结论 |
| --- | --- | --- |
| 已 wired revision | `api/pools._track_cache`、`research_screen._CACHE` | 可继续 |
| 展示缓存（无 revision） | patterns/anomaly/auction/etf/market/admin | 仅展示；不得进入正式研究 |
| 体检缓存 | `api/stock._trap_cache` | B7 已改为 revision 可用才跨请求缓存 |
| 外部新闻 | `api/stock._news_cache` | TTL 展示，非研究 |

本轮**未改**这些展示缓存的键（会改变行为），只提供统一契约与审计；
未来接入历史 PIT 展示时，必须迁移到 `HistoricalApiCacheIdentity`。
