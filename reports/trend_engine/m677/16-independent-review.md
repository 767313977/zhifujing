# M6.7.7 B16：独立复核（21 问）

1. **新分支是否从真实 M6.7.6 最终 HEAD 创建？**
   是。起点 `fff46c881c8b0409eecc4d9032a5b7dd56e9de7c`；
   `git rev-list --count 087d709..HEAD` 初始为 6。

2. **既有 dirty/untracked 是否完整保留？**
   是。`reports/s6/s62/migration-report.json`（M）与
   `reports/trend_engine/m66/08-m66-branch-push-acceptance.md`（??）未清理、未提交。

3. **多进程 Scheduler 是否存在双 claim？**
   否。2/4/8/16 worker × 100/1000/10000 jobs，44 次运行 duplicate_claims=0；
   `test_multiprocess_claim_single_winner` 8 进程恰好 1 个成功。

4. **worker crash 后是否可能丢任务或重复生成结果？**
   未发现。claim 后崩溃 → RUNNING + lease，恢复为 RETRY_WAIT；
   未提交 claim → 回滚到 SCHEDULED；ledger 并发登记同 artifact 只 1 条。

5. **soak 数据是否可复现？**
   10 分钟 soak 一轮 + 2 个短冒烟测试；脚本固定 seed（无随机）与参数；
   容量数字标注 `DISPOSABLE_BENCHMARK_ONLY`，不外推生产。

6. **17 个 cache 是否逐项重新审计？**
   是。实际拆成 24 个点（含 5 个 M6.7.6 漏列的 memo/缓存），逐项源码+测试证据。
   M6.7.6 的“20 个”实际 CSV 只有 19 行，本轮已解释。

7. **所有迁移决定是否有代码或测试证据？**
   9 项 MIGRATED_IDENTITY（6 项本轮改代码 + 3 项既有）、
   2 项 revision fail-closed、13 项 VERIFIED_NA（源码/端点/测试）。

8. **fingerprint 是否被错误当作 data_revision？**
   否。字段名 `_dataset_fingerprint`；文档明确其对“同日同计数改写”不敏感；
   PIT/共享缓存仍要求可信 revision。

9. **四个额外 API route 是否有明确归类？**
   是。health/health_head/ready → operational current；sentiment next-day →
   current snapshot；均带 reason code 与 owner。

10. **route drift 是否会自动失败？**
    是。`test_static_ast_matches_runtime_table`、`test_new_route_would_be_detected_as_drift`、
    `scripts/m677_quality_gates.py` 的 `static_runtime_parity` / `no_unregistered_route`。

11. **shadow ASGI 是否正确处理 streaming/disconnect/error？**
    是。6 项 streaming/异常测试 + 6 项隔离测试通过；response 三元组不变。

12. **response/status/header 是否完全不变？**
    是。基线/开启 shadow 的消息逐条相等；`test_15_response_equality` 通过。

13. **性能 9 项 INCONCLUSIVE 是否找到根因？**
    是。亚微秒计时器噪声（5 项）、DB/fsync 尾延迟（scheduler/ledger）；
    v2 仍有 3 项保持 INCONCLUSIVE（中位数稳定、尾比超 3）。

14. **benchmark 是否有 raw samples？**
    有。`08-performance-raw-samples.json`：12 项 × 5 sessions × 200 samples。

15. **3 个 status unknown 是否得到根因结论？**
    是。CLI 启发式规则缺口（prod_ 前缀、派生重扫、供应商封装）；
    已显式分类并加测试；状态 registry 本身无 unknown 值。

16. **Replay Ledger 是否通过跨进程和回滚测试？**
    是。4 进程同 artifact 只 1 条；冲突 1 胜 1 拒；30 条并发 sequence 连续；
    篡改/尾部删除/未提交崩溃/旧快照恢复均有测试。

17. **ledger 信任根与整体回滚限制是否写清楚？**
    是。`11-artifact-ledger-threat-model.md` 明确：本地文件系统 + 进程内
    KeyProvider；整文件替换/回滚不可防，需要外部 anchor。

18. **synthetic 是否始终与真实数据证据分离？**
    是。所有 DB 在 tmp/临时目录；报告标注 `DISPOSABLE_BENCHMARK_ONLY`；
    未连接四库/staging/供应商。

19. **模型公式和样本是否完全不变？**
    是。13 个文件与 `fff46c8` blob 完全一致。

20. **四库与 staging 哈希是否一致？**
    是。before/after `dbs_unchanged=true`、`m64_unchanged=16`。

21. **是否存在未经批准的生产或供应商访问？**
    否。供应商请求/费用/生产连接/migration/push 均为 0。

## 发现与修复记录

| 发现 | 修复 |
| --- | --- |
| shadow 测试 harness 对 StreamingResponse 忙循环 | 改为单次 body + 永不 set 的 Event |
| `stock.py` 使用 `api_cache` 未导入 | 补 import（Ruff F821 发现） |
| `job_store` 无迁移链校验 | 新增 `verify_transition_chain` |
| soak lost_jobs 把重试待领误判为丢任务 | 改为“never_claimed + RUNNING” |
| 10,000 jobs 只 1 次重复 | 明确记录时间预算偏差，100/1000 仍 5 次 |
