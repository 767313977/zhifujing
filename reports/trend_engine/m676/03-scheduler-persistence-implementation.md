# M6.7.6 B3：Scheduler Persistence Adapter 实现

- 实现文件：`backend/app/services/trend_engine/job_store.py`
- 测试：`tests/test_m676_scheduler_persistence.py`（26 项）、
  `tests/test_m676_scheduler_recovery.py`（11 项）
- 运行结果：**37 passed**（`pytest tests/test_m676_scheduler_persistence.py
  tests/test_m676_scheduler_recovery.py -q`）
- 数据库：仅 disposable SQLite（测试 `tmp_path`）；**未连接任何现有库**

## 1. 结构

| 层 | 内容 |
| --- | --- |
| 接口 | `JobRepository`（Protocol）：enqueue / claim / heartbeat / succeed / fail / cancel / promote_due_retries / recover_stale_running / get / counts_by_state / transitions |
| 实现 | `SqliteJobStore`：每次操作独立连接，写操作用 `BEGIN IMMEDIATE` 单事务 |
| 工厂 | `open_job_store(path, create=False, busy_timeout_ms=2000)` |
| 数据 | `jobs` / `job_attempts` / `job_transitions` / `job_schema_meta` |
| 错误 | `SchemaMismatch`、`StoreCorrupted`、`StoreBusy`、`IdempotencyConflict`、`JobNotFound`、`ClaimLost`、`IllegalTransition`、`UnknownState` |

业务层只依赖 Protocol 与 `JobRecord`，SQL 全部封装在实现内。

## 2. 关键实现选择

1. **幂等**：`idempotency_key` 唯一索引；enqueue 先查再插，同 key 不同 `payload_hash`
   直接 `IdempotencyConflict`，不覆盖原行。
2. **原子 claim**：单事务内 `SELECT` 校验 + 条件 `UPDATE ... WHERE state='SCHEDULED'
   AND attempt_number < max_attempts`，`rowcount==1` 才算抢到；随后插入 attempt 与
   transition，任一步失败整体回滚。
3. **lease/heartbeat**：claim 写 `lease_owner` / `lease_expires_at` / `heartbeat_at`；
   heartbeat 只在 `state='RUNNING' AND lease_owner=?` 时成功，否则 `ClaimLost`。
4. **终态保护**：`succeed` / `fail` 先 `_lock_running`（终态→`IllegalTransition`；
   lease 不匹配→`ClaimLost`），再条件更新。
5. **重试**：`fail(retryable=True)` 在 `attempt < max_attempts` 时进入 `RETRY_WAIT`
   并写 `retry_after`；耗尽或 non-retryable 直接 `FAILED_FINAL`。
6. **恢复**：`recover_stale_running` 扫描 `RUNNING AND lease_expires_at < now-grace`，
   按 attempt 余量进入 `RETRY_WAIT`（`retry_after=now`）或 `FAILED_FINAL`，
   `actor='recovery'`、`reason='WORKER_LEASE_EXPIRED'`，上下文不动。
7. **重试提升**：`promote_due_retries` 把到期的 `RETRY_WAIT` 改回 `SCHEDULED`，
   保留同一 `job_id` 与 `idempotency_key`。
8. **取消**：非 RUNNING 直接 `CANCELLED`；RUNNING 只写 `cancel_requested_at`，
   由执行方检查点处理，避免与 `SUCCEEDED` 竞争。
9. **时间**：`_utc()` 拒绝 naive datetime；所有写入为 UTC ISO8601 微秒；
   `requested_as_of` 只接受调用方显式参数，缺失存 `NULL`。
10. **失败关闭**：文件头非 `SQLite format 3` → `StoreCorrupted`；缺少表或
    `schema_version != 1` → `SchemaMismatch`；`quick_check` 非 ok → `StoreCorrupted`；
    读到未登记 state → `UnknownState`；busy/locked → `StoreBusy`。

## 3. 测试覆盖

| 类别 | 用例 |
| --- | --- |
| 幂等 | 同 key 同 payload 返回同一 job；同 key 不同 payload 拒绝且不覆盖；不同业务身份产生第二个 job |
| 参数 | 空 payload_hash、max_attempts<1 拒绝 |
| 并发 | 两线程同时 claim 恰好一个成功；attempt 只写 1 条 |
| 终态 | 终态不可 claim / succeed / fail；失败永不写 SUCCEEDED |
| 重试 | 保留 original_context/revision/calendar/target_date；attempt 单调；耗尽 FAILED_FINAL；非重试失败立即终态；retry_after 未到不可 claim |
| 取消 | SCHEDULED 立即取消；RUNNING 只置请求位；成功后取消返回 False |
| 时间 | 不填 requested_as_of；显式 as_of 持久化并进入 attempt.observed_at；naive 拒绝 |
| 失败关闭 | 缺文件必须 create；非 SQLite；schema_version=2；DB locked → StoreBusy；未知 state |
| 备份恢复 | 复制文件后状态/attempt/计数一致 |
| 审计 | CREATED→SCHEDULED→RUNNING→SUCCEEDED 顺序且自增 |
| 恢复 | stale RUNNING→RETRY_WAIT；耗尽→FAILED_FINAL；lease 未到期不恢复；heartbeat 阻止恢复；上下文不变；审计 actor；二次扫描幂等；并发扫描单效果；恢复后新 worker 成功；lease grace 生效 |

## 4. 已知限制

- SQLite 单写者：`BEGIN IMMEDIATE` 下并发写依赖 busy_timeout，不是分布式锁；
- 未实现跨进程 worker 心跳守护（本轮只验证单进程多线程）；
- 未与 APScheduler 的 jobstore 集成（本轮不接生产）；
- `job_id` 由 key+payload+时刻派生，仅用于可读；业务唯一性仍靠 `idempotency_key`。

## 5. 授权边界

| 项 | 计数 |
| --- | --- |
| 现有研究库写入 | 0 |
| 现有库 migration | 0 |
| 生产调度配置修改 | 0 |
| 真实供应商调用 | 0 |
