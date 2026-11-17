# M6.7.6 B7：体检缓存与 API 缓存统一策略

- 新增：`backend/app/services/trend_engine/cache_policy.py`
- 接入：`api/stock.py::_trap_key`
- 测试：`tests/test_m676_unified_cache_policy.py`（**17 passed**）
- 矩阵：`07-cache-policy-matrix.csv`（22 行）

## 1. 三个作用域

| 作用域 | 含义 | 本轮 |
| --- | --- | --- |
| `REQUEST_MEMO` | 请求内复用（同一请求多次取数） | 永远允许 |
| `SHARED_PROCESS` | 进程内跨请求共享 | 需身份证据 |
| `SHARED_CROSS_PROCESS` | 多进程 / 多 worker 共享 | **一律拒绝**（仓库无 Redis 等后端） |

## 2. 判定规则

| 模式 | 共享缓存允许条件 |
| --- | --- |
| `HISTORICAL_PIT_DISPLAY` | 可信 revision + known_at + 可信价格域 + PIT 策略版本，四者齐全 |
| `HISTORICAL_RAW_DISPLAY` | 可信 revision **或** 数据集 fingerprint |
| `CURRENT_SNAPSHOT_ONLY` | 可信 revision **或** 数据集 fingerprint |
| `UNKNOWN_UNVERIFIED` / 未登记 | 拒绝（只能 request memo） |

不可信 revision：`None`、空串、`UNKNOWN`、`NO_REVISION`、`DATA_REVISION_UNKNOWN`。
不可信价格域：`None`、空串、`UNKNOWN`、`SYNTHETIC_RETURN_CHAIN`。

## 3. 体检缓存复核

M6.7.5 A-lite 的实际行为（`_trap_key`）：

1. 无 session → 返回 base 键（请求内使用）；
2. 有 session → `resolve_db_identity`；
3. 身份失败（`CacheIdentityUnavailable` 或任何异常）→ 返回 `None`，调用方跳过缓存；
4. 本轮新增：身份交给 `evaluate_cache_policy` 二次判定，返回空/不可信值时同样 `None`。

因此：

- 四个原始库**没有 data_revision** → 生产仍是“跨请求缓存关闭”；
- 新引入的 API cache identity **不会**重新打开体检跨请求缓存（两者代码路径独立，
  且策略层同样要求 revision）；
- 体检 API 的 response schema / 状态码未改动。

测试 `test_four_protected_dbs_have_no_data_revision_table` 以**只读** URI
（`mode=ro`）检查四库 `sqlite_master`，确认没有 `data_revision` 表；库不存在时跳过。

## 4. 复核旧行为

| 检查 | 结果 |
| --- | --- |
| 四库仍无 revision | 是（只读验证，未安装） |
| 跨请求缓存确实关闭 | 是（`_trap_key` 返回 None） |
| 新 cache identity 未重新启用体检缓存 | 是（无交叉引用） |
| 请求内复用仍可用 | 是（无 session 时返回 base 键） |
| revision 从 UNKNOWN 变为已知 | 键从 `None` 变为 `base|identity`（测试覆盖） |
| revision 消失 | 立即回到 `None`，不沿用旧键 |
| 多 worker | 每个 worker 独立判定，结论一致（纯函数） |
| schema mismatch | PIT/共享缓存策略拒绝；值信封另由 B6 fail closed |

## 5. 已知限制

1. `SHARED_CROSS_PROCESS` 直接拒绝，未来引入 Redis 时必须先实现 revision 同步；
2. 数据集 fingerprint 只证明“看的是同一批最新日”，不证明库内容未被重写；
3. 体检缓存仍只按 code，不含用户背景（既有设计，未改变）。
