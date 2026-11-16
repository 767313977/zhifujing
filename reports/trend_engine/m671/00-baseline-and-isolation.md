# M6.7.1 B0：基线与隔离

- 日期：2026-11-16
- 上游分支：`feat/trend-engine-m67-data-gap-closure`
- 上游冻结提交：`7c5e570f163ce1c389b27fd3694a7b556ea989ec`
- 上游父提交（M6.6）：`b310d630dcc13ea0fa46b197f4b67c28d27708d0`
- 工作分支：`feat/trend-engine-m671-production-data-path-hardening`（自 `7c5e570` 创建）
- 证据：`00-protected-hashes-before.json`

## 1. 现场核验

| 项 | 值 |
| --- | --- |
| 仓库根 | `C:/Users/76731/Documents/trae_projects/fupan` |
| 起始分支 | `feat/trend-engine-m67-data-gap-closure` |
| 起始 HEAD | `7c5e570f163ce1c389b27fd3694a7b556ea989ec` |
| origin | `git@github.com:767313977/zhifujing.git` |
| 工作区 | `M migration-report.json`、`?? m66/08-m66-branch-push-acceptance.md`（均为已知遗留） |
| 其他 worktree | 2 个历史临时 worktree（`%TEMP%\s6_8_versions\*`，detached，无关） |

## 2. 隔离方式与说明

任务书建议使用独立 worktree（`../fupan-m671`）。经评估**未采用**，原因：

1. `backend/data/*.db` 被 `.gitignore` 排除，worktree 中不存在四个研究库与 M6.4 staging；
2. 若在 worktree 运行全量测试，会因缺少库文件产生大量与代码无关的失败，或迫使复制 4.2 GB 数据库；
3. 若把 worktree 的 `backend/data` 指向主目录，测试写入会直接污染受保护库。

因此采用「主线新分支 + 严格写入边界」：分支自冻结提交创建，不触碰 `migration-report.json` 与 M6.6 推送报告，全量测试的既有副作用仅限该已知文件。

## 3. 保护对象（阶段开始）

| 库 | SHA256（前） |
| --- | --- |
| `b1_research.db` | `A93BC080…C1C56B` |
| `history.db` | `92676521…5F921A6A` |
| `b2_final_snapshot.db` | `371512BC…001520D3` |
| `fupan.db` | `B65D59A6…996337EE` |

M6.4 staging：**16/16** 一致（14 证据文件 + 2 个 SQLite 边车）。

## 4. 写入边界

只写：`reports/trend_engine/m671/`、`scripts/m671_*.py`、`tests/test_m671_*.py`、`backend/app/services/trend_engine/` 与相关消费者（必要改动）、`patterns.py`。

不写：四个原始库、M6.4/M6.5/M6.6 staging、生产配置、调度。

## 5. B0 门禁

| 门禁 | 结果 |
| --- | --- |
| 基线 SHA 与任务书一致 | 通过 |
| 新分支自冻结提交创建 | 通过 |
| 遗留文件未被处置 | 通过 |
| 四个库与 staging 哈希记录 | 通过 |
| 隔离方式与理由已记录 | 通过 |
