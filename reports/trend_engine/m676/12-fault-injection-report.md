# M6.7.6 B12：端到端集成与故障注入

- 测试：`tests/test_m676_end_to_end_runtime.py`（**25 passed**：24 场景 + 1 全链路）
- 矩阵：`12-e2e-integration-matrix.csv`
- 数据：全部 synthetic；**不得**当作 G3/G9 数据证据
- 未连接四个研究库、staging、真实供应商

## 1. 链路

```
API request
  → GatewayShadowMiddleware（scope.route）
  → HistoricalReadContext / evaluate_policy
  → HistoricalApiCacheIdentity（键 + 信封）
  → synthetic data fixture
  → diagnostic_id
  → CliResult（typed exit）
  → SqliteJobStore（enqueue/claim/retry/recovery）
  → ArtifactManifest（write_artifact）
  → HMAC（KeyProvider）
  → ArtifactLedger（append-only + replay）
```

## 2. 24 场景结果

全部 PASS，逐条见 `12-e2e-integration-matrix.csv`。关键不变量：

| 不变量 | 证据 |
| --- | --- |
| RAW 永远不是 PIT | 场景 01：`pit_verified=False`、`formal_report_allowed=False` |
| PIT 缺 revision / known_at 必须拒绝 | 场景 03、04 |
| 缓存键隔离 | 场景 05–08 |
| 重试保留上下文 | 场景 09（revision/calendar 不变） |
| 崩溃可恢复 | 场景 10 |
| 重复投递单结果 | 场景 11 |
| 失败不返回 0 | 场景 12、18、19 |
| 篡改/重放可识别 | 场景 13、14 |
| 密钥生命周期 | 场景 15、16 |
| 账本不可用 fail closed | 场景 17 |
| 取消不误杀 RUNNING | 场景 20 |
| 并发诊断一致 | 场景 21 |
| DB 锁不冒充成功 | 场景 22 |
| 诊断故障隔离 | 场景 23 |
| 响应完全相等 | 场景 24（status/headers/body） |

## 3. 故障注入清单

| 注入点 | 方式 | 结果 |
| --- | --- | --- |
| Gateway 策略异常 | monkeypatch `evaluate_policy` 抛错 | 响应不变；记录 `SHADOW_EVALUATION_FAILED` |
| 诊断 sink 异常 | sink 抛 RuntimeError | 响应不变；warning 日志 |
| 缓存值损坏 | 旧格式 / schema 错 / 键不符 | miss 并重算 |
| scheduler 崩溃 | claim 后不 heartbeat，时间前进 | `WORKER_LEASE_EXPIRED` → RETRY_WAIT |
| scheduler 重复 | 同 key 同 payload | 同 job_id，created=false |
| DB locked | 外部 `BEGIN IMMEDIATE` | `StoreBusy` |
| artifact 篡改 | 修改文件内容 | `ARTIFACT_CONTENT_MISMATCH` |
| artifact 重放 | 再次 verify | `replay=True` |
| ledger 损坏/回滚 | 非 SQLite / 删尾行 | `LedgerCorrupted` / `LedgerIntegrityError` |
| key revoked | revoke 后 verify | `KeyRevoked` |

## 4. 明确限制

- 这是 **synthetic harness**，不证明真实数据可用；
- 不验证 G3/G9 数据许可；
- 不验证生产 HTTP 服务器（ASGI 直调）；
- 不验证多进程 / 多 worker；
- 不改变任何公开 API 行为。
