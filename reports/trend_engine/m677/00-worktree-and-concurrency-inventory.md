# M6.7.7 B0：worktree 与并发执行者盘点

## 1. worktree

| 路径 | HEAD | 分支 | 本轮操作 |
| --- | --- | --- | --- |
| `<repo>` | `fff46c8` | `feat/trend-engine-m677-...` | 使用 |
| `<temp>/s6_8_versions/new` | `a6e9dbd` | detached | 不触碰 |
| `<temp>/s6_8_versions/old` | `9838a06` | detached | 不触碰 |

## 2. 进程

- `python.exe` 实例：0（B0 时刻）；
- pytest / 调度器 / 采集进程：未运行；
- 无第二执行者迹象。

## 3. 分支

- 新分支创建前 `git branch --list "feat/trend-engine-m677*"` 为空；
- 新分支从 `fff46c8` 创建，HEAD 未偏移。

## 4. 文件写入归属

| 类别 | 归属 |
| --- | --- |
| `backend/app/services/trend_engine/*` | 本轮新增 |
| `backend/app/api/*` | 本轮只增测试/registry，不改响应 |
| `tests/test_m677_*` | 本轮新增 |
| `reports/trend_engine/m677/*` | 本轮新增 |
| `scripts/m677_*` | 本轮新增 |
| 两个既有遗留 | 非本轮，保留 |

## 5. 结论

隔离满足要求；继续 B1。
