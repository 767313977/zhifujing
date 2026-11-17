# M6.7.7 最终验收报告

- 状态：**M677_ENGINEERING_ACCEPTED_PENDING_EXTERNAL_AUTHORIZATION**
- 日期：2026-11-17
- 分支：`feat/trend-engine-m677-concurrency-coverage-performance-closure`
- 性质：并发可靠性、覆盖率闭环、性能基线收敛；未部署、未 push

## 1. M6.7.6 基线

| 项 | 完整 SHA |
| --- | --- |
| M6.7.6 最终 HEAD | `fff46c881c8b0409eecc4d9032a5b7dd56e9de7c` |
| M6.7.5 最终 HEAD | `087d7090d46305ea7e73dfe0663fee8cda0ed9ce` |
| M6.7.4 代码提交 | `ae9f7a8eb7ed4231192a1c3b8235b31a71e93b18` |

`git merge-base --is-ancestor 087d709 HEAD` = OK；新分支起点为 `fff46c8`。

## 2. 新分支、最终 HEAD、提交

- 分支：`feat/trend-engine-m677-concurrency-coverage-performance-closure`
- 最终 HEAD：本报告所在提交（未 push）
- 提交列表：见第 23 节

## 3. B0–B17 状态

| 批次 | 状态 |
| --- | --- |
| B0 基线/隔离/哈希 | 完成 |
| B1 M6.7.6 独立复核 | 完成 |
| B2 Scheduler 多进程 | 完成 |
| B3 Soak/容量 | 完成（10 分钟） |
| B4 Cache 24 点复审 | 完成 |
| B5 Cache 迁移闭环 | 完成 |
| B6 Route registry 160 闭环 | 完成 |
| B7 Shadow ASGI 加固 | 完成 |
| B8 性能噪声根因 | 完成 |
| B9 Harness v2/门槛提案 | 完成 |
| B10 Status/CLI unknown 闭环 | 完成 |
| B11 Ledger 并发恢复 | 完成 |
| B12 多进程 E2E | 完成 |
| B13 Chaos | 完成 |
| B14 质量门禁 | 完成（12/12） |
| B15 全量回归/数据保护 | 完成 |
| B16 独立复核/提交 | 完成 |
| B17 验收报告 | 本文件 |

## 4. Scheduler 多进程矩阵

2/4/8/16 worker × 100/1,000/10,000 jobs，共 44 次运行：

- duplicate claims = **0**
- lost jobs = **0**
- 100/1,000 各 5 次重复；10,000 因时间预算只做 1 次（已记录偏差）
- 吞吐随 worker 增加下降（SQLite 单写者），符合预期

## 5. Soak 与崩溃恢复

- 10 分钟 soak：11,686 jobs，claim p50 14.4ms / p95 23.6ms / p99 123.1ms；
  终态违规 0、重复结果 0、丢失任务 0；
- 崩溃恢复：claim 后崩溃 → RETRY_WAIT；未提交事务 → 回滚；
  DB 锁 → StoreBusy；备份恢复 lease/attempt 一致。

## 6. 24 个 API cache 点最终状态

| 状态 | 数量 |
| --- | --- |
| MIGRATED_IDENTITY | 9 |
| SHARED_CACHE_DISABLED | 2 |
| VERIFIED_NA | 13 |
| 合计 | 24 |

M6.7.6 的“20 个”实际 CSV 只有 19 行；本轮补出 5 个漏列 memo/cache，
以 24 点重新审计（详见第 7 节与 `04-*`）。

## 7. 17 个未迁移项逐项结论

- 本轮实际迁移 6 项：stock.news、anomaly.start、anomaly.map、auction.industry、
  patterns.trend、market.industry；
- 2 项 revision fail-closed：pools.track、stock.trap；
- 13 项 VERIFIED_NA：etf_flow×2、etf_track、etf_screen、stock_phase×2、
  research_screen、jobs×2、egress、settings、research_backtest、pools request memo；
- 每项均有源码/端点分类/测试证据，无“仅文字理由”。

## 8. fingerprint 与 data_revision 的区别

- fingerprint = `MAX(trade_date)` / 行数 / 最新 RPS/份额日；
- 能发现补行/换日，**不能发现同日同计数改写**；
- 不用于 PIT、正式报告、跨版本审计；
- PIT/共享缓存仍要求可信 `data_revision`，缺失即拒绝。

## 9. 静态/运行时 route parity

- 静态 AST：160；运行时：160；
- 差集：0 / 0；`UNKNOWN_UNVERIFIED`：0；
- `06-api-route-static-runtime-reconciliation.csv` 逐路由列出
  receiver/path/methods/classification/reason。

## 10. 4 个额外 route 归类

| 路由 | 归类 | reason |
| --- | --- | --- |
| main.health | current | OPERATIONAL_HEALTH |
| main.health_head | current | OPERATIONAL_HEALTH_HEAD |
| main.ready | current | OPERATIONAL_READINESS |
| market.sentiment_next_day_view | current | AUXILIARY_ROUTER_RECEIVER |

AST 漏计原因：旧扫描只覆盖 `api/*.py` 且只认 `router` 接收者。

## 11. Shadow ASGI streaming/error

- StreamingResponse 多 chunk 字节级一致；
- 响应前/后异常原样上抛；
- disconnect/慢响应不破坏响应；
- sink 慢/失败不阻塞 response.start；
- mounted sub-app、contextvars、并发 8 请求通过；
- 纯 ASGI 修正了旧 harness 的 receive 忙循环。

## 12. API response/status/header 不变

- `test_15_response_equality`：基线 vs shadow 开启，status/headers/body 全等；
- `test_no_extra_headers_added`；
- 未调用 `require_read_allowed`，无 enforcement。

## 13. 性能 15 项最终状态

- v2 harness 12 项：9 STABLE / 3 INCONCLUSIVE；
- INCONCLUSIVE：scheduler_cycle、scheduler_recovery_scan、ledger_verify；
- 亚微秒项虽 STABLE 但不进入门槛；
- 原始样本：12×5×200。

## 14. 9 个 INCONCLUSIVE 根因

- 5 项亚微秒（cache hit/miss/memo/invalidation、shadow 部分）；
- 1 项 JSON/计时噪声（CLI typed）；
- 2 项 HMAC 微秒级；
- 1 项 scheduler 3 事务 + fsync 尾延迟；
- 1 项 ledger fsync 抖动。
v2 通过独立进程 + median/MAD 将多数收敛为 STABLE，剩余 3 项保持 INCONCLUSIVE。

## 15. Status/CLI unknown 根因

- 3 个 unknown 均为 CLI 启发式规则缺口：
  `prod_readonly_audit.py`、`rescan_patterns.py`、`ifind_skill.py`；
- 已显式分类 + reason code + 测试；
- 状态 registry（15/17/7/3/3）本身无 unknown 值；未登记值仍 fail closed。

## 16. Artifact ledger 多进程/恢复

- 4 进程同 artifact → 1 条；
- 同 id 不同 hash → 1 胜 1 冲突；
- 30 条并发 sequence 1..30 连续；
- 未提交 append kill → 0 条；
- 中间篡改/尾部删除/旧快照 → 检出或明确限制；
- 信任根：本地 FS + 进程内 KeyProvider，无外部 anchor。

## 17. E2E / chaos

- `test_m677_multiprocess_e2e.py`：24 passed；
- `test_m677_runtime_chaos.py`：14 passed；
- 故障目录 18 项，1 项 N/A（无跨进程缓存后端）；
- `disposable_guard` 拒绝保护库/URI/symlink/hardlink/越界路径。

## 18. CI gates

`scripts/m677_quality_gates.py` → 12/12 PASS：
route parity、无未登记路由、无 unknown、shadow 默认关、无 enforcement、
模型文件不变、生产 scheduler 无 diff、CLI allowlist、key secret repr、
保护哈希基线、性能标注、无生产 ledger 路径。

## 19. 全量测试 / Ruff / mypy

| 项 | 结果 |
| --- | --- |
| M6.7.7 定向 | 115 passed |
| M6.7.1–M6.7.6 定向 | 613 passed |
| 全量 | **2746 passed, 4 skipped**（553.92s） |
| Ruff | All checks passed |
| mypy | NOT_RUN（未安装） |
| compileall | exit 0 |

## 20. 最终全量数字

`2746 passed, 4 skipped, 50 warnings in 553.92s`。
skip 与 M6.7.6 相同；新增 115 项本轮用例。
首次并行运行（与 soak 同时）出现 1 次 ledger 多进程瞬时失败，
单独与最终全量均通过，已记录在 `16-independent-review.md`。

## 21. 模型不变性与数据

- 13 个模型/规则文件与 `fff46c8` 完全一致；
- 四库 `unchanged=true`；M6.4 staging 16/16；
- 无供应商/费用/生产连接/migration/push。

## 22. 供应商/生产计数

| 项 | 计数 |
| --- | --- |
| 真实供应商请求 | 0 |
| 费用 | 0 |
| 生产连接/写入 | 0 |
| 现有库 migration | 0 |
| scheduler 生产 schema migration | 0 |
| data_revision 现有库安装 | 0 |
| 生产 HMAC key | 未创建 |
| 生产 replay ledger | 未连接 |
| push/PR/merge/Tag/deploy | 0 |

## 23. 本地提交

| 提交 | 内容 |
| --- | --- |
| `7c6189c` | scheduler 多进程/崩溃恢复/soak |
| `45bc2d5` | API cache 迁移闭环 |
| `8b9a960` | route registry 160 闭环 + shadow 加固 |
| `c50431f` | 性能 harness v2 + 门槛提案 |
| `ee275a4` | status/CLI unknown + ledger 并发 |
| `3b178a2` | 多进程 E2E + chaos |
| 本报告提交 | `docs(m677): record operational gates and final acceptance` |

未 amend/rebase/reset；未 push；两个既有遗留未提交。

## 24. 未解决 P0/P1/P2

| 级别 | 项 |
| --- | --- |
| P0 | 无 |
| P1 | fingerprint 对值级修订不敏感；生产 scheduler/ledger/key 未接入；跨进程共享缓存缺失 |
| P2 | 10,000 jobs 只 1 次重复；3 项性能仍 INCONCLUSIVE；stock_phase 历史展示语义未改；旧账本整体回滚需外部 anchor |

## 25. 需要用户批准

1. 审查本地提交（不 push）；
2. 生产 scheduler 持久化 schema/migration；
3. 生产 HMAC key/KMS 与 replay ledger；
4. 跨进程缓存后端（Redis 等）；
5. 现有库安装 data_revision；
6. 任何公开 API 行为变化或 Gateway enforcement；
7. 全量 CLI 退出码变更；
8. 真实供应商调用与 G3/G9 许可；
9. push/PR/merge/Tag/deploy、解冻模型、M7。

**限制：**
disposable 多进程通过 ≠ 生产调度可用；24 点审计 ≠ 全部迁移；
fingerprint 可复现 ≠ 有 data_revision；route parity ≠ PIT 化；
shadow ASGI 通过 ≠ enforcement；性能稳定 ≠ 性能提升；
synthetic E2E ≠ G3/G9 PASS；本地防回滚 ≠ 生产账本可信。
