# M6.7.6 B4：Scheduler opt-in 集成契约

## 1. 开关

| 环境变量 | 默认 | 作用 |
| --- | --- | --- |
| `M676_SCHEDULER_PERSISTENCE` | 关闭 | 为 true 时允许调度路径写 durable job store |

实现：`backend/app/services/trend_engine/runtime_flags.scheduler_persistence_enabled()`。
未设置 / 空 / `0` / `false` → 现有行为完全不变。

## 2. 本轮实际接入范围

**未修改 `backend/app/jobs/scheduler.py`**。原因：

1. 任务书 §9 要求“不修改生产调度配置、不运行生产 job”；
2. 现有调度是 APScheduler 单进程 + `collect_guard`，直接插入 store 需要先决定
   生产 schema 落点（属于需要授权的 migration）；
3. B2/B3 已提供可插拔接口，B12 用 synthetic harness 验证端到端，不冒险改生产路径。

因此本轮只提供：

- `JobRepository` 接口与 `SqliteJobStore` 实现；
- 本文件定义的钩子契约；
- `04-scheduler-task-migration-matrix.csv` 的逐任务方案。

## 3. 钩子契约（后续接入时遵循）

```text
with durable_job(context, payload_hash=..., store=...) as job:
    ... 原采集逻辑 ...
    job.succeed(result_artifact_id=None)
# 异常时：
#   - retryable=True  → RETRY_WAIT（保留 original context）
#   - retryable=False → FAILED_FINAL
#   - store 自身异常 → 只写日志，不影响采集
```

硬性要求：

1. `context` 必须来自真实调用参数（`target_date` 不得取 `today()` 覆盖）；
2. `data_revision` 未知时传 `None`，**不得**填造；
3. `payload_hash` 必须覆盖会影响结果的参数（如 `skip_done`、补采天数）；
4. store 异常不得改变采集结果，也不得把失败标成成功；
5. 生产启用前必须批准 schema 落点与备份策略。

## 4. 不做什么

- 不把 `CollectLog` 迁入新表；
- 不改 `collect_guard` / `TAIL_TASK` 去重；
- 不启用 `M676_SCHEDULER_PERSISTENCE` 于任何生产配置；
- 不为 maintenance / diagnostic 任务建业务 job（见矩阵 NA/P3）。
