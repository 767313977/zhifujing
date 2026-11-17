# M6.7.6 B6：API 展示缓存迁移到 HistoricalApiCacheIdentity

- 新增：`backend/app/services/trend_engine/api_cache_runtime.py`
- 迁移：`api/patterns.py`（track / standing / scorecard）、`api/etf.py`（track）、
  `api/admin.py`（coverage）
- 测试：`tests/test_m676_api_cache_runtime.py`（**20 passed**）
- 清单：`06-api-cache-migration-inventory.csv`（20 个缓存点）

## 1. 身份与信封

`display_cache_key()` 直接复用 `HistoricalApiCacheIdentity` 的 11 维：

```
endpoint_id + query_mode + as_of + known_at + data_revision + price_domain
+ pit_policy_version + universe_revision + stock_code(参数内) + 参数 + 时区 + schema
```

- 数据集「最新日线日 / 最新命中日」作为 `_dataset_fingerprint` 放进 params，
  **明确不冒充** `data_revision`；
- current snapshot 与历史模式键空间天然不同；
- 值是 `m676-cache-value-1` 信封：`{schema_version, key, query_mode, stored_at, value}`；
- 旧格式（裸对象 / tuple 键 / 旧 schema）一律 miss，不猜测、不迁移；
- TTL 只做过期，不替代版本身份。

## 2. 迁移明细

| 缓存 | 端点 | 变化 |
| --- | --- | --- |
| `patterns._TRACK_CACHE` | `/api/patterns/track`、`standing`、`scorecard` | tuple 键 → identity 字符串键；值加信封；三个入口统一 `_track_cache_key/get/set` |
| `etf._track_cache` | `/api/etf/track` | 键加 endpoint/preset/top/hold/days/bar_day/share_day；值加信封 |
| `admin._coverage_cache` | `_coverage_all`（`/api/admin/status`） | 单槽值加信封 + identity 键；失效逻辑不变 |

## 3. 未迁移清单与理由

| 缓存 | 理由 |
| --- | --- |
| `pools._track_cache` | **已合规**：`_effective_key` 在 `data_revision` 不可用时直接 no-cache，键已含 revision/价格域/PIT 身份 |
| `stock._trap_cache` | M6.7.5 A-lite 已按 revision fail closed，B7 统一评估 |
| `stock._news_cache` | 外部新闻内容，identity 不能提升上游可核验性 |
| `anomaly_map._START_CACHE/_MAP_CACHE` | 键已含最新日；不支持历史 as_of |
| `auction._industry_cache` | 行业映射静态数据 |
| `patterns._TREND_CACHE` | 键已含起止日期 + 天数窗口，仅进程内 |
| `market._INDUSTRY_CACHE` | 单槽 + 日期/天数键，无历史 PIT 维度 |
| `services/etf_flow`、`etf_track`、`etf_screen` | 服务层数据集缓存，键已含 DB bind + 最新日；不承载历史 as_of |
| `jobs/collect_etf_bar` | 采集进程内缓存，不在 API 路径 |
| `egress_policy._cache`、`get_settings` | 配置缓存，非数据缓存 |

未迁移项合计 17 个，全部属于“current snapshot + 已含日期/配置维度”的低风险缓存；
若未来其中任一支持历史 as_of，必须先按本模块改造再放开。

## 4. 行为不变性

| 项 | 结论 |
| --- | --- |
| response schema / 字段 | 不变（只改缓存键与内部存储形态） |
| HTTP status | 不变 |
| 排序 / 分页 / 默认日期 | 不变 |
| cache miss 返回 | 仍走原 build 逻辑，不返回空成功 |
| 历史数据分类 | 不变（仍 RAW，不升级 PIT） |
| 首次部署冷缓存 | 旧条目自然 miss，重建一次 |

## 5. 已知限制

1. 展示缓存仍是**进程内**：多 worker 各自一份，不共享；
2. `dataset_fingerprint` 依赖 `MAX(trade_date)`，不是数据库 revision，
   不能用于正式 PIT 结论；
3. 未接入 `resolve_db_identity`：四个原始库没有 data_revision，强接会把所有
   展示缓存变成 no-cache，造成明显性能回退（需在 B7 统一决策）；
4. PIT 模式若未来启用，`display_cache_key` 会因缺 revision 直接抛
   `CacheIdentityError`（fail closed），不会静默写不安全条目。
