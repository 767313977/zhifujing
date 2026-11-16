# M6.7.5 B0：基线、分支与隔离工作区

生成时间：2026-11-16（Asia/Shanghai）
新分支：`feat/trend-engine-m675-api-history-boundary-and-release-readiness`

## 1. 现场 Git 解析

```
git rev-parse --show-toplevel -> C:/Users/76731/Documents/trae_projects/fupan
git branch --show-current     -> feat/trend-engine-m674-research-pipeline-closure（切换前）
git rev-parse HEAD            -> 10b5f9d65272eb2502028063a58c763d57f0e944
git status --short --branch   -> ## feat/trend-engine-m674-research-pipeline-closure
                                 M reports/s6/s62/migration-report.json
                                 ?? reports/trend_engine/m66/08-m66-branch-push-acceptance.md
```

| 角色 | 完整 SHA |
| --- | --- |
| M6.7.4 代码提交 | `ae9f7a8eb7ed4231192a1c3b8235b31a71e93b18` |
| M6.7.4 验收报告提交 / 最终 HEAD | `10b5f9d65272eb2502028063a58c763d57f0e944` |
| M6.7 冻结基线 | `7c5e570f163ce1c389b27fd3694a7b556ea989ec` |

验证：`git show --stat 10b5f9d` 显示该提交只新增
`reports/trend_engine/m674/14-m674-final-acceptance.md`（197 行），
确认验收报告确实位于该提交。

## 2. 分支创建

```
git switch -c feat/trend-engine-m675-api-history-boundary-and-release-readiness 10b5f9d65272eb2502028063a58c763d57f0e944
git rev-parse HEAD -> 10b5f9d65272eb2502028063a58c763d57f0e944
```

新分支从 M6.7.4 **最终验收报告提交**创建，未从更早基线或 master 创建。

## 3. 工作区与遗留

- `M reports/s6/s62/migration-report.json`：M6.6 起既有测试副作用，保留、不清理、不提交；
- `?? reports/trend_engine/m66/08-m66-branch-push-acceptance.md`：M6.6 遗留未跟踪，保留；
- 无 staged 文件；无其他未解释 dirty 文件；
- 未发现其他执行者并发写入的迹象（B0 前后 `git status` 一致）。

## 4. worktree 决策与偏差

`git worktree list --porcelain` 仅有两个 S6.8 临时对比 worktree
（`C:/Users/76731/AppData/Local/Temp/s6_8_versions/{new,old}`，detached），
与本轮无关。

本轮继续在**主工作区**执行，不新建 worktree，原因同 M6.7.1–M6.7.4：

- `backend/data/*.db` 被 gitignore，四个原始库约 4.2GB，worktree 中缺失；
- 缺失研究库会让依赖真实数据的全量测试产生假失败；
- 本轮写操作仅限 disposable SQLite（`tmp_path` / `backend/data/m675_*`）。

**偏差记录**：未使用独立 worktree；替代隔离手段为独立分支 + 只暂存 m675 文件 +
原始库 before/after 双次 SHA256 + 写入路径预检。

## 5. 环境

| 项 | 值 |
| --- | --- |
| OS | Windows PowerShell |
| Python | `.venv\Scripts\python.exe` |
| pytest | `-p no:cacheprovider` |
| M6.7.4 全量基线 | 2315 passed / 4 skipped（约 428s） |
| M6.7.4 Ruff | All checks passed |
| mypy | NOT_RUN（未安装） |

## 6. 保护对象哈希（before）

脚本：`scripts/m675_freeze_baseline.py --tag before`
输出：`reports/trend_engine/m675/00-protected-hashes-before.json`

```
{"tag":"before","head":"10b5f9d65272eb2502028063a58c763d57f0e944",
 "dbs_unchanged":true,"m64_unchanged":16,"m64_total":16}
```

| 对象 | SHA256（before） |
| --- | --- |
| `backend/data/b1_research.db` | `A93BC080EB9E366D08025C0A247E9AF525674A0294EC4D6012B7DBFD8941C56B` |
| `backend/data/history.db` | `9267652175594871B49456253BB0437CD5738F0D19257AB8CCA961BA5F921A6A` |
| `backend/data/b2_final_snapshot.db` | `371512BC81F00A604788B02AF7D4BE9467C75F28CDFB984F0187DD81001520D3` |
| `backend/data/fupan.db` | `B65D59A65AAEE286F65B91AEE70DF75FF9B34E83E6C266E69BE4C491996337EE` |

M6.4 staging 16/16 文件与 M6.7.4 基线一致，逐文件见 JSON。

## 7. 本轮写入边界

| 允许 | 严禁 |
| --- | --- |
| 内部 service / schema / 测试 / 离线文档 / disposable DB | 四个原始库任何写操作、migration、VACUUM/REINDEX/ANALYZE/checkpoint |
| 内部 shadow diagnostics / feature-flagged 校验 | 公开 API 响应结构、字段语义、endpoint、HTTP status 变更 |
| 生成 SQL / 审批材料（不执行） | 任何现有研究库或 staging 安装 data_revision |
| 本地 commit | push / PR / merge / Tag / deploy / 真实供应商调用 |

真实供应商请求、费用、生产连接/写入、现有库 migration 目标值均为 **0**。
