# M6.7.7 B2：Scheduler 崩溃恢复报告

## 1. 注入方式

| 场景 | 方式 | 测试 |
| --- | --- | --- |
| claim 后崩溃 | 子进程 `os._exit(17)` | `test_process_crash_after_claim_is_recoverable` |
| 未提交事务崩溃 | 子进程写入不 COMMIT 后 `kill` | `test_process_crash_during_uncommitted_claim_rolls_back` |
| DB 锁 | 外部连接 `BEGIN IMMEDIATE` | `test_multiprocess_db_lock_is_busy_not_corrupt` |
| 备份/恢复 | 复制 SQLite 文件 | `test_backup_restore_preserves_lease_and_attempt` |
| 时钟前跳 | `now + 1 day` | 时钟专项 |
| 时钟回拨 | `now - 1 day` | 时钟专项 |

## 2. 结果

| 场景 | 状态 | 结果 |
| --- | --- | --- |
| claim 后崩溃（lease 5s） | RUNNING / attempt=1 | `recover_stale_running` → RETRY_WAIT，attempt 保留 |
| 未提交 claim | SCHEDULED / attempt=0 | 无 attempt 行，事务已回滚 |
| DB 锁 | SCHEDULED 不变 | `StoreBusy`，无部分写入 |
| 备份恢复 | RUNNING / attempt=1 / lease owner 一致 | 链校验通过 |
| 时钟前跳 | 过期 lease 被恢复 | 无丢任务 |
| 时钟回拨 | 不误恢复 | 状态不变 |
| 终态 + 时钟前跳 | SUCCEEDED 不变 | 终态保护 |

## 3. 可观测性

- `job_transitions` 记录 from/to/actor/reason/diagnostic_id；
- `verify_transition_chain` 检查链连续与 attempt 单调；
- recovery 的 actor=`recovery`、reason=`WORKER_LEASE_EXPIRED`。

## 4. 限制

- 未覆盖 OS 级 SIGTERM 处理器差异（只测确定性 kill 点）；
- 未覆盖网络文件系统 / 多机时钟漂移；
- disposable 通过 ≠ 生产调度高可用。
