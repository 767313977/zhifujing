# M6.7.5 B7：体检缓存 revision 决策

实现：`backend/app/api/stock.py`（`_trap_key` / `_trap_cache_get` / 调用点）
测试：`tests/test_m675_health_cache_invalidation.py`（10 项）

## 1. 复述 M6.7.4 结论

体检缓存仅 `api/stock.py` 展示调用，TTL 600s，键含价格域/算法/PIT，无 data_revision。
本轮复核仍成立（`trap.base_check` 不被服务层调用）。

## 2. 三策略比较

| 策略 | 正确性 | 复杂度 | 性能 | revision 不可用 | 多 worker | 结论 |
| --- | --- | --- | --- | --- | --- | --- |
| A 加入 revision | 高 | 中 | 略降 | 必须 no-cache | 进程内一致 | ✅ A-lite |
| B 事件失效 | 高 | 高 | 好 | 不可用 | 跨进程不可靠 | 不采用 |
| C 请求内 memo | 高 | 低 | 外网次数上升 | 可用 | 天然一致 | 备用 |

## 3. 本轮决策：A-lite

- `_trap_key(code, session)`：
  - `session=None` → 旧键（仅供测试/兼容，不用于生产缓存）；
  - session 有可信 revision → `code|consumer|domain|algorithm|pit|revision`；
  - revision 不可用 → **返回 None**；
- 调用方 `if key:` 才读/写缓存；key 为 None 时跳过跨请求缓存（请求内仍复用 `base`）；
- 缓存值损坏（无 `level` 属性）→ 删除并 miss。

当前四个原始库都没有 data_revision，因此生产上体检缓存实际**关闭跨请求复用**，
只剩按用户限流。这符合任务书「无法证明安全则禁用跨请求缓存」。

## 4. 覆盖测试

- 无 revision → key=None，旧缓存条目不会被消费；
- 有 revision → 键变化（DML 后 miss）；
- 不跨股票；
- 缓存值损坏 → fail closed；
- 并发读写无异常；
- worker 重启清空；
- TTL 过期删除；
- 调用点 guard 静态检查。
