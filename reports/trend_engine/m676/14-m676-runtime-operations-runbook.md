# M6.7.6 运行时运维手册

- 适用范围：Trend Engine M6.7.6 本地工程闭环
- 状态：**未部署、未 push、未启用任何生产开关**
- 相关报告：`00-*` … `16-*`

## 1. Scheduler durable context

| 项 | 说明 |
| --- | --- |
| 实现 | `app/services/trend_engine/job_store.py`（`JobRepository` + `SqliteJobStore`） |
| 表 | `jobs` / `job_attempts` / `job_transitions` / `job_schema_meta` |
| 开关 | `M676_SCHEDULER_PERSISTENCE=1`（默认关闭；本轮未接生产） |
| 状态机 | CREATED → SCHEDULED → RUNNING → SUCCEEDED / RETRY_WAIT / FAILED_FINAL；CANCELLED / EXPIRED 终态 |
| 幂等 | `idempotency_key` 唯一；同 key 不同 payload → `IdempotencyConflict` |
| 恢复 | `recover_stale_running()`：RUNNING + lease 过期 → RETRY_WAIT / FAILED_FINAL |
| 重试 | `promote_due_retries()` → `SCHEDULED`；attempt 严格 +1，上下文不变 |

**回滚**：关闭开关即回到现有 APScheduler + `CollectLog` 行为；store 文件可整体删除（disposable）。

## 2. API Gateway shadow

| 项 | 说明 |
| --- | --- |
| 实现 | `app/api/shadow_gateway.py` + `main.py` 注册 |
| 开关 | `M676_API_GATEWAY_SHADOW=1`（默认关闭） |
| 行为 | 响应发出后评估策略；不改 body/headers/status；异常隔离 |
| 分类 | `api_endpoint_inventory.py`：156 个盘点端点（50 RAW / 106 current） |
| 未登记 | `UNKNOWN_UNVERIFIED`（fail closed） |
| 诊断 | `diagnostic_id` + flags；不含 token/路径/payload |

**回滚**：删除/关闭开关即可；无持久化。

## 3. API 展示缓存

| 项 | 说明 |
| --- | --- |
| 身份 | `api_cache_runtime.display_cache_key`（11 维 + dataset fingerprint） |
| 信封 | `m676-cache-value-1`；旧值/键不符 → miss |
| 已迁移 | patterns track/standing/scorecard、etf track、admin coverage |
| 未迁移 | 17 个低风险 current 缓存（见 `06-api-cache-migration-inventory.csv`） |
| revision UNKNOWN | 不允许共享缓存（`cache_policy`） |
| PIT | 需要 revision + known_at + 价格域 + PIT 策略，否则拒绝 |

**回滚**：旧进程缓存随重启清空；代码回退后旧格式自然 miss。

## 4. 体检缓存

- `_trap_key` 在 `data_revision` 不可用时返回 `None` → 只请求内复用；
- 四个原始库未安装 revision，因此生产实际关闭跨请求缓存；
- 统一策略：`cache_policy.evaluate_cache_policy`。

## 5. CLI typed result

| 项 | 说明 |
| --- | --- |
| 开关 | `M676_CLI_TYPED_RESULT=1`（默认关闭） |
| allowlist | `check_api_contract` / `check_dist` / `verify_release_package` / `prod_readonly_audit` |
| 退出码 | 0/2/3/4/5/6 |
| legacy | 119 个脚本未改；`M675_EXIT_CODES` 保持 |

## 6. Artifact KeyProvider

| 项 | 说明 |
| --- | --- |
| 实现 | `artifact_key_provider.InMemoryKeyProvider` |
| 状态 | ACTIVE / RETIRED / REVOKED |
| 规则 | 新产物用 ACTIVE；旧产物允许 RETIRED；REVOKED 拒绝 |
| 缺 key_id | 只能按 SHA256 处理（能力上限） |
| 泄露防护 | secret `repr=False`；错误消息不含密钥 |

**未做**：生产密钥、KMS/secret store、自动 rotation、重签历史 artifact。

## 7. Replay Ledger

| 项 | 说明 |
| --- | --- |
| 实现 | `artifact_ledger.ArtifactLedger`（disposable SQLite） |
| 特性 | append-only trigger、链哈希、head 回滚检测、幂等登记、冲突拒绝 |
| 判定 | `verify` 返回 registered / accepted / replay / reason |
| 组合 | 先 KeyProvider 验签，再 ledger 判重放 |

**未做**：生产账本、历史 artifact 迁移。

## 8. Status taxonomy

- `status_registry`：QUALITY(15) / DECISION(17 键→7 分类) / FAILURE(7) /
  ELIGIBILITY(3) / JOB(3)；
- 未知状态 → `UnknownStatus`；
- `UNKNOWN/PARTIAL/PIT_UNVERIFIED` 永不 PASS；
- 授权 → 5，参数 → 2，完整性 → 6。

## 9. 性能基线

- `scripts/m676_performance_baseline.py --rounds 5 --iterations 100`
- 结果：`11-performance-results.csv`；`INCONCLUSIVE` 表示噪声，不是回归；
- 门槛只对 `STABLE` 项生效，当前未启用硬门槛。

## 10. Feature flags 汇总

| 变量 | 默认 | 作用 |
| --- | --- | --- |
| `M676_SCHEDULER_PERSISTENCE` | off | durable job store 试验 |
| `M676_API_GATEWAY_SHADOW` | off | API shadow 诊断 |
| `M676_API_CACHE_IDENTITY` | off | 预留（当前缓存迁移不依赖它） |
| `M676_CLI_TYPED_RESULT` | off | CLI typed result allowlist |
| `M675_EXIT_CODES` | off | M6.7.5 backtest 退出码 |

## 11. 故障排查

| 症状 | 检查 |
| --- | --- |
| shadow 无记录 | 开关是否为 1；路由是否匹配（404 不评估） |
| 缓存一直 miss | 旧值格式 / 键不符 / schema 版本变化（预期） |
| job 卡 RUNNING | lease 是否过期；执行心跳；手动 recover |
| `StoreBusy` | 其他写者持锁；增大 busy_timeout |
| `LedgerIntegrityError` | 账本被删除/篡改 → 停止使用并恢复可信备份 |
| `UnknownKeyId` | key_id 缺失或未登记；不要猜 active key |
| CLI 退出 6 | 审计不通过或内部错误；看 stderr JSON |
| `UnknownStatus` | 代码输出了未登记状态；补注册或修复调用方 |

## 12. 回滚顺序

1. 关闭全部 `M676_*` 开关；
2. 回退代码到 `087d709`；
3. 清理 disposable DB（jobs/ledger）——它们不在仓库、不在现有库；
4. 不需要迁移回滚（本轮未在任何现有库安装 schema）。

## 13. 仍需用户授权（不得自行执行）

见 `14-m676-production-authorization-checklist.md`。
