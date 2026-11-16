# M6.7.1 B8：缓存身份与数据 revision（R-06）

- 实现：[cache_identity.py](file:///c:/Users/76731/Documents/trae_projects/fupan/backend/app/services/trend_engine/cache_identity.py)
- 测试：[test_m671_cache_identity.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m671_cache_identity.py)（12 项）

## 1. 缓存盘点

全仓共 **39** 处 `_CACHE/_cache` 定义（进程内、TTL/容量淘汰），无持久化特征缓存。代表点见 [08-cache-key-migration-matrix.csv](08-cache-key-migration-matrix.csv)。

| 类别 | 代表 | 现有 key | 风险 |
| --- | --- | --- | --- |
| API 响应缓存 | `api/stock.py:121/168`（新闻、陷阱）、`api/etf.py:44`、`api/pools.py:72`、`api/patterns.py:129` | 库绑定 + 代码/日期 + 参数 | 库切换有隔离；无价格域/算法版本 |
| 板块/广度缓存 | `api/market.py:171`、`api/auction.py:216`、`api/admin.py:94` | 交易日 + 参数 | 板块 taxonomy 变化不会失效 |
| 地图/异动 | `api/anomaly_map.py:317/359` | 交易日 + 参数 + 时间桶 | TTL 短，风险低 |
| ETF 数据 | `services/etf_track.py:243`、`etf_screen.py:375`、`etf_flow.py:100/104`、`jobs/collect_etf_bar.py:75/147` | 库绑定 + 日期 + 参数 | 不涉及复权因子 |
| 配置/出口策略 | `config.py:490`（`lru_cache`）、`egress_policy.py:197` | 进程级单例 | 与数据版本无关 |
| 特征缓存 | 目前无持久化实现 | — | 本阶段补齐契约 |

数据修订方面：`services/data_revision.py` 提供 `data_revision` / `data_revision_meta` 与触发器，读取前 **fail closed**；未安装的库不读写缓存。

## 2. 新的特征缓存契约

`build_feature_cache_key(...)`：

- 必填：`price_domain`、`data_revision`、`algorithm_version`、`pit_policy_version`、`db_sha256`、`code_sha`、非空 `params`；
- 可选身份字段：`provider`、`dataset`、`schema_version`、`adjustment_type`、`factor_version`、`factor_base_date`、`universe_revision`、`sector_taxonomy_version`、`as_of_date`、`known_at`；
- `price_domain` 只接受 `RAW / VERIFIED_QFQ / VERIFIED_HFQ / SYNTHETIC_RETURN_CHAIN`，`UNKNOWN` **拒绝缓存**；
- 未登记的可选字段直接报错（防止静默漂移）；
- 输出前缀 `m671:`，与旧 `m63:` 键空间隔离。

## 3. 迁移与失效策略

| 场景 | 策略 |
| --- | --- |
| 旧缓存键（`m63:`） | 保留可用，不做批量迁移；新旧前缀天然不共享 |
| 价格域变化 | 键必然变化（`price_domain` 在必填集中） |
| 数据修订变化 | `data_revision` 在必填集中，键变化 |
| 算法版本变化 | `algorithm_version` 必填 |
| PIT 策略/`known_at` 变化 | `pit_policy_version` 必填；`known_at` 作为可选身份参与 |
| universe/板块 taxonomy 变化 | 通过可选身份字段参与键 |
| 缺少身份字段 | fail closed：抛 `CacheIdentityError`，不缓存 |
| 进程内 TTL 缓存 | 不持久化，重启即清空；本阶段不改其键结构，避免影响现有页面 |

## 4. 明确未做

- 没有把 `build_feature_cache_key` 接入 39 处进程内缓存；
- 没有新增持久化特征缓存；
- 没有执行任何数据库 migration 或 revision 表安装；
- 因此 R-06 记为**部分修复**（契约与测试完成，生产接线待评审）。
