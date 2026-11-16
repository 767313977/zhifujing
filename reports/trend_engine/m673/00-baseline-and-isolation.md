# M6.7.3 B0：基线与隔离

- 日期：2026-11-16
- 仓库：`C:/Users/76731/Documents/trae_projects/fupan`
- 分支：`feat/trend-engine-m673-gate-coverage-and-data-quality`
- 创建自：`a38fe41b69723534bfd48684b4d0568dc61957a7`

## 1. 提交图

| 项 | 完整 SHA |
| --- | --- |
| M6.7 冻结基线 | `7c5e570f163ce1c389b27fd3694a7b556ea989ec` |
| M6.7.2 代码提交 | `1b0d1c9d492e36874f1162794b0d8ba423f4f2c6` |
| M6.7.2 报告提交（最终 HEAD） | `a38fe41b69723534bfd48684b4d0568dc61957a7` |

父子关系：`a38fe41 → 1b0d1c9 → 0e96cc3 → 5f343d8 → 7c5e570`，线性。

## 2. 工作区

```
 M reports/s6/s62/migration-report.json
?? reports/trend_engine/m66/08-m66-branch-push-acceptance.md
```

均为既有遗留，未清理、未提交。无 staged 文件。

## 3. 隔离偏差

任务书优先 worktree；与 M6.7.1/7.2 相同原因未采用：

1. `backend/data/*.db` 被 gitignore，worktree 无四个研究库（约 4.2 GB）与 M6.4 staging；
2. 无库会导致全量测试大量假失败；
3. 硬链接/共享会污染受保护库。

采用「新分支 + 写入边界 + 只读哈希」；全量测试副作用仍仅 `migration-report.json`（不提交）。

## 4. 保护对象（开始）

四库 `unchanged=true`；M6.4 staging **16/16**。证据：`00-protected-hashes-before.json`。

## 5. 写入边界

只写：`reports/trend_engine/m673/`、`scripts/m673_*.py`、`tests/test_m673_*.py`、`backend/app/services/trend_engine/`、必要的 Trend Engine 消费者、disposable 测试 DB（临时目录）。

不写：四个原始库、任何既有 staging、公开 API schema、生产配置、调度。
