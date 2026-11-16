# M6.7.4 B0：基线冻结、提交图核验与隔离

生成时间：2026-11-16（Asia/Shanghai）
执行分支：`feat/trend-engine-m674-research-pipeline-closure`

## 1. 仓库与提交图（现场解析，未使用记忆值）

```
git rev-parse --show-toplevel  -> C:/Users/76731/Documents/trae_projects/fupan
git branch --show-current      -> feat/trend-engine-m673-gate-coverage-and-data-quality（切换前）
git rev-parse HEAD             -> 3a1c10af3dea9a8a5077a4bf132a66ca6c9537a2
git status --short --branch    -> ## feat/trend-engine-m673-gate-coverage-and-data-quality
                                  M reports/s6/s62/migration-report.json
                                  ?? reports/trend_engine/m66/08-m66-branch-push-acceptance.md
```

| 角色 | 完整 SHA |
| --- | --- |
| M6.7.3 代码提交 | `c7c6b162c94612845960d93cd4dca8955c81a379` |
| M6.7.3 验收报告提交 / 最终 HEAD | `3a1c10af3dea9a8a5077a4bf132a66ca6c9537a2` |
| M6.7 冻结基线 | `7c5e570f163ce1c389b27fd3694a7b556ea989ec` |

父子关系：`3a1c10a` 的 parent 为 `c7c6b16`；`c7c6b16` 的 parent 为 `a38fe41`（M6.7.2 报告提交）。
当前分支同时包含代码提交与报告提交，工作区无 staged 文件，只有两个已知遗留：

1. `M reports/s6/s62/migration-report.json`（M6.6 起既有的测试副作用，按任务书 §1.2-15 保留，不清理、不提交）；
2. `?? reports/trend_engine/m66/08-m66-branch-push-acceptance.md`（M6.6 遗留未跟踪文件，保留，不提交）。

`git show --no-patch --format=fuller c7c6b16` 确认作者/提交者均为 `dsh <dsh@local>`，提交信息为 M6.7.3 的四条改造说明。

## 2. 分支创建

```
git switch -c feat/trend-engine-m674-research-pipeline-closure 3a1c10af3dea9a8a5077a4bf132a66ca6c9537a2
git rev-parse HEAD -> 3a1c10af3dea9a8a5077a4bf132a66ca6c9537a2
```

新分支从 M6.7.3 **最终验收报告提交**创建，未从 master/main、也未从更早基线创建。

## 3. worktree 隔离决策与偏差记录

`git worktree list --porcelain` 显示仓库已有两个与 S6.8 版本对比相关的临时 worktree
（`C:/Users/76731/AppData/Local/Temp/s6_8_versions/new`、`.../old`，均为 detached HEAD）。
M6.7.4 未新建 worktree，继续在主工作区执行，原因与 M6.7.1–M6.7.3 相同：

- `backend/data/*.db` 被 `.gitignore` 忽略，四个原始研究库共约 4.2GB，不在版本控制内；
- 新建 worktree 后 `history.db` / `b1_research.db` / `b2_final_snapshot.db` / `fupan.db` 缺失，
  会导致依赖真实研究库的全量测试出现**假失败**，反而降低证据可信度；
- 本轮所有写操作仅限一次性 disposable SQLite（`tmp_path` 或 `backend/data/m674_*`），
  对四个原始库只做 SHA256 与只读查询。

**偏差**：任务书 §2 要求「优先使用独立 worktree」。本轮记录该偏差并接受，替代隔离手段为：
分支独占（新分支 + 只暂存 m674 文件）、原始库哈希 before/after 双次核验、禁止写原始库的预检脚本。

无其他 TRAE 进程或执行者写入该目录的迹象（`git status` 在 B0 前后一致）。

## 4. 环境

| 项 | 值 |
| --- | --- |
| OS | Windows（PowerShell） |
| Python | `c:\Users\76731\Documents\trae_projects\fupan\.venv\Scripts\python.exe` |
| pytest | 加 `-p no:cacheprovider`，避免写 `.pytest_cache` 污染工作区 |
| 全量测试耗时基线 | 约 7.5 分钟（M6.7.3 实测），后台运行 + 等待完成 |
| M6.7.3 全量结果基线 | 2190 passed / 4 skipped（`tests/test_m673_*.py` 62 项） |

## 5. 保护对象哈希（before）

脚本：`scripts/m674_freeze_baseline.py --tag before`
输出：`reports/trend_engine/m674/00-protected-hashes-before.json`

```
{"tag":"before","head":"3a1c10af3dea9a8a5077a4bf132a66ca6c9537a2",
 "dbs_unchanged":true,"m64_unchanged":16,"m64_total":16}
```

| 对象 | SHA256（before） | 状态 |
| --- | --- | --- |
| `backend/data/b1_research.db` | `A93BC080EB9E366D08025C0A247E9AF525674A0294EC4D6012B7DBFD8941C56B` | 与 M6.7.3 基线一致 |
| `backend/data/history.db` | `9267652175594871B49456253BB0437CD5738F0D19257AB8CCA961BA5F921A6A` | 一致 |
| `backend/data/b2_final_snapshot.db` | `371512BC81F00A604788B02AF7D4BE9467C75F28CDFB984F0187DD81001520D3` | 一致 |
| `backend/data/fupan.db` | `B65D59A65AAEE286F65B91AEE70DF75FF9B34E83E6C266E69BE4C491996337EE` | 一致 |

M6.4 staging（`backend/data/m64_staging/batch_20261115T152701Z`）16/16 文件哈希与 M6.7.3 基线一致，
逐文件结果见 JSON 的 `m64_staging` 段。

## 6. 本轮写入边界声明

| 允许写入 | 严禁写入 |
| --- | --- |
| 本阶段新建的 disposable SQLite（`tmp_path` / `backend/data/m674_*`） | 四个原始研究库（含写 SQL、migration、VACUUM、REINDEX、ANALYZE、checkpoint） |
| `backend/app/services/trend_engine/*`、`backend/app/services/*` 内部实现 | 公开 API schema / endpoint / 响应头 / API version / 部署配置 |
| `tests/test_m674_*.py`、`scripts/m674_*.py`、`reports/trend_engine/m674/*` | M6.4 staging 及任何既有 staging 库安装 data_revision |

真实供应商调用、费用、生产连接、现有库 migration 在本阶段目标值均为 **0**。
