# M6.7.6 最终验收报告

- 状态：**M676_ENGINEERING_ACCEPTED_PENDING_EXTERNAL_AUTHORIZATION**
- 日期：2026-11-17
- 分支：`feat/trend-engine-m676-runtime-integration-and-operational-closure`
- 本轮性质：运行时集成与工程闭环；未部署、未 push、未启用任何生产开关

## 1. M6.7.5 基线

| 项 | 完整 SHA |
| --- | --- |
| M6.7.5 最终 HEAD | `087d7090d46305ea7e73dfe0663fee8cda0ed9ce` |
| M6.7.4 代码提交 | `ae9f7a8eb7ed4231192a1c3b8235b31a71e93b18` |
| M6.7.4 报告提交 | `10b5f9d65272eb2502028063a58c763d57f0e944` |
| M6.7 冻结基线 | `7c5e570f163ce1c389b27fd3694a7b556ea989ec` |

`git merge-base --is-ancestor 087d709 HEAD` → `BASE_OK`；新分支从该提交创建。

## 2. 新分支与最终 HEAD

| 项 | 值 |
| --- | --- |
| 分支 | `feat/trend-engine-m676-runtime-integration-and-operational-closure` |
| 提交数 | 5（+ 本报告提交） |
| 最终 HEAD | 本报告所在提交（未 push） |
| 变更规模 | 58 文件，+7393 / -27 |

## 3. B0–B16 状态

| 批次 | 状态 | 产物 |
| --- | --- | --- |
| B0 基线/分支/哈希 | 完成 | `00-*` |
| B1 M6.7.5 独立复核 | 完成 | `01-*`（3 份） |
| B2 Scheduler 数据模型 | 完成 | `02-*`（4 份） |
| B3 Scheduler persistence | 完成 | `03-*` + 2 测试文件 |
| B4 Scheduler 运行路径 | 完成 | `04-*`（3 份） |
| B5 API Gateway shadow | 完成 | `05-*` + 测试 |
| B6 API cache identity | 完成 | `06-*` + 测试 |
| B7 缓存统一策略 | 完成 | `07-*` + 测试 |
| B8 CLI typed result | 完成 | `08-*` + 2 测试文件 |
| B9 Artifact key/ledger | 完成 | `09-*` + 2 测试文件 |
| B10 Status registry | 完成 | `10-*` + 测试 |
| B11 性能基线 | 完成 | `11-*`（4 份） |
| B12 E2E/故障注入 | 完成 | `12-*` + 测试 |
| B13 安全/并发/恢复 | 完成 | `13-*` + 测试 |
| B14 文档/授权边界 | 完成 | `14-*`（2 份） |
| B15 全量回归/数据保护 | 完成 | `15-*`（3 份） |
| B16 独立复核/提交 | 完成 | 本报告 |

## 4. Scheduler persistence

- 表：`jobs` / `job_attempts` / `job_transitions` / `job_schema_meta`；
- 状态机：CREATED → SCHEDULED → RUNNING → SUCCEEDED / RETRY_WAIT / FAILED_FINAL；
  CANCELLED / EXPIRED 终态；
- 不变量：唯一幂等键、同 key 不同 payload 拒绝、事务原子 claim、attempt 单调、
  lease/heartbeat、stale RUNNING 恢复、终态保护、取消语义、schema/损坏 fail closed；
- 测试：`test_m676_scheduler_persistence.py`（26）+ `test_m676_scheduler_recovery.py`（11）；
- **限制**：只在 disposable SQLite；未接 APScheduler；未在任何现有库安装 schema。

## 5. Scheduler 任务接线矩阵

`04-scheduler-task-migration-matrix.csv` 覆盖 23 个入口：`collect_daily`、`collect_late*`、
`prefetch_members*`、`collect_auction`、`collect_kph_local`、`db_backup`、
`session_cleanup`、`close_alert`、`b1_intraday`、`_catch_up*`、`_backfill*`、
`_run_tail`、`_heal_derived`，逐项标注数据语义、补跑、重试、重复风险、是否写 artifact、
是否用缓存、外部副作用与接入优先级。生产调度**零修改**。

## 6. API shadow 覆盖率

- 盘点 156 个 endpoint_id 在运行时**全部可解析**；
- 50 个 `HISTORICAL_RAW_DISPLAY`、106 个 `CURRENT_SNAPSHOT_ONLY`；
- 运行时额外 4 个（`main.health/health_head/ready`、`market.sentiment_next_day_view`）
  不在盘点快照内，按 `UNKNOWN_UNVERIFIED` fail closed；
- 新增任何未登记路由会让 `test_runtime_routes_are_covered_and_drift_is_detected` 失败；
- 逐端点记录见 `05-api-shadow-route-coverage.csv`。

## 7. response / status / header 不变性

- `test_response_and_headers_unchanged_when_enabled`：三元组完全相等；
- `test_24_response_equality`：status + headers + body 相等；
- 中间件为纯 ASGI：先发出响应，再评估；异常全部隔离；
- 未调用 `require_read_allowed`，不存在强制拦截。

## 8. API cache 迁移

| 项 | 数量 |
| --- | --- |
| 缓存点盘点 | 20 |
| 已迁移 | 3（patterns track 家族、etf track、admin coverage） |
| 已合规无需迁移 | 1（pools track） |
| 未迁移 | 17（current snapshot + 已含日期/配置维度，见 `06-*`） |
| PIT 缓存 | 0（未启用） |

未迁移清单与理由逐条记录在 `06-api-cache-migration-inventory.csv`。

## 9. revision UNKNOWN 行为

- 展示缓存：允许以「数据集 fingerprint（最新数据日）」作为证据共享，
  **不冒充** data_revision；
- PIT：缺可信 revision / known_at / 价格域 / PIT 策略 → 拒绝（`CacheIdentityError` /
  `cache_policy` 拒绝）；
- 体检缓存：revision 缺失 → `_trap_key` 返回 None → 禁用跨请求缓存。

## 10. health cache 最终策略

- 统一由 `cache_policy.evaluate_cache_policy` 判定；
- 四个原始库**没有 data_revision 表**（只读验证），因此生产跨请求缓存仍关闭；
- 新 cache identity 未重新打开体检缓存；
- 请求内复用保留。

## 11. CLI

- 全量 125 个脚本 inventory（分类/写库/外呼/调度/opt-in/adapter 兼容）；
- allowlist 4 个只读审计 CLI：`check_api_contract`、`check_dist`、
  `verify_release_package`、`prod_readonly_audit`；
- 两个 backtest CLI 保持 `M675_EXIT_CODES`；
- 其余 119 个保持 legacy；
- 退出码 0/2/3/4/5/6；PowerShell / CMD 子进程传播通过。

## 12. Artifact KeyProvider

- 状态：ACTIVE / RETIRED / REVOKED；
- rotation 不重签旧产物；旧 key 可验证（可配置禁止）；revoked 拒绝；
- 未知 / 缺失 key_id fail closed；窗口外拒绝；
- secret 不出现在 `repr` / 错误消息；
- **未创建生产密钥，未接 secret store / KMS。**

## 13. Replay Ledger

- append-only（UPDATE/DELETE trigger 拒绝）；
- 链哈希 + head sequence/hash → 检测篡改、尾部回滚；
- 登记幂等；同 id 不同哈希冲突拒绝；
- `verify` 区分 `NOT_REGISTERED` / `ALREADY_ACCEPTED` / `HASH_MISMATCH`；
- 14 项攻击/恢复测试通过；
- **未接生产账本，未迁移历史 artifact。**

## 14. Status taxonomy

| 层 | 数量 |
| --- | --- |
| QUALITY | 15 |
| DECISION 键 → 分类 | 17 → 7 |
| FAILURE | 7 |
| ELIGIBILITY | 3 |
| JOB | 3 |

未知状态 `UnknownStatus`；UNKNOWN/PARTIAL/PIT_UNVERIFIED 永不 PASS；
授权→5、参数→2、完整性→6；`TAXONOMY_VERSION = m676-status-1`。

## 15. 性能基线

- 15 项基准 × 5 轮 × 100 次 = 每项 500 样本；
- 环境：Windows 11 / Python 3.13.13 / 14 核 / 31.4GB / SQLite 3.50.4；
- 6 项 `STABLE`，9 项 `INCONCLUSIVE`（计时噪声）；
- 不宣称任何提升百分比；未启用硬门槛。

## 16. E2E / 故障注入 / chaos

- `test_m676_end_to_end_runtime.py`：24 场景 + 全链路 synthetic，25 passed；
- `test_m676_runtime_security_chaos.py`：26 passed；
- 覆盖：RAW/current/PIT、缓存命中/失败、retry/crash/duplicate、CLI、tamper/replay、
  rotation/revocation、ledger unavailable、unknown status、timeout、cancel、
  concurrent、DB lock、sink failure、response equality。

## 17. 全量测试 / Ruff / mypy

| 项 | 结果 |
| --- | --- |
| M6.7.6 定向 | 204 passed |
| M6.7.1–M6.7.5 定向 | 409 passed |
| 全量 | **2631 passed, 4 skipped**（546.76s） |
| Ruff | **All checks passed** |
| mypy | **NOT_RUN**（未安装） |
| compileall | exit 0 |

## 18. 模型不变性

11 个模型/规则文件与 M6.7.4、M6.7.5 完全一致；2 个 backtest CLI 与 M6.7.4 不同
（M6.7.5 已记录的非公式改动），本轮对 13 个文件**零改动**。
详情：`15-model-invariance-matrix.csv`。

## 19. 四库与 staging

- 四库 before/after：`unchanged=true`；
- M6.4 staging：16/16 unchanged；
- 见 `00-protected-hashes-before.json` / `15-protected-hashes-after.json`。

## 20. 边界计数

| 项 | 计数 |
| --- | --- |
| 真实供应商请求 | 0 |
| 费用 | 0 |
| 生产连接 / 写入 | 0 |
| 现有研究库 migration | 0 |
| scheduler 生产 schema migration | 0 |
| data_revision 现有库安装 | 0 |
| 生产 HMAC key | 未创建 |
| 生产 replay ledger | 未连接 |
| push / PR / merge / Tag / deploy | 0 |

## 21. 本地提交

| 提交 | 内容 |
| --- | --- |
| `183361c` | `feat(m676): add durable scheduler context store`（B2–B4） |
| `ff055a2` | `feat(m676): wire historical API shadow and cache identity`（B5–B7） |
| `aaf963b` | `feat(m676): add artifact key provider and replay ledger`（B9） |
| `9415e30` | `feat(m676): unify status registry and CLI adapters`（B8、B10） |
| `9759e6c` | `test(m676): add runtime integration and recovery coverage`（B12、B13） |
| 本报告提交 | `docs(m676): record runtime operations and final acceptance`（B0/B1/B11/B14/B15/B16） |

未 amend / rebase / reset；未使用 `git add .` / `-A`；两个既有遗留文件未提交。

## 22. 未解决 P0/P1/P2

| 级别 | 项 |
| --- | --- |
| P0 | 无 |
| P1 | API 历史端点仍全部 RAW（无 PIT）；四个原始库无 data_revision；scheduler 未接生产；17 个展示缓存未迁移；CLI 仅 4 + 2 接入 |
| P2 | replay ledger/key provider 仅 disposable；性能 9 项噪声；多进程/多 worker 未压测；分类启发式有 3 个 unknown |

## 23. 需要用户明确批准

1. 审查本地提交（不 push）；
2. API Gateway 从 shadow 转 enforcement；
3. 任何公开 API response / status 变化；
4. scheduler 生产持久化 schema/migration；
5. 现有库安装 data_revision；
6. 生产 HMAC key management 与 replay ledger；
7. 全量 CLI 退出码变更；
8. 真实数据供应商调用与 G3/G9 许可；
9. push / PR / merge / Tag / deploy；
10. 解冻 Model A/B/A+B、申请 M7（本轮均未做）。

## 24. 独立复核 24 问

| # | 问题 | 结论 | 证据 |
| --- | --- | --- | --- |
| 1 | 新分支是否准确从 M6.7.5 最终 HEAD 创建 | 是 | `merge-base --is-ancestor 087d709 HEAD` = OK |
| 2 | 是否有并发执行者覆盖文件 | 无 | B0 无 python 进程；提交前后 status 仅预期文件 |
| 3 | Scheduler persistence 是否只在 disposable DB | 是 | 全部测试 `tmp_path`；无现有库连接 |
| 4 | retry 是否保留 original context / revision | 是 | `test_retry_preserves_original_context_fields` |
| 5 | 是否有重复 enqueue / claim race | 无（单结果） | `test_duplicate_enqueue_single_job`、两 worker claim |
| 6 | shadow 是否接入全部实际相关 endpoints | 是（156/156 + 4 fail closed） | 覆盖 CSV + drift 测试 |
| 7 | 能否证明 response/status/header 不变 | 能 | 三元组相等测试（B5/B12） |
| 8 | Gateway 是否仍无强制拦截 | 是 | 未调用 `require_read_allowed` |
| 9 | 现有 API cache 是否逐项迁移 | 部分（3 迁移 + 17 有理由） | `06-*` |
| 10 | UNKNOWN revision 是否禁用不安全缓存 | 是 | `cache_policy` + 测试 |
| 11 | 体检跨请求缓存是否仍关闭 | 是 | `_trap_key` 返回 None + 四库只读验证 |
| 12 | CLI opt-in 是否只改 allowlist | 是 | 4 个脚本 |
| 13 | 其余 CLI legacy 是否不变 | 是 | 119 个未改；子进程测试 |
| 14 | key rotation/revocation 是否有测试 | 有 | 11 项 key 测试 + chaos |
| 15 | ledger 是否 append-only、能否识别重放 | 是 | trigger + chain + replay 测试 |
| 16 | 是否错误宣称生产密钥治理完成 | 否 | 报告明确未创建 |
| 17 | 15 状态与 17 分类语义是否厘清 | 是 | `10-*` 分层 |
| 18 | 性能基线是否可复现 | 是 | 脚本 + 环境 JSON + CSV |
| 19 | API/Scheduler/Artifact 是否有 E2E | 有 | 24 场景 + 全链路 |
| 20 | 是否有真实供应商/费用/生产连接 | 0 | B15 计数 |
| 21 | 四库与 staging 哈希是否一致 | 是 | before/after |
| 22 | 是否改变模型公式或样本 | 否 | 11 文件 SAME |
| 23 | 是否有测试副作用/临时/未解释 dirty | 无 | 仅 2 个既有遗留；临时文件在系统 temp |
| 24 | 是否有未经授权行为变化 | 无 | 兼容矩阵 20 项 PASS |

## 25. 结论声明

**Scheduler disposable 通过 ≠ 生产调度已持久化；API shadow 接线 ≠ PIT 已实现；
cache identity 接线 ≠ 底层数据有 revision；CLI allowlist 通过 ≠ 125 个 CLI 全部迁移；
disposable HMAC key 通过 ≠ 生产密钥治理完成；disposable replay ledger 通过 ≠
生产防重放已部署；性能基线建立 ≠ 系统性能提升；synthetic fixture 通过 ≠ G3/G9 PASS。**
