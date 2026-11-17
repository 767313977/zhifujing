# M6.7.7 B3：Scheduler Soak / 容量

- 脚本：`scripts/m677_scheduler_soak.py --minutes 10`
- 结果：`03-scheduler-capacity-results.csv`、`03-scheduler-soak-summary.json`
- 标签：`DISPOSABLE_BENCHMARK_ONLY`
- 冒烟测试：`tests/test_m677_scheduler_soak.py`（2 passed）

## 1. 10 分钟 soak 摘要

| 指标 | 值 |
| --- | --- |
| 运行时长 | 10 分钟 |
| 完成任务 | 11,686 |
| claim p50 | 14.4ms |
| claim p95 | 23.6ms |
| claim p99 | 123.1ms |
| completion p95 | 48.0ms |
| queue wait p95 | 0.0s（全部同刻执行） |
| retry rate | 20%（故意注入） |
| crash 注入 | 1,168 |
| cancel 注入 | 1,168 |
| 终态违规 | **0** |
| 重复结果 | **0** |
| 丢失任务 | **0** |
| 错误分布 | 空 |
| DB 大小 | 19,795,968 bytes |
| 最终状态 | SUCCEEDED 7,013 / SCHEDULED（待重试）4,673 |

说明：`SCHEDULED` 是 soak 有意不再次 claim 的 retry/cancel/lease 恢复结果，
计入 `pending_retries`，不计为丢失。

## 2. 覆盖

- 连续 enqueue / claim / complete；
- 10% 失败进入 RETRY_WAIT；
- 10% 故意不完成（lease 到期恢复）；
- 10% RUNNING 取消（只置请求位）；
- 每 50 个 job 执行 recovery + promote；
- 每 200 个 job `gc.collect()`；
- 结束时统一恢复并校验不变量；
- 每分钟输出吞吐、状态计数、DB 大小。

## 3. 未覆盖

- 30–60 分钟长 soak（本轮做 10 分钟，符合任务书下限）；
- 进程重启/强杀（B2 已有确定性测试）；
- 磁盘满盘（B13 用受控写入异常）；
- 多机部署。

## 4. 结论

10 分钟 disposable soak 无终态违规、无重复结果、无丢失任务；
容量数字**不得外推**为生产容量。
