# M6.7.3 最终验收报告

- 状态：**M673_ENGINEERING_ACCEPTED_PENDING_REAL_DATA**
- 日期：2026-11-16

## 1. M6.7.2 基线

| 项 | 完整 SHA |
| --- | --- |
| M6.7.2 代码提交 | `1b0d1c9d492e36874f1162794b0d8ba423f4f2c6` |
| M6.7.2 报告提交（最终 HEAD） | `a38fe41b69723534bfd48684b4d0568dc61957a7` |
| M6.7 冻结基线 | `7c5e570f163ce1c389b27fd3694a7b556ea989ec` |

## 2. 新分支与最终 HEAD

| 项 | 值 |
| --- | --- |
| 分支 | `feat/trend-engine-m673-gate-coverage-and-data-quality`（自 `a38fe41` 创建） |
| 代码与 B0–B10 报告提交 | `c7c6b16` |
| 最终 HEAD | 本报告所在提交（`git rev-parse HEAD`，未 push） |

## 3. B0–B11 状态

| 批次 | 状态 |
| --- | --- |
| B0 基线与隔离 | 完成 |
| B1 M6.7.2 独立复核 | 完成（发现 4 处切片丢元数据，已修） |
| B2 PIT/Universe 全入口守卫 | 完成（2 个正式 CLI + 25 条入口矩阵） |
| B3 42 条缓存复审 | 完成（6 + 1 + 16 + 19） |
| B4 量额缺失语义 | 完成（掩码 + 入口拒绝 + 测试） |
| B5 价格域对象边界 | 完成（11 项不变量） |
| B6 data_revision disposable 预演 | 完成（10 项实验） |
| B7 API Phase 1/2 提案 | 完成（未实施） |
| B8 质量状态传播 | 完成（状态字典 + 矩阵） |
| B9 端到端与回归 | 完成（全量 2190 passed） |
| B10 文档 | 完成 |
| B11 验收与提交 | 完成（本地，未 push） |

## 4. 正式研究入口与守卫位置

| 入口 | 守卫 |
| --- | --- |
| `scripts/backtest_patterns.py` | `evaluate_backtest_eligibility` + `require_backtest_eligible` |
| `scripts/backtest_trend_engine.py` | 同上；写 `m6_research_eligibility.json` |
| `services/research_backtest.py` | LIBRARY（由调用方守卫，不产出正式报告） |
| API 当前页 / 调度任务 | `N/A_CURRENT_ONLY` |
| 历史脚本（backtest_*、forward_*、factor_ic、m62/m63） | `EXPLORATORY_ONLY` |

完整矩阵：[02-research-entrypoint-inventory.csv](02-research-entrypoint-inventory.csv)。

## 5. 绕过路径测试

- `test_formal_entries_call_unified_guard` / `test_guard_is_not_only_cli_layer`；
- `test_guard_blocks_strict_without_history_source`；
- `test_inventory_marks_every_entry`；
- `test_library_entry_has_no_formal_output`。

## 6. 42 条缓存与 16 个 N/A

| 处置 | 数量 |
| --- | --- |
| WIRED_IDENTITY | 6 |
| PARTIAL_WIRED（体检） | 1 |
| NOT_APPLICABLE | 16 |
| CONST_NOT_CACHE | 19 |

16 个 N/A 的 AST 证据（不导入 Bars/价格域）见 [03-cache-na-disposition.md](03-cache-na-disposition.md)；
体检缓存结论：价格域+算法已入键，**无 revision**，10 分钟 TTL，仅展示/诊断。

## 7. volume/amount 缺失值修复矩阵

- 入口：`None/NaN/inf/负` 拒绝或标记；
- `Bars.volume_missing/amount_missing` 显式掩码；
- 切片保留掩码；
- `trade_sim.amount_ratio` 缺失返回 `None`；
- 回测矩阵不再把 NaN pct 变 0。
矩阵：[04-volume-amount-callsite-matrix.csv](04-volume-amount-callsite-matrix.csv)。

## 8. 价格域对象边界与不变量

矩阵见 [05-price-domain-object-boundaries.md](05-price-domain-object-boundaries.md)；
12 条不变量见 [05-price-transform-invariants.csv](05-price-transform-invariants.csv)。
`PriceBar/SignalBar` 仍未构造，等待真实复权因子。

## 9. data_revision disposable DB

- 安装/DML/rollback/幂等/只读/备份恢复/部分触发器恢复/缓存键变化：**10 项通过**；
- 发现并修复：`install` 未预置 `data_revision` 行；
- **未在四个原始库或 staging 安装**；
- 见 [06-disposable-db-experiment-report.md](06-disposable-db-experiment-report.md)。

## 10. API 提案

**NOT_IMPLEMENTED_PENDING_APPROVAL**：Phase 1 响应头 / Phase 2 序列级可选字段；
未修改 schema、endpoint、header、version。见 [07-api-phase1-phase2-decision-pack.md](07-api-phase1-phase2-decision-pack.md)。

## 11. quality status 传播

11 个必需状态 + PASS/PARTIAL/EXPLORATORY/IN_COVERAGE 已登记；
矩阵：[08-quality-status-consumer-matrix.csv](08-quality-status-consumer-matrix.csv)。
测试确保未知状态不被当成功。

## 12. 文件/函数修改

| 文件 | 变更 |
| --- | --- |
| `patterns.py` | 量额掩码、`has_missing_*`、量额非法拒绝、数组掩码 |
| `pools.py` / `risk_engine.py` / `backtest_patterns.py` | 切片保留价格域与掩码 |
| `trade_sim.py` | `amount_missing` 与 `amount_ratio` 缺失处理 |
| `backtest_trend_engine.py` | 准入守卫、eligibility 输出、pct 非有限过滤 |
| `data_revision.py` | install 补种 revision=0 |
| `status_codes.py` | 新增状态字典 |
| `tests/test_install_data_revision.py` / `test_research_screen.py` | 适配补种行为（未弱化） |

## 13. 测试结果

| 命令 | 结果 |
| --- | --- |
| `-k m673` | 62 passed |
| `-k "m672 or m671"` | 110 passed |
| `tests/test_trend_m6*.py` | 179 passed |
| Trend Engine 选择 | 650 passed |
| 全量 | **2190 passed, 4 skipped**（453.40s） |
| Ruff | All checks passed |
| mypy | NOT_RUN |

## 14. 哈希

四库 `unchanged=true`；M6.4 staging **16/16**（before/after 一致）。

## 15. 供应商 / 生产

真实供应商请求 **0**；费用 **0**；生产连接/写入/部署 **0**；migration **0**；push/PR/merge **0**。

## 16. Git 提交

| 提交 | 内容 |
| --- | --- |
| `c7c6b16` | `feat(m673): enforce research gates, volume/amount semantics and disposable data revision`（45 文件） |
| 本报告提交 | `docs(m673): add final acceptance report` |

未 amend/rebase/reset；未修改 M6.7/M6.7.1/M6.7.2 提交。

## 17. 未解决 P0/P1/P2

| 级别 | 项 |
| --- | --- |
| P0 | 无 |
| P1 | `PriceBar/SignalBar` 未构造；无历史 ST/退市源；无历史 universe 数据；API 未输出价格域 |
| P2 | 量额数值仍以 0 占位需看掩码；体检缓存无 revision；16 处 N/A 依赖结构性证据；data_revision 未安装真实库 |

## 18. G3/G9 仍需

| Gate | 需要 |
| --- | --- |
| G3 | 授权历史板块成分/退市数据 |
| G9-PRICE | 可验证复权因子与公司行为明细 |
| G9-PIT | 历史 ST/退市/停牌事件源 |

**disposable DB 通过 ≠ 真实库已安装；守卫完成 ≠ G9-PIT PASS；coverage 完成 ≠ G3 PASS。**

## 19. 用户下一步需批准

1. 审查 `c7c6b16` 与本地提交（不 push）；
2. 授权历史状态源与复权因子源；
3. 批准 B7 Phase 1/2；
4. 批准在隔离库（非四个原始库）安装 `data_revision` 并演练；
5. G3/G9 冻结、Model A/B 不解冻。
