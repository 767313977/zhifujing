# M6.7.4 最终验收报告

- 状态：**M674_ENGINEERING_ACCEPTED_PENDING_REAL_DATA**
- 日期：2026-11-16
- 分支：`feat/trend-engine-m674-research-pipeline-closure`

## 1. M6.7.3 基线

| 项 | 完整 SHA |
| --- | --- |
| M6.7.3 代码提交 | `c7c6b162c94612845960d93cd4dca8955c81a379` |
| M6.7.3 验收报告提交（最终 HEAD） | `3a1c10af3dea9a8a5077a4bf132a66ca6c9537a2` |
| M6.7 冻结基线 | `7c5e570f163ce1c389b27fd3694a7b556ea989ec` |

## 2. 新分支与提交

| 项 | 值 |
| --- | --- |
| 分支 | 自 `3a1c10a` 创建 |
| 代码与 B0–B13 | `ae9f7a8`（63 文件，+5792/−82） |
| 最终 HEAD | 本报告所在提交（`git rev-parse HEAD`，未 push） |

未 amend/rebase/reset；未修改 M6.7 及以前提交。

## 3. B0–B14 状态

| 批次 | 状态 | 交付 |
| --- | --- | --- |
| B0 基线与隔离 | 完成 | `00-*` |
| B1 独立复核 | 完成 | `01-*`（3 份） |
| B2 服务级准入 | 完成 | `02-*` + 测试 |
| B3 artifact manifest | 完成 | `03-*` + schema + 测试 |
| B4 API/Scheduler 边界 | 完成 | `04-*` + 测试 |
| B5 42 缓存与 N/A | 完成 | `05-*` + 测试 |
| B6 量额全消费者 | 完成 | `06-*` + 测试 |
| B7 复权证据工厂 | 完成 | `07-*` + schema + 测试 |
| B8 data_revision 故障注入 | 完成 | `08-*`（报告/预检/SQL/runbook）+ 测试 |
| B9 Provider 协议 | 完成 | `09-*` + schema + 测试 |
| B10 可复现性 | 完成 | `10-*` + 测试 |
| B11 状态传播 | 完成 | `11-*` + 测试 |
| B12 安全/性能/回归 | 完成 | `12-*` |
| B13 文档 | 完成 | `13-*` |
| B14 独立验收与提交 | 完成 | 本报告 |

## 4. research_backtest 调用图与服务级守卫

- 12 个脚本直接 import；8 个调用 `run_signals`；API/scheduler 不 import。
- 矩阵：`02-research-callgraph.csv`。
- 守卫：`run_signals` 内部 `resolve_research_eligibility` **永远重算**；
  外部 eligibility 只做交叉核验；strict 不合格在读取行情前抛
  `NotBacktestEligible`；所有返回路径携带 `formal_report_allowed`。
- 绕过测试：伪造 eligible、过期（6h）、旧策略 `pit-0`、上下文不一致、
  未知模式、探索模式强制出正式报告——全部阻断（11 项测试）。

## 5. 入口矩阵

| 类别 | 入口 | 结论 |
| --- | --- | --- |
| 正式研究 | `run_signals(STRICT_PIT)` + 两个 CLI | 服务级 + CLI 双层守卫 |
| 探索研究 | `run_signals`（默认） | `formal_report_allowed=False` |
| 当前/历史展示 | 31 个 API 端点 | `DISPLAY_HISTORICAL`，不产正式研究 |
| 调度任务 | scheduler / scan_* / collect_* | `N/A_CURRENT_ONLY`，不 import 研究库 |

## 6. Artifact manifest 与正式报告门禁

- 契约：`03-artifact-manifest-schema.json`；
- 必填 18 字段；正式产物额外要求 price metadata/universe/coverage/PIT 版本、
  `quality_status=PASS`、`data_revision/db_identity/price_domain` 非 UNKNOWN；
- 缺字段 → `validate_manifest` 失败；`write_artifact(formal=True)` 抛错且不落盘；
- 绝对路径 → 拒绝；侧车签名防篡改；
- 旧报告不补造 manifest。
- 测试 10 项。

## 7. 42 个缓存逐项结果

| 处置 | 数量 |
| --- | --- |
| WIRED_IDENTITY | 6 |
| PARTIAL_WIRED（体检） | 1 |
| NOT_APPLICABLE | **15** |
| CONST_NOT_CACHE | **20** |

- M6.7.3 文本的 16/19 与其 CSV 不符；以本轮 15/20/6/1 为准。
- 8 个条目符号漂移已修正并记录真实符号/行号：
  `_cache / _cache_signature / _START_CACHE / _MAP_CACHE / _TREND_CACHE /
  _FUND_TYPES_CACHE / split_codes / _OVERSOLD_CACHE`。
- 15 个 N/A 全部有 AST 静态约束（不导入研究栈、不触碰价格域/量额/PIT）。
- 体检缓存：键含价格域/算法/PIT，无 revision，TTL 600s，仅 `api/stock.py`
  展示调用，`trap.base_check` 不被服务层使用；保持 DISPLAY_ONLY。

## 8. volume / amount 全消费者

- `volume_series` / `amount_series` / `volume_at` / `amount_at` / `quantity_status`；
- patterns 42 处直接读取全部改为 accessor；`_safe_mean` 严格遇 NaN；
- 真实 0 有效，missing 返回 None/NaN；mask 缺失 fail closed；
- 全量回归发现并修复 `scripts/backtest_trend_engine.slice_bars` 丢掩码/丢价格域；
- 矩阵：`06-volume-amount-consumer-closure.csv`；测试 14 项。

## 9. PriceBar / SignalBar 工厂

- 证据对象 + 工厂：`adjustment_evidence.py`；
- 缺方向/基准日/覆盖/known_at/身份/revision、synthetic、RAW、fixture → 拒绝；
- 执行价只取 raw；
- **仍无真实复权因子**，生产不会产出 VERIFIED 对象；未宣称 G9-PRICE PASS。
- 测试 13 项。

## 10. data_revision 故障注入

- 18 项场景全部通过（commit/rollback/savepoint/bulk 失败/并发/crash/
  migration 中断/部分触发器/WAL 备份/恢复/单调性/行损坏/行缺失/缓存键/只读/
  空事务/多 DML/commit 失败）；
- 加固 `status()`：缺行/损坏行 → `unverifiable`；
- 预检脚本拒绝四个原始库与 staging，只读、不创建文件；
- 安装/回滚 SQL 与 runbook 只生成，**未执行**；
- 未在任何现有研究库安装 data_revision。

## 11. Provider Adapter 与 FakeProvider

- `ProviderAdapter` Protocol + `FakeProvider`；
- 无网络导入；预算 0/超预算拒绝；purpose/dataset/storage 未授权拒绝；
- 覆盖期外 `CoverageError`；effective/known 分离；公告不得回填；
- supersedes 链与环检测；source identity 必填；
- fixture 永远 `FIXTURE`、`formal_report_allowed=False`。
- 测试 13 项。

## 12. 研究 replay 确定性

- `RunIdentity` + `build_run_manifest` + `result_hash` + `compare_runs`；
- 相同输入 hash 一致；params/revision/PIT/domain 变化可解释；
- 未固定 seed 拒绝确定性声明；旧报告只标记不补齐。
- 矩阵 `10-replay-matrix.csv`；测试 8 项。

## 13. 质量状态传播

- 17 个状态（含 AUTHORIZATION_REQUIRED / PARAMETER_ERROR）；
- 6 类故障分类 + 退出码（0/2/3/4/5/6）；
- 未登记状态按数据缺口处理，绝不 0；
- 诊断摘要不含路径/token；
- 矩阵 `11-status-propagation-matrix.csv`；测试 9 项。

## 14. 安全、性能与全量测试

| 项 | 结果 |
| --- | --- |
| 安全 | Provider 授权/预算、无网络、无密钥字面量、manifest 无路径、预检拒绝四库与 staging |
| 性能 | 守卫/manifest/cache/accessor 均在数量级上界内；**BASELINE_UNAVAILABLE**（无 M6.7.3 微基准） |
| M6.7.4 定向 | **125 passed** |
| 全量 | **2315 passed, 4 skipped**（428.27s） |
| Ruff | **All checks passed** |
| mypy | **NOT_RUN**（未安装） |

## 15. 保护对象哈希

- 四个原始库 before/after：`unchanged=true`；
- M6.4 staging：**16/16 unchanged**；
- 见 `00-protected-hashes-before.json` 与 `13-protected-hashes-after.json`。

## 16. 供应商/生产/migration 计数

| 项 | 次数 |
| --- | --- |
| 真实供应商请求 | 0 |
| 费用 | 0 |
| 生产数据库连接/写入 | 0 |
| 现有研究库 migration / data_revision 安装 | 0 |
| push / PR / merge / Tag / deploy | 0 |

## 17. 本地提交

| 提交 | 内容 |
| --- | --- |
| `ae9f7a8` | feat(m674) 代码 + B0–B13 报告（63 文件） |
| 本报告提交 | docs(m674) 最终验收报告 |

保留未处理遗留：`reports/s6/s62/migration-report.json`（M）、
`reports/trend_engine/m66/08-m66-branch-push-acceptance.md`（未跟踪），
均未清理、未提交。

## 18. 未解决 P0/P1/P2

| 级别 | 项 |
| --- | --- |
| P0 | 无 |
| P1 | 无真实复权因子（PriceBar/SignalBar 仅工厂）；无历史 ST/退市/停牌源；无历史 universe 数据；API 历史展示未接 PIT（公开 API 冻结，需单独提案） |
| P2 | 体检缓存无 revision；data_revision 未安装任何现有库；15 个 N/A 依赖结构约束而非运行时证明；退出码契约尚未回填既有 CLI |

## 19. 仍需用户批准

1. 审查 `ae9f7a8` 与本地提交（不 push）；
2. 授权历史状态源（ST/退市/停牌）与历史 universe 数据；
3. 授权可核验复权因子与公司行为明细（G9-PRICE 前置）；
4. 批准在隔离库（非四个原始库）安装 `data_revision` 并演练；
5. 批准是否收紧 API 历史日期参数（公开 API 兼容性变更，需单独评审）；
6. G3 / G9 继续冻结，Model A/B/A+B 不解冻，不申请 M7。

**disposable DB 通过 ≠ 现有库已安装 revision；FakeProvider ≠ 真实数据 Gate；
manifest 完整 ≠ 数据本身真实正确；守卫完成 ≠ G9-PIT/G3 PASS。**
