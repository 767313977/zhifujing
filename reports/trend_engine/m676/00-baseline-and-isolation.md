# M6.7.6 B0：基线、隔离与保护对象核验

- 日期：2026-11-17
- 执行分支：`feat/trend-engine-m676-runtime-integration-and-operational-closure`
- 新分支起点：`087d7090d46305ea7e73dfe0663fee8cda0ed9ce`

## 1. 仓库现场

| 命令 | 结果 |
| --- | --- |
| `git rev-parse --show-toplevel` | `<repo>`（本仓库根） |
| `git branch --show-current`（B0 开始时） | `feat/trend-engine-m675-api-history-boundary-and-release-readiness` |
| `git rev-parse HEAD`（B0 开始时） | `087d7090d46305ea7e73dfe0663fee8cda0ed9ce` |
| `git status --short --branch` | 2 个既有遗留（见第 4 节） |

`git show --no-patch --format=fuller 087d709`：

```
087d7090d46305ea7e73dfe0663fee8cda0ed9ce
docs(m675): record final acceptance
Mon Nov 16 21:32:47 2026 +0800
```

`git show --stat --oneline 087d709` 只改动
`reports/trend_engine/m675/20-m675-final-acceptance.md`（203 行），
确认该提交就是 M6.7.5 最终验收报告提交。

## 2. M6.7.5 五个提交线性关系

`git log --oneline 10b5f9d..087d709`（新→旧）：

```
087d709 docs(m675): record final acceptance
1c912d3 docs(m675): add authorization and operations runbooks
1af3c40 test(m675): add API security and recovery coverage
c503ae3 feat(m675): harden cache revision, scheduler and CLI exit contracts
5780adb feat(m675): add historical API query policy and gateway
```

`git merge-base --is-ancestor 10b5f9d 087d709` → `ANCESTOR_OK`，
`10b5f9d65272eb2502028063a58c763d57f0e944`（M6.7.4 报告提交）是线性祖先。

| 提交 | 完整 SHA（短） | 内容 |
| --- | --- | --- |
| 5780adb | `5780adb` 历史 API 策略与 Gateway | B0–B6 |
| c503ae3 | `c503ae3` 缓存 revision / Scheduler / CLI 退出码 | B7–B11、B15 |
| 1af3c40 | `1af3c40` API 安全与恢复测试 | B12、B16、B17 |
| 1c912d3 | `1c912d3` 授权与运维文档 | B13、B14、B18、B19 |
| 087d709 | `087d7090d46305ea7e73dfe0663fee8cda0ed9ce` | B20 最终验收 |

## 3. 新分支创建

```
git switch -c feat/trend-engine-m676-runtime-integration-and-operational-closure
git rev-parse --abbrev-ref HEAD   # feat/trend-engine-m676-...
git rev-parse HEAD               # 087d7090d46305ea7e73dfe0663fee8cda0ed9ce
```

创建前 `git branch --list "feat/trend-engine-m676*"` 为空，不存在目标分支，
未覆盖任何既有分支。新分支 HEAD 与 M6.7.5 最终 HEAD 相同（无提交偏移）。

## 4. 既有 dirty / untracked（保留，不清理、不提交）

| 状态 | 路径 |
| --- | --- |
| `M` | `reports/s6/s62/migration-report.json` |
| `??` | `reports/trend_engine/m66/08-m66-branch-push-acceptance.md` |

本轮开始后新增（本轮产物）：`reports/trend_engine/m676/`、`scripts/m676_freeze_baseline.py`。
未执行 stash / clean / reset / checkout 覆盖。

## 5. 隔离方式与偏差说明

**偏差：未使用独立 git worktree，沿用 M6.7.1–M6.7.5 的主工作区 + 新分支方式。**

理由（可复核）：

1. `backend/data/*.db` 被 `.gitignore` 排除，四个研究库共约 4.2 GB；
2. 新 worktree 检出后不会带这些库，全量测试（`tests/` 与 backend）会出现
   大量与模型无关的假失败，从而掩盖真实回归；
3. 主工作区当前仅有两个与本轮无关的遗留文件，无第三个执行者。

隔离保障：

- 新分支从 M6.7.5 最终 HEAD 创建，未修改 M6.7.5 提交；
- 不 stash / clean / reset / checkout 覆盖；
- 所有新增数据库均为 disposable（临时目录 + `tmp_path`），不指向 `backend/data`；
- 保护对象只做只读 SHA256。

现有其他 worktree（与本轮无关，未触碰）：

```
worktree <repo>                                         (主工作区，本轮使用)
worktree <temp>/s6_8_versions/new  HEAD a6e9dbd detached
worktree <temp>/s6_8_versions/old  HEAD 9838a06 detached
```

## 6. 并发执行者检查

`Get-Process python` 在 B0 时刻无运行实例；`git status` 无第三方新增/修改文件；
本会话为唯一写入者。若后续发现保护对象 SHA 变化或未知文件出现，按任务书 §4 停止对应写操作。

## 7. 保护对象路径

四个原始研究库（只读，禁止任何写/migration/VACUUM/REINDEX/ANALYZE/checkpoint）：

| 名称 | 路径 | 大小 |
| --- | --- | --- |
| b1_research.db | `backend/data/b1_research.db` | 1,441,378,304 |
| history.db | `backend/data/history.db` | 869,801,984 |
| b2_final_snapshot.db | `backend/data/b2_final_snapshot.db` | 1,441,378,304 |
| fupan.db | `backend/data/fupan.db` | 513,519,616 |

M6.4 staging：`backend/data/m64_staging/batch_20261115T152701Z`，**16 个文件**：

```
g1_index_rows.json
g2_sector_rows.json
g9_events.json
g9_factor_cross_exdate.json
g9_factor_rows.json
g9_sample_validation.json
index_000001SH_20260925_20261009.json
m64_ifind_staging.db
m64_ifind_staging.db-shm
m64_ifind_staging.db-wal
probe_ledger.json
sample_call_ledger.json
sector_daily_staging.csv
stock_events_600519_2025.json
stock_history_600519_20250701_20250720.json
tools_list.json
```

## 8. before SHA256

脚本：`scripts/m676_freeze_baseline.py`（复制自 `scripts/m675_freeze_baseline.py`，
只读计算，期望值取自 `reports/trend_engine/m675/00-protected-hashes-before.json`）。

命令与结果：

```
.venv\Scripts\python.exe scripts\m676_freeze_baseline.py --tag before
{"tag":"before","head":"087d7090d46305ea7e73dfe0663fee8cda0ed9ce",
 "dbs_unchanged":true,"m64_unchanged":16,"m64_total":16,
 "file":"00-protected-hashes-before.json"}
```

- 四库：`dbs_unchanged = true`（与 M6.7.5 记录一致）；
- M6.4 staging：16/16 unchanged。

明细见 `00-protected-hashes-before.json`。

## 9. 授权边界确认（B0）

| 项 | 计数 |
| --- | --- |
| 真实供应商请求 | 0 |
| 费用 | 0 |
| 生产连接 / 写入 | 0 |
| 现有库 migration | 0 |
| push / PR / merge / Tag / deploy | 0 |

## 10. 下一批次入口

B1：独立复核 M6.7.5 源码，产出 `01-m675-independent-source-review.md`、
`01-m675-claims-vs-source.csv`、`01-m676-risk-register.csv`。
