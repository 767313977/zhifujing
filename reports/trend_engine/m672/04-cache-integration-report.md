# M6.7.2 B4：缓存分类与身份接线（R-06）

## 1. 现场扫描

全仓 `_CACHE/_cache` 模式匹配 **42 条**：

- 真实缓存存储 **23** 处（TTL dict / 单例 / 签名）；
- TTL/容量/锁/统计/版本常量 **19** 处（不是缓存，不接线）。

逐项见 [04-cache-39-sites-classification.csv](04-cache-39-sites-classification.csv)。M6.7.1 报告的「39 处」按更窄模式统计，本阶段以现场 42 条为准并说明差异。

## 2. 接线结果

| 状态 | 数量 | 说明 |
| --- | --- | --- |
| `WIRED_IDENTITY` | 6 | 价格域/算法/PIT 身份进入键 |
| `PARTIAL_WIRED` | 1 | 体检缓存有身份但无 `data_revision` |
| `NOT_APPLICABLE` | 16 | 新闻/ETF/异动/配置等与价格域无关 |
| `CONST_NOT_CACHE` | 19 | 容量/TTL/锁/统计常量 |

已接线：

| 缓存 | 身份 |
| --- | --- |
| `api/patterns._TRACK_CACHE` | `pattern_track / SYNTHETIC / pattern-track-1 / pit-1` |
| `api/patterns._TREND_CACHE` | `pattern_trend / SYNTHETIC / trend-v1 / pit-1` |
| `api/pools._track_cache` | data_revision + `pool_track / SYNTHETIC / pool-track-1 / pit-1` |
| `research_screen._CACHE` | data_revision + `research_screen / SYNTHETIC / research-screen-1 / pit-1` |
| `stock_phase._PHASE_CACHE` | 日期+行数 + `stock_phase / SYNTHETIC / stock-phase-1 / pit-1` |
| `stock_phase._OVERSOLD_CACHE` | 同上（共用版本元组） |
| `api/stock._trap_cache` | `trap / SYNTHETIC / trap-1 / pit-1`（无 revision，10min TTL） |

## 3. 身份提供者

M6.7.1 的 `build_feature_cache_key` 无法在生产调用：缺 `db_sha256/code_sha`。本阶段补：

- `resolve_db_identity(session)`：从 `data_revision`（库身份 + 各域修订）计算稳定 token；未安装/不可读 → `CacheIdentityUnavailable`；
- `code_sha()`：`trend_engine/*.py` + `patterns.py` 内容哈希，进程内只算一次；
- `build_guarded_feature_key(...)`：组合上述身份与价格域、算法版本、PIT 策略，输出 `m671:` 前缀键；
- 缺身份 → 抛错，调用方必须 no-cache。

## 4. 失效与 fail-closed

| 场景 | 行为 |
| --- | --- |
| 价格域变化 | 键变化（身份元组） |
| 算法版本变化 | 键变化 |
| PIT 策略变化 | 键变化 |
| data revision 变化 | research/pools 已有 revision；其余按日期/身份 |
| revision 不可读 | pools 返回 `None`（跳过缓存）；`build_guarded_feature_key` 抛错 |
| `UNKNOWN` 价格域 | 拒绝缓存 |
| 缺必填身份 | `CacheIdentityError` |

## 5. 明确未做

- 没有给 16 处 N/A 缓存强行塞入价格域字段（避免无意义碎片）；
- 没有把 `data_revision` 引入体检缓存（缺少 session 上下文，保留 TTL + 算法身份）；
- 没有新增持久化缓存；
- 没有安装 revision 触发器。

## 6. 测试

[tests/test_m672_cache_integration.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m672_cache_integration.py)（7 项）：键确定性、域隔离、UNKNOWN 拒绝、revision 缺失 fail closed、研究/池缓存携带身份。
