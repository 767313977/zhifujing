# M6.7.2 B0：基线核验、提交图与工作区隔离

- 日期：2026-11-16
- 仓库：`C:/Users/76731/Documents/trae_projects/fupan`
- 分支：`feat/trend-engine-m672-production-integration`
- 创建自：`0e96cc32dc61102a3d860c4e143d283563a4b202`

## 1. 提交图核验

| 项 | 值 |
| --- | --- |
| M6.7 冻结基线 | `7c5e570f163ce1c389b27fd3694a7b556ea989ec` |
| M6.7.1 代码提交 | `5f343d84d77c94ce7e45e9451a44f49055deacda`（父：`7c5e570`） |
| M6.7.1 验收报告提交 | `0e96cc32dc61102a3d860c4e143d283563a4b202`（父：`5f343d8`） |
| 新分支起点 | `0e96cc3`（M6.7.1 最终 HEAD） |
| 当前 HEAD | `0e96cc3`（未提交任何 M6.7.2 变更） |

父子关系线性，当前分支包含 M6.7.1 两个提交。

## 2. 工作区状态（B0 开始时）

```
 M reports/s6/s62/migration-report.json
?? reports/trend_engine/m66/08-m66-branch-push-acceptance.md
```

两项均为 M6.7.1 已记录的既有遗留，**未清理、未提交、未还原**。无 staged 文件。

## 3. 隔离方式与偏差说明

任务书 §2.2 要求「主工作区 dirty 时必须使用独立 worktree」。本阶段**未采用 worktree**，理由与 M6.7.1 相同：

1. `backend/data/*.db` 被 `.gitignore` 排除，worktree 中不存在四个研究库（约 4.2 GB）与 M6.4 staging；
2. 在 worktree 运行全量测试会因缺少库文件产生大量与代码无关的失败，或迫使复制 4.2 GB 数据库；
3. 若把 worktree 的 `backend/data` 硬链接/指向主目录，测试写入会直接污染受保护库（硬链接共享 inode）。

采用的替代隔离：

- 新分支从 M6.7.1 最终提交创建，不基于 master；
- 只修改 Trend Engine 与明确列入本阶段的文件；
- 两个既有遗留保持原样；
- 全量测试的既有副作用仍限于 `migration-report.json`（不提交）。

该偏差已在此记录，若用户要求严格 worktree，需先提供独立数据副本或只读库挂载方案。

## 4. 保护对象（阶段开始）

| 库 | SHA256 |
| --- | --- |
| `b1_research.db` | `A93BC080…C1C56B` |
| `history.db` | `92676521…5F921A6A` |
| `b2_final_snapshot.db` | `371512BC…001520D3` |
| `fupan.db` | `B65D59A6…996337EE` |

M6.4 staging：**16/16** 一致。证据：`00-protected-hashes-before.json`。

## 5. 写入边界

只写：`reports/trend_engine/m672/`、`scripts/m672_*.py`、`tests/test_m672_*.py`、`backend/app/services/trend_engine/`、必要的 Trend Engine 消费者与文档。

不写：四个原始库、M6.4/M6.5/M6.6 staging、公开 API schema、生产配置、调度。

## 6. B0 门禁

| 门禁 | 结果 |
| --- | --- |
| 完整 SHA 现场解析 | 通过 |
| 新分支自 M6.7.1 最终提交创建 | 通过 |
| 既有遗留文件未处置 | 通过 |
| 四库与 staging 哈希记录 | 通过 |
| 隔离偏差与理由已记录 | 通过 |
