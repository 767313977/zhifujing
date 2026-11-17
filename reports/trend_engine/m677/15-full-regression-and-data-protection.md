# M6.7.7 B15：全量回归、模型不变性与数据保护

## 1. 测试顺序与结果

| 顺序 | 范围 | 结果 |
| --- | --- | --- |
| 1 | M6.7.7 新增定向（`-k m677`） | **115 passed** |
| 2–6 | M6.7.1–M6.7.6 定向（`-k "m676 or m675 ..."`） | **613 passed** |
| 7 | 全量 backend | **2746 passed, 4 skipped**（553.92s） |
| 8 | Ruff | **All checks passed** |
| 9 | mypy | **NOT_RUN**（未安装） |
| 10 | compileall | exit 0 |
| 11 | route parity | 160/160，0 unknown |
| 12 | multi-process tests | scheduler 10 + ledger 9 + E2E 24 通过 |
| 13 | PowerShell / CMD CLI | M6.7.6 B8 通过（本轮未改 CLI 行为） |
| 14 | feature flags default-off | 通过 |
| 15 | security gates | `14-ci-gate-matrix.csv` 12/12 PASS |

## 2. 全量测试

`2746 passed, 4 skipped, 50 warnings in 553.92s`。

skip 数量与 M6.7.6 相同（4），未扩大 skip；新增 115 项本轮用例。
第一次全量并行运行（同时跑 10 分钟 soak）时 1 项 ledger 多进程测试出现
`HEAD_HASH_MISMATCH` 瞬时失败；单独重跑与最终全量均通过（见 B16 复核记录）。

## 3. 模型不变性

`15-model-invariance-matrix.csv`：13 个模型/规则文件与 M6.7.6 基线
`fff46c8` **完全一致**（git blob 对比 + 工作区 LF 归一化）。

未改变 Model A/B/A+B 公式、参数、样本、交易规则或准入结论。

## 4. 数据保护

| 对象 | before | after | 结果 |
| --- | --- | --- | --- |
| b1_research.db | 记录 | 同 | unchanged |
| history.db | 记录 | 同 | unchanged |
| b2_final_snapshot.db | 记录 | 同 | unchanged |
| fupan.db | 记录 | 同 | unchanged |
| M6.4 staging | 16/16 | 16/16 | unchanged |

`00-protected-hashes-before.json` / `15-protected-hashes-after.json`：
`dbs_unchanged=true`、`m64_unchanged=16`。

## 5. 授权边界计数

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

## 6. 工作区

本轮新增/修改文件均在预期清单内；两个既有遗留未纳入提交。
