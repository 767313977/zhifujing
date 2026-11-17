# M6.7.7 B2：Scheduler 多进程设计与竞争结果

- 实现：`backend/app/services/trend_engine/job_store.py`（M6.7.6）
- worker：`scripts/m677_job_worker.py`
- 压力脚本：`scripts/m677_scheduler_contention.py`
- 结果：`02-scheduler-contention-results.csv`（44 行）
- 测试：`tests/test_m677_scheduler_multiprocess.py`（10 passed）

## 1. SQLite 参数

| 项 | 值 |
| --- | --- |
| journal mode | `delete`（默认，无 WAL） |
| busy_timeout | 30,000ms（压力）/ 10,000ms（测试）/ 50ms（锁竞争测试） |
| isolation | `BEGIN IMMEDIATE` 显式事务 |
| 连接生命周期 | 每次操作独立连接，用完即关 |
| 锁粒度 | 数据库级写锁（SQLite 单写者） |

## 2. 原子性设计

claim 单事务：

```
BEGIN IMMEDIATE
  SELECT job
  校验 state=SCHEDULED / attempt<max
  UPDATE ... WHERE state='SCHEDULED'
  rowcount==1 ? 否则 ClaimLost
  INSERT job_attempts
  INSERT job_transitions
COMMIT
```

- 一个 job 同一时刻最多一个有效 owner；
- attempt 单调 +1；
- 终态条件更新 `WHERE state IN (...)`；
- 失败/异常全部 ROLLBACK。

## 3. 竞争矩阵（DISPOSABLE_BENCHMARK_ONLY）

| jobs | workers | repeats | claimed | duplicate | lost | 最低吞吐 |
| --- | --- | --- | --- | --- | --- | --- |
| 100 | 2 | 5 | 500 | 0 | 0 | 58.6/s |
| 100 | 4 | 5 | 500 | 0 | 0 | 53.2/s |
| 100 | 8 | 5 | 500 | 0 | 0 | 42.8/s |
| 100 | 16 | 5 | 500 | 0 | 0 | 36.1/s |
| 1000 | 2 | 5 | 5000 | 0 | 0 | 75.4/s |
| 1000 | 4 | 5 | 5000 | 0 | 0 | 52.2/s |
| 1000 | 8 | 5 | 5000 | 0 | 0 | 59.0/s |
| 1000 | 16 | 5 | 5000 | 0 | 0 | 51.6/s |
| 10000 | 2 | **1** | 10000 | 0 | 0 | 76.3/s |
| 10000 | 4 | **1** | 10000 | 0 | 0 | 69.6/s |
| 10000 | 8 | **1** | 10000 | 0 | 0 | 61.8/s |
| 10000 | 16 | **1** | 10000 | 0 | 0 | 40.9/s |

**偏差**：10,000 jobs 只跑 1 次重复（单次 131–245s，5 次会超过本轮时间预算）。
100/1,000 满足“至少 5 次独立重复”；全部重复的 duplicate/lost 均为 0。

## 4. 观察

- worker 越多，吞吐下降：SQLite 单写者 + 文件锁竞争，符合预期；
- 无重复 claim、无丢任务、无重复结果；
- `worker_errors` 是“竞争失败次数”（每个 worker 都会遍历全部 job id），
  不是任务失败；`claimed` 总和恒等于 jobs。

## 5. 明确限制

- 这是**单机 disposable SQLite**，不能外推为生产多机调度；
- 没有分布式锁/队列；生产化需要独立调度后端（需授权）；
- 不改变生产 `jobs/scheduler.py`。
