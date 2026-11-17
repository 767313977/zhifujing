# M6.7.6 B15：全量回归、模型不变性与数据保护

## 1. 测试执行顺序与结果

| 顺序 | 范围 | 结果 |
| --- | --- | --- |
| 1 | M6.7.6 新增定向（12 个文件） | **204 passed** |
| 2 | M6.7.5 定向（`-k m675`） | 通过（与 3–6 合并执行） |
| 3 | M6.7.4 定向 | 通过 |
| 4 | M6.7.3 定向 | 通过 |
| 5 | M6.7.2 定向 | 通过 |
| 6 | M6.7.1 定向 | 通过 |
| 2–6 合计 | `-k "m675 or m674 or m673 or m672 or m671"` | **409 passed** |
| 7 | M6.x 全部 / backend 全量 | **2631 passed, 4 skipped**（546.76s） |
| 8 | Ruff | **All checks passed** |
| 9 | mypy | **NOT_RUN**（未安装，未擅自安装） |
| 10 | compile/import check | `python -m compileall -q backend/app scripts tests` → exit 0 |
| 11 | feature flags default-off | `test_all_feature_flags_default_off` 通过 |
| 12 | Windows PowerShell / CMD 子进程 | B8 测试通过 |

全量测试较 M6.7.5 的 2427 passed 增加 **204**，正好等于本轮新增用例数；
skip 仍为 4，未扩大 skip。

## 2. 一处被取代的旧断言（透明记录）

`tests/test_m675_api_endpoint_shadow_validation.py::test_api_layer_does_not_import_gateway_yet`
断言“API 层不得引用 Gateway”。M6.7.6 B5 的接线目标与该断言直接冲突。
处理方式：改写为**更严格的 shadow-only 守卫**：

- 除 `shadow_gateway.py` 外，任何 `backend/app/api/*.py` 不得引用 gateway / context；
- `shadow_gateway.py` 不得调用 `require_read_allowed`（不得拦截请求）；
- 必须包含 `api_gateway_shadow_enabled` 与 `response_changed`。

未删除测试、未扩大 skip、未吞异常。

## 3. 模型不变性

`15-model-invariance-matrix.csv`：

| 结果 | 数量 | 文件 |
| --- | --- | --- |
| 与 M6.7.4 / M6.7.5 完全一致 | 11 | patterns.py(service)、limit_rules、research_backtest、breakout_model、continuation_model、config、indicators、trade_sim、risk_engine、scoring、market_regime |
| 与 M6.7.4 不同、与 M6.7.5 一致 | 2 | `backtest_trend_engine.py`、`backtest_patterns.py`（M6.7.5 已记录的非公式改动） |

本轮对这 13 个文件**零改动**（working tree 与 `087d709` blob 一致）。
未改变 Model A/B/A+B 公式、参数、样本、交易规则或准入结论。

## 4. 数据保护

| 对象 | before | after | 结果 |
| --- | --- | --- | --- |
| `b1_research.db` | 哈希记录 | 同 | unchanged |
| `history.db` | 哈希记录 | 同 | unchanged |
| `b2_final_snapshot.db` | 哈希记录 | 同 | unchanged |
| `fupan.db` | 哈希记录 | 同 | unchanged |
| M6.4 staging | 16/16 | 16/16 | unchanged |

文件：`00-protected-hashes-before.json` / `15-protected-hashes-after.json`
（`dbs_unchanged=true`，`m64_unchanged=16`）。

## 5. 授权边界计数

| 项 | 计数 |
| --- | --- |
| 真实供应商请求 | 0 |
| 费用 | 0 |
| 生产连接 / 写入 | 0 |
| 现有研究库 migration | 0 |
| scheduler 生产 schema migration | 0 |
| data_revision 现有库安装 | 0 |
| 生产 HMAC key | 未创建 |
| 生产 replay ledger | 未连接 |
| push / PR / merge / Tag / deploy | 0 |
| `git add .` / `-A` | 0 |

## 6. 工作区状态

本轮修改/新增文件均在预期清单内；两个既有遗留
（`reports/s6/s62/migration-report.json`、`reports/trend_engine/m66/08-m66-branch-push-acceptance.md`）
保持原状、未纳入提交。

临时基准/哈希脚本的中间产物只落在系统临时目录；仓库内只保留
`scripts/m676_freeze_baseline.py` 与 `scripts/m676_performance_baseline.py`。
