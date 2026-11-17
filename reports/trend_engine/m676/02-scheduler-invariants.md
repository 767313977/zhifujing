# M6.7.6 B2：Scheduler 不变量

每条不变量都对应 B3 的测试用例（括号内为测试文件）。

## I1 幂等

1. 同一 `idempotency_key` + 同一 `payload_hash` 重复 enqueue → 返回同一 `job_id`，
   `jobs` 行数不增加。（`test_m676_scheduler_persistence.py`）
2. 同一 `idempotency_key` + 不同 `payload_hash` → 抛 `IdempotencyConflict`，
   原行**不被覆盖**，`payload_hash` 保持首次值。
3. `idempotency_key` 由 `job_type + target_date + data_revision + calendar_version +
   params_hash + timezone` 决定；任一变化即不同业务 job。

## I2 上下文保留

4. retry 不得修改 `job_type / target_trading_date / requested_as_of /
   original_context_json / data_revision / calendar_version`。
5. `attempt_number` 严格单调 +1；不允许跳号或回退。
6. 不允许用 `datetime.now()` 填充 `requested_as_of`；调用方未提供时存 `NULL`。
7. 不允许在 retry 时重新解析 data_revision（store 只存传入值）。

## I3 原子性

8. claim = 单事务内 `state: SCHEDULED→RUNNING` + `attempt_number+1` +
   `job_attempts` 插入 + `job_transitions` 插入；任一失败整体回滚。
9. 两线程同时 claim 同一 job：恰好 1 个成功，另一个得到 `ClaimLost`，不产生第二个 attempt。
10. 状态迁移与 attempt 记录不会出现“状态变了但 attempt 没写”的中间态。

## I4 终态保护

11. `SUCCEEDED / FAILED_FINAL / CANCELLED / EXPIRED` 不接受任何后续迁移。
12. 失败 attempt 不能写入 `SUCCEEDED`；`complete(success=False)` 只能进入
    `RETRY_WAIT` 或 `FAILED_FINAL`。
13. `FAILED_FINAL` 行的 `finished_at` 非空且 `last_error_code` 非空。

## I5 恢复

14. 只有 `state='RUNNING' AND lease_expires_at < now` 的行会被 recovery scan 命中。
15. 恢复后 `attempt_number` 不重置；`original_context_json` 不变。
16. `attempt_number >= max_attempts` 的 stale RUNNING → `FAILED_FINAL`；
    否则 → `RETRY_WAIT` 且 `retry_after` 有确定值。
17. recovery 动作写 `actor='recovery'` 的 transition，可审计。

## I6 取消

18. `cancel()` 对 `CREATED / SCHEDULED / RETRY_WAIT` 立即生效 → `CANCELLED`。
19. `cancel()` 对 `RUNNING` 只设置 `cancel_requested_at`，不直接改终态；
    由执行方在检查点确认后迁移，避免与 `SUCCEEDED` 竞争。
20. 终态行 `cancel()` 返回 `False`，不写 transition。

## I7 失败关闭

21. `schema_version` 与 store 期望不一致 → `SchemaMismatch`，不读不写。
22. 文件不是 SQLite / 损坏 → `StoreCorrupted`，不返回空结果。
23. 读到未登记 `state` → `UnknownState`，拒绝迁移（不猜测、不降级）。
24. `original_context_json` 不可解析 → 拒绝该 job 的继续执行。
25. DB busy 超时 → `StoreBusy`；调用方可重试，绝不以“成功”返回。

## I8 时间

26. 所有写入时间戳 UTC 且带时区；不允许 naive datetime。
27. `target_trading_date` 只接受 `YYYY-MM-DD`，不接受带时间的字符串。
28. `retry_after` 未到 → claim 拒绝。

## I9 数据保护

29. store 只接受显式传入的路径；测试全部使用 `tmp_path`。
30. 任何代码路径不得 ATTACH 或打开 `backend/data/*.db`。
31. 备份/恢复后（复制 SQLite 文件），job 状态与 attempt 数量一致。

## I10 可观测

32. 每次状态迁移都有 `job_transitions` 行，含 `diagnostic_id`（可为空但字段存在）。
33. 成功任务可关联 `result_artifact_id`；无 artifact 的成功必须显式为空并允许。

## 与现有代码的关系

- `scheduler_temporal.build_idempotency_key` / `build_retry_context` /
  `validate_job_context` 保持为**唯一**键与校验来源，store 不重复实现；
- `status_codes.category_for` 作为 `last_error_class` 来源；
- `completion_status` 作为终态到退出码的映射，store 不自行映射退出码。
