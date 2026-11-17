# M6.7.7 B8：性能 INCONCLUSIVE 根因

- 输入：`reports/trend_engine/m676/11-performance-results.csv`、
  `11-performance-environment.json`、`scripts/m676_performance_baseline.py`
- 复测：`scripts/m677_performance_harness.py`（每 session 独立进程，5 sessions）
- 结果：`08-performance-repeatability-results.csv`、`08-performance-raw-samples.json`

## 1. M6.7.6 的 9 项 INCONCLUSIVE 根因

| 基准 | M6.7.6 CV | 根因 | v2 结论 |
| --- | --- | --- | --- |
| cache_hit | 1.2038 | 亚微秒操作，Windows 计时器分辨率（~100ns–1µs）+ 同进程连续采样 | STABLE（median 0.0002ms） |
| cache_miss | 0.5862 | 同上 | STABLE |
| request_memoization | 0.8041 | 同上 | 未单列（与 cache_hit 同量级） |
| cache_invalidation | 0.9013 | 同上 | 未单列 |
| shadow_evaluate_one_endpoint | 0.5678 | 微秒级 + GC/调度抖动；逐端点循环共享 counter | STABLE（0.0104ms，CV 0.077） |
| cli_typed_result | 0.6282 | JSON 序列化 + 计时噪声 | STABLE（0.0047ms） |
| artifact_hmac_sign | 0.7560 | HMAC 微秒级 + 计时噪声 | STABLE（0.0030ms） |
| artifact_hmac_verify | 1.8148 | 同上，且 CV 受单次异常值放大 | STABLE（0.0032ms） |
| scheduler_enqueue_claim_succeed | 1.0383 | 3 个事务 + fsync + DB 文件增长 + OS 调度；p99 235ms | INCONCLUSIVE（median 45.5ms，CV 0.019，但 p95/p50 3.16） |
| ledger_register | 2.2877 | 每次 append + meta 更新 + fsync；偶发磁盘抖动 | STABLE（14.0ms，CV 0.032） |

结论：M6.7.6 的 CV 阈值（0.5）与同进程采样把“计时器噪声”误判成不稳定；
真正 tail-heavy 的是 **scheduler cycle** 与 **recovery/ledger verify 的尾延迟**。

## 2. v2 仍未收敛的 3 项

| 基准 | 中位数 | CV（跨 session） | max p95/p50 | 判定 | 解释 |
| --- | --- | --- | --- | --- | --- |
| scheduler_cycle | 45.5ms | 0.019 | 3.16 | INCONCLUSIVE | 每个 session 前若干次触发 SQLite 页缓存/fsync 抖动，尾部 100–145ms |
| scheduler_recovery_scan | 0.336ms | 0.049 | 3.49 | INCONCLUSIVE | 扫描 50+ 行；偶发页缓存未命中 |
| ledger_verify | 0.337ms | 0.038 | 4.94 | INCONCLUSIVE | 单条查询；偶发磁盘/OS 调度 |

这 3 项**中位数稳定**（CV < 0.05），但 p95/p50 超过 3；
按预先规则保持 INCONCLUSIVE，不宣称稳定，也不剔除慢样本。

## 3. 已排除的噪声源

| 来源 | 是否主导 | 证据 |
| --- | --- | --- |
| Python import / warm-up | 否 | harness 先 warmup 20 次 |
| fixture 构造 | 否 | setup 在测量外，benchmark 只测操作 |
| GC | 部分 | 微秒级项受影响；v2 用 median/MAD 降低敏感度 |
| SQLite page cache | 是（scheduler/ledger 尾延迟） | 跨 session 中位数稳定，尾部偶发 |
| WAL checkpoint | 否 | 默认 journal=delete，无 WAL |
| 进程启动 | 否 | 每 session 独立进程，启动不计入 |
| 计时器分辨率 | 是（亚微秒项） | median 0.0002ms，分辨率同量级 |
| 杀毒/索引器 | 未测 | 未关闭系统安全功能，只记录环境 |

## 4. 方法学约束

- 不删除慢样本、不选择性报告最好一轮；
- 5 个独立进程 session，每项 200 次，warm-up 20 次；
- 报告 median、p95、p99、MAD、CV、p95/p50；
- 异常判定规则预先写在 `09-performance-harness-v2.md`；
- 仍不宣称任何“优化百分比”。
