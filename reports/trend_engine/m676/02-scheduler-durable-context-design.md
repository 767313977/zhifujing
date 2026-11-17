# M6.7.6 B2：Scheduler Durable Job Context 设计与数据模型

- 状态：设计完成，**未接入现有 scheduler**，**未在任何现有库执行**
- 下游：B3 在 disposable SQLite 实现 `backend/app/services/trend_engine/job_store.py`

## 1. 为什么需要

M6.7.5 的 `scheduler_temporal.JobContext` 是纯内存契约。现有
`backend/app/jobs/scheduler.py`（APScheduler `BackgroundScheduler` + `CollectLog` 表）
只能回答“某任务某天跑没跑过”，不能回答：

- 这次重试是否复用了**原始** target_date / data_revision / calendar_version；
- worker 崩溃后停在 RUNNING 的任务由谁恢复；
- 同一业务 job 被重复投递时，是否只产生一份有效结果；
- 失败 attempt 的上下文是否被新 revision 覆盖。

本轮只做**可插拔的 durable context store**，通过 feature flag 在 disposable 环境启用。

## 2. 边界

| 项 | 本轮 | 不在本轮 |
| --- | --- | --- |
| 存储 | 独立 disposable SQLite 文件 | 不写 `fupan.db` / 四个研究库 / staging |
| 接入 | `M676_SCHEDULER_PERSISTENCE=1` 才启用的适配器 | 不修改生产调度配置与 cron |
| 迁移 | 仅 `.sql` 提案文件 | 不执行任何 migration |
| 多 worker | 单进程内线程并发 + SQLite 事务 | 不做分布式协调 |

## 3. 字段决策

任务书 §7.1 的 23 个候选字段逐项判定（“不适用”必须给理由，不机械添加）。

| 字段 | 采用 | 说明 |
| --- | --- | --- |
| `job_id` | 是 | 主键，UUID4 文本；一次 enqueue 一个 |
| `idempotency_key` | 是 | 由 `scheduler_temporal.build_idempotency_key` 生成，`UNIQUE` |
| `job_type` | 是 | 现有 job 名（`collect_daily` / `daily_tail` / `scan_patterns` 等） |
| `target_trading_date` | 是 | 业务目标交易日，重试不得改变 |
| `requested_as_of` | 是 | 调用方请求的观察时点；**不得**用系统当前时间替代 |
| `original_context_json` | 是 | enqueue 时刻的 `JobContext` 完整快照（canonical JSON） |
| `data_revision` | 是 | 允许 `NULL`=未知；不得重试时重建新值 |
| `calendar_version` | 是 | 进入幂等键；缺失拒绝 enqueue |
| `query_mode` | 是 | 复用 Gateway 的 6 种 mode 字符串 |
| `created_at` | 是 | UTC ISO8601 |
| `scheduled_at` | 是 | 首次可执行时刻（UTC） |
| `started_at` | 是 | 首次 claim 时刻 |
| `finished_at` | 是 | 终态时刻 |
| `attempt_number` | 是 | 单调递增；0 表示尚未 claim |
| `max_attempts` | 是 | 默认 3，`>= 1` |
| `retry_after` | 是 | RETRY_WAIT 的下次可执行时刻 |
| `state` | 是 | 9 状态枚举，未知值 fail closed |
| `last_error_class` | 是 | 复用 `status_codes.CATEGORY_*` |
| `last_error_code` | 是 | 具体状态字符串（`PIT_UNVERIFIED` 等） |
| `diagnostic_id` | 是 | 复用 `status_codes.diagnostic_id` 生成 |
| `payload_hash` | 是 | 请求 payload 的 SHA256；同 key 不同 payload 必须拒绝 |
| `schema_version` | 是 | 整数，与 `job_schema_meta` 比对，不匹配 fail closed |
| `lease_owner` | 是（补充） | 当前持有者标识，支撑 stale RUNNING 恢复 |
| `lease_expires_at` | 是（补充） | 租约到期时刻 |
| `heartbeat_at` | 是（补充） | 最近心跳 |
| `result_artifact_id` | 是（补充） | 关联 artifact manifest 的 `artifact_id` |
| `cancel_requested_at` | 是（补充） | 人工取消请求时刻（与 RUNNING 竞争时使用） |

不采用：`priority`（现有 APScheduler 无优先级需求）、`worker_id` 独立表
（并入 `lease_owner`）、`cron_expression`（调度配置仍由 APScheduler 持有）。

## 4. 表结构

- `job_schema_meta(key, value)`：`schema_version` / `created_at` / `producer`；
- `jobs`：当前状态与完整上下文（见 `02-scheduler-schema-proposal.sql`）；
- `job_attempts`：每次 claim 一条，记录该 attempt 的 observed_at / 输入哈希 / 结果；
- `job_transitions`：append-only 审计，记录 from/to/actor/reason/diagnostic_id。

`jobs.state` 的取值由 `STATE_VALUES` 常量约束（应用层 + SQL `CHECK`）。

## 5. 状态机（摘要）

```
CREATED ──enqueue/schedule──> SCHEDULED ──claim──> RUNNING
   │                              │                  ├─success──> SUCCEEDED (终态)
   │                              │                  ├─retryable & attempt<max──> RETRY_WAIT
   │                              │                  ├─retryable & attempt>=max──> FAILED_FINAL (终态)
   │                              │                  └─non-retryable──> FAILED_FINAL (终态)
   │                              ├─cancel──> CANCELLED (终态)
   │                              └─deadline──> EXPIRED (终态)
   ├─cancel──> CANCELLED
   └─deadline──> EXPIRED
RETRY_WAIT ──retry_after 到期──> SCHEDULED
RETRY_WAIT ──cancel──> CANCELLED
RETRY_WAIT ──attempts 耗尽/截止──> FAILED_FINAL / EXPIRED
RUNNING ──lease 过期（recovery scan）──> RETRY_WAIT 或 FAILED_FINAL
终态（SUCCEEDED / FAILED_FINAL / CANCELLED / EXPIRED）──任何普通迁移──> 拒绝
UNKNOWN（读到未登记 state）──任何操作──> 拒绝（fail closed）
```

完整矩阵见 `02-scheduler-state-transition.csv`。

## 6. 幂等与并发

- `idempotency_key` 唯一索引；重复 enqueue：
  - 同 key + 同 `payload_hash` → 返回**已有** job_id，不新建（幂等命中）；
  - 同 key + 不同 `payload_hash` → 抛 `IdempotencyConflict`，不覆盖；
- claim 使用单事务：`UPDATE jobs SET state='RUNNING', attempt_number=attempt_number+1,
  lease_owner=?, lease_expires_at=?, ... WHERE job_id=? AND state IN ('SCHEDULED')
  AND (lease_owner IS NULL)`，`rowcount==1` 才算抢到；
- 两 worker 同时 claim 只有一个成功；
- attempt 记录与状态迁移在同一事务内写入；
- SQLite `busy_timeout` + 有限重试；超时返回确定错误，不静默成功。

## 7. 重试语义

- `build_retry_context` 保留原 `target_date / data_revision / calendar_version / known_at`；
- 重试时 **禁止** 重新计算 data_revision；
- `attempt_number` 严格 +1；
- 终态不可被普通 retry 覆盖（`WHERE state NOT IN (终态)`）；
- 失败任务永不写 SUCCEEDED；`completion_status` 已保证 FAILED 不映射 0。

## 8. 恢复

- `recover_stale_running(now, lease_grace)`：扫描 `state='RUNNING' AND lease_expires_at < now`；
- 依据 attempt 数与 max_attempts 决定 → RETRY_WAIT 或 FAILED_FINAL；
- 恢复动作写 `job_transitions(actor='recovery')`，并保留原 attempt 的输入身份；
- 恢复不重新 enqueue，不改变 idempotency_key。

## 9. 时间语义

- 所有时间戳 **UTC ISO8601 带时区**；
- `target_trading_date` 是业务日期（`YYYY-MM-DD`），不因时区换算漂移；
- `requested_as_of` 必须来自调用方，缺失时存 `NULL` 并记录 `AS_OF_NOT_REQUESTED`，
  不得填 `datetime.now()`；
- 本地展示时区固定 `Asia/Shanghai`，但存储不依赖本地时区。

## 10. 失败与损坏

| 场景 | 行为 |
| --- | --- |
| DB 文件不存在 | 由调用方显式 `create=True` 建库；未指定则抛错 |
| `schema_version` 不匹配 | `SchemaMismatch`，拒绝任何读写 |
| sqlite 文件损坏 / 非 SQLite | `StoreCorrupted`，拒绝操作 |
| DB locked 超时 | `StoreBusy`，调用方可重试，不返回成功 |
| 读到未登记 state | 该行视为 `UNKNOWN`，拒绝迁移 |
| `original_context_json` 非法 | 拒绝读取该 job（不猜测） |

## 11. 本轮明确不做

- 不把现有 `CollectLog` 迁入新表；
- 不改 `scheduler.py` 的 cron / catch-up 逻辑；
- 不启用生产；
- 不宣称“生产调度已持久化”。
