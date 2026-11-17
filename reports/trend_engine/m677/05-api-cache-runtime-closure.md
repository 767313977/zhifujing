# M6.7.7 B5：API Cache 运行时闭环

- 新增迁移：`stock.news`、`anomaly.start`、`anomaly.map`、`auction.industry`、
  `patterns.trend`、`market.industry`（6 项）
- 加上 M6.7.6 已迁移 3 项，共 **9 项 MIGRATED_IDENTITY**
- 2 项 `SHARED_CACHE_DISABLED`（pools / stock.trap，revision fail-closed）
- 13 项 `VERIFIED_NA`（服务层 current cache / 非 API / 请求内 memo）
- 测试：
  - `tests/test_m677_api_cache_mutation_isolation.py`（11 passed）
  - `tests/test_m677_api_cache_cross_worker.py`（6 passed）
  - 既有 `test_m676_api_cache_runtime.py` / `test_m676_unified_cache_policy.py` 全通过

## 1. 迁移实现

| 缓存 | 键 | 值 | 模式 |
| --- | --- | --- | --- |
| stock.news | `display_cache_key("stock.news", code, limit)` | envelope | CURRENT |
| anomaly.start | identity + `end|signature` fingerprint | envelope | CURRENT |
| anomaly.map | identity + `days` + fingerprint | envelope | CURRENT |
| auction.industry | 常量 identity | envelope | CURRENT |
| patterns.trend | identity + `as_of=day` + `bar|rps|rows` | envelope | HISTORICAL_RAW |
| market.industry | identity + `days` + `day|rows` | envelope | CURRENT |

统一规则：

- 旧键（tuple/裸字符串）与旧值（无 schema）→ miss；
- `schema_version != m676-cache-value-1` → miss；
- `query_mode` 不匹配 → miss；
- 参数顺序无关（JSON sort_keys）；
- 不改 response schema / status / header。

## 2. 17 项关闭方式

M6.7.6 的 17 个“未迁移”拆分后：

| 处理 | 数量 |
| --- | --- |
| 本轮实际迁移 | 6 |
| 原本已迁移 | 3 |
| revision fail-closed | 2 |
| current-only 服务层/非 API/请求内 memo（VERIFIED_NA） | 13 |

M6.7.6 的“17”含 3 个已迁移项计数错误（migrated 列混入 UNKNOWN/RAW_DISPLAY），
本轮以 24 点清单重新对齐。

## 3. fingerprint 命名与强度

- 字段名强制 `_dataset_fingerprint`；
- 不写 `data_revision`、不写 `revision`；
- 输入字段：
  - anomaly：`end + LimitPool 窗口最大日 + 行数`
  - market：`day + 有效行数`
  - patterns.trend：`latest_bar + latest_rps + rows`
- 强度：能发现“补行/换日”，不能发现“同日同计数改写”。

## 4. 不改变行为的证据

- 全部迁移只改缓存键/存储形态；
- 首次部署旧条目 miss → 重算一次；
- 260 项相关既有测试通过（auction/anomaly/audit/pattern）；
- 响应相等测试仍通过（B5/B12 影子链路）。

## 5. 未完成 / 需授权

- 跨进程共享缓存（Redis 等）需要基础设施授权；
- 若要把 9 个迁移点升级为 revision-based identity，需先在现有库安装
  data_revision（需用户批准）；
- `stock_phase` 的历史展示语义问题不在缓存层修复。
