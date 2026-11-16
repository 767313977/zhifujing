# M6.7.5 B10：Scheduler / Job 时间语义与重试封口

实现：`backend/app/services/trend_engine/scheduler_temporal.py`（纯函数）
测试：`tests/test_m675_scheduler_temporal_semantics.py`（7 项）
矩阵：`10-scheduler-job-matrix.csv`

## 1. 复核现有 scheduler

- 使用 `misfire_grace_time` + `coalesce`，避免重复/漏跑；
- 补跑/重试有采集锁与次数上限；
- 失败不会写成成功（有 ok/partial/failed 状态）；
- **缺口**：没有持久化原始任务上下文（data_revision / calendar_version /
  幂等键），重试时无法证明「没有用新 revision 冒充原任务结果」；
- 没有 DST 处理（当前 Asia/Shanghai 无 DST，但跨时区部署会有风险）。

## 2. 新契约

`JobContext`：job_type、target_date、data_revision、calendar_version、timezone、
attempt、observed_at、known_at、params、backfill、pit_verified。

- `build_idempotency_key`：job_type + target_date + revision + calendar + params hash；
- `build_retry_context`：保留 target/revision/calendar/known_at，只递增 attempt；
- `validate_job_context`：缺 observed_at/calendar/revision 标记；backfill 无 PIT →
  `PIT_UNVERIFIED`；
- `completion_status`：SUCCESS=0、PARTIAL=3、FAILED=6；
- `detect_dst_issue`：显式检测歧义/不存在时刻。

## 3. 结论与未做

- 本轮**未修改 scheduler 运行代码**（避免影响生产调度）；
- 契约与测试已就绪，建议下一步把 `collect_daily` / `late_retry` 接入 JobContext；
- 在接入前，补跑结果仍标记为 `CURRENT_SNAPSHOT_ONLY`，不得作为历史 PIT。
