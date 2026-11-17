# M6.7.7 B0：基线、隔离与保护对象

- 日期：2026-11-17
- 执行分支：`feat/trend-engine-m677-concurrency-coverage-performance-closure`
- 起点：`fff46c881c8b0409eecc4d9032a5b7dd56e9de7c`（M6.7.6 最终验收报告提交）

## 1. Git 现场

| 项 | 值 |
| --- | --- |
| 仓库根 | `<repo>` |
| B0 开始时分支 | `feat/trend-engine-m676-runtime-integration-and-operational-closure` |
| M6.7.6 最终 HEAD | `fff46c881c8b0409eecc4d9032a5b7dd56e9de7c` |
| 新分支 | `feat/trend-engine-m677-concurrency-coverage-performance-closure` |
| 新分支 HEAD | `fff46c881c8b0409eecc4d9032a5b7dd56e9de7c` |
| `087d709` 祖先关系 | `ANCESTOR_OK` |
| `087d709..HEAD` 提交数 | 6 |

M6.7.6 线性提交（新→旧）：

```
fff46c8 docs(m676): add runtime operations and final acceptance
9759e6c test(m676): add runtime integration and recovery coverage
9415e30 feat(m676): unify status registry and CLI adapters
aaf963b feat(m676): add artifact key provider and replay ledger
ff055a2 feat(m676): wire historical API shadow and cache identity
183361c feat(m676): add durable scheduler context store
087d709 docs(m675): record final acceptance
```

目标分支 `feat/trend-engine-m677*` 在创建前不存在（未覆盖任何分支）。

## 2. 隔离方式与偏差

**偏差：继续使用主工作区 + 新分支，不建独立 worktree。**

理由与 M6.7.1–M6.7.6 一致：`backend/data/*.db` 被 gitignore，四库约 4.2GB；
新 worktree 缺库会让全量测试大量假失败。主工作区仅有两个无关遗留文件。
未 stash / clean / reset / checkout 覆盖。

worktree 清单：

```
worktree <repo>                     (主工作区，本轮使用)
worktree <temp>/s6_8_versions/new   HEAD a6e9dbd detached
worktree <temp>/s6_8_versions/old   HEAD 9838a06 detached
```

## 3. 既有 dirty / untracked（保留）

| 状态 | 路径 |
| --- | --- |
| `M` | `reports/s6/s62/migration-report.json` |
| `??` | `reports/trend_engine/m66/08-m66-branch-push-acceptance.md` |

不清理、不覆盖、不 stash、不纳入本轮提交。

## 4. 并发执行者

B0 时 `Get-CimInstance Win32_Process -Filter "Name='python.exe'"` 无运行实例；
`git status` 仅上述两个遗留。判定为本会话唯一写入者。

## 5. 保护对象

四个原始研究库（只读）：

| 名称 | 路径 |
| --- | --- |
| b1_research.db | `backend/data/b1_research.db` |
| history.db | `backend/data/history.db` |
| b2_final_snapshot.db | `backend/data/b2_final_snapshot.db` |
| fupan.db | `backend/data/fupan.db` |

M6.4 staging：`backend/data/m64_staging/batch_20261115T152701Z`，16 个文件。

## 6. before SHA256

```
.venv\Scripts\python.exe scripts\m677_freeze_baseline.py --tag before
{"tag":"before","head":"fff46c881c8b0409eecc4d9032a5b7dd56e9de7c",
 "dbs_unchanged":true,"m64_unchanged":16,"m64_total":16,
 "file":"00-protected-hashes-before.json"}
```

明细见 `00-protected-hashes-before.json`。

## 7. 测试数据隔离

- 全量测试由 `tests/conftest.py` 把 `DB_PATH` 指向进程级临时库；
- 本轮所有新增 disposable DB 使用 `tmp_path` 或系统临时目录；
- 禁止任何测试读取/写入 `backend/data`（B13 增加 path allowlist/denylist 校验）；
- 四库只允许只读 URI（`mode=ro`）与 SHA256。

## 8. 授权边界

| 项 | 计数 |
| --- | --- |
| 真实供应商请求 | 0 |
| 费用 | 0 |
| 生产连接 / 写入 | 0 |
| 现有库 migration | 0 |
| push / PR / merge / Tag / deploy | 0 |

## 9. 下一批

B1：M6.7.6 claims-vs-source 独立复核。
