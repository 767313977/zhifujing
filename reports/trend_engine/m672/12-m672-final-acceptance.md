# M6.7.2 最终验收报告

- 状态：**M672_ENGINEERING_ACCEPTED_PENDING_REAL_DATA**
- 日期：2026-11-16

## 1. M6.7.1 基线

| 项 | 值 |
| --- | --- |
| M6.7.1 代码提交 | `5f343d84d77c94ce7e45e9451a44f49055deacda` |
| M6.7.1 验收报告提交 | `0e96cc32dc61102a3d860c4e143d283563a4b202` |
| M6.7 冻结基线 | `7c5e570f163ce1c389b27fd3694a7b556ea989ec` |

## 2. 新分支与 HEAD

| 项 | 值 |
| --- | --- |
| 分支 | `feat/trend-engine-m672-production-integration`（自 `0e96cc3` 创建） |
| 代码与 B0–B11 报告提交 | `1b0d1c9` |
| 最终 HEAD | 本报告所在提交（以 `git rev-parse HEAD` 为准，未 push） |

## 3. B0–B12 状态

| 批次 | 状态 |
| --- | --- |
| B0 基线与隔离 | 完成（worktree 偏差已记录） |
| B1 M6.7.1 独立复核 | 完成 |
| B2 PriceBar/SignalBar 接线 | 部分完成（ExecutionBar 已构造；PriceBar/SignalBar 待真实因子） |
| B3 8 个调用点迁移 | 完成 |
| B4 缓存分类与接线 | 完成（6 接线 + 1 部分 + 16 N/A + 19 常量） |
| B5 PIT 回测准入 | 完成（契约 + 脚本守卫；无真实源） |
| B6 universe 接线 | 部分完成（回测守卫；无真实历史成分） |
| B7 缺失值审计 | 完成（入口拒绝；量额保留 0 为残余 P2） |
| B8 概念覆盖 | 完成（实测区间 + OUTSIDE_COVERAGE；API 未改） |
| B9 API 提案 | 完成（NOT_IMPLEMENTED_PENDING_APPROVAL） |
| B10 端到端与回归 | 完成（2128 passed） |
| B11 文档 | 完成 |
| B12 验收与提交 | 完成（本地，未 push） |

## 4. PriceBar / SignalBar 生产构造点

| 对象 | 生产构造点 | 说明 |
| --- | --- | --- |
| `ExecutionBar` | `trade_sim.py` 买入/卖出成交价 | `execution_close` 校验 RAW、拒绝非正价格 |
| `Bars` + `PriceSeriesMetadata` | 7 个消费者入口 | 合成链显式标记 + 策略校验 |
| `PriceBar` | 无 | 需要真实复权因子 |
| `SignalBar` | 无 | 同上 |

## 5. 8 个价格域调用点最终状态

全部改为 `build_return_chain_bars`；仅 `patterns.py` 保留弃用包装，回测脚本保留模块级别名供旧测试引用。详见 [03-price-callsite-final-matrix.csv](03-price-callsite-final-matrix.csv)。

## 6. 缓存逐项分类

现场 42 条：23 个真实缓存、19 个常量。6 处接入身份（形态跟踪、趋势模板、选股池、研究筛选、阶段、超跌），1 处部分（体检），16 处 N/A，19 处非缓存。详见 [04-cache-39-sites-classification.csv](04-cache-39-sites-classification.csv)。

## 7. R 结论

| 编号 | 结论 |
| --- | --- |
| R-02 | **部分修复**：执行域已构造 `ExecutionBar`；信号域以 Bars 元数据 + 策略校验表达；`PriceBar/SignalBar` 未构造 |
| R-04 | **部分修复**：三模式守卫接入回测脚本；无真实源时 `PIT_UNVERIFIED` |
| R-05 | **部分修复**：universe 契约进入准入守卫；真实统计 N/A |
| R-06 | **部分修复**：6 处缓存接入身份；其余按语义标记 N/A |
| R-03 | **已修复（入口）**：OHLC/pct 的 None/NaN/inf 抛 `MissingBarValue`；量额仍回退 0 |
| R-07 | **部分修复**：覆盖边界服务与实测区间完成；API 状态未实施 |

## 8. PIT strict guard 生产入口

`scripts/backtest_patterns.py`：

- `--research-mode strict_pit|current_snapshot|non_pit_exploratory`
- `--as-of` / `--known-at`
- strict 无源 → `NotBacktestEligible`（阻断）
- 探索模式 → `formal_report_allowed=False`

## 9. 历史 universe 统计

included / excluded / unknown 真实统计：**N/A**（无授权历史状态源）。契约与守卫已就绪，接入数据后重算。

## 10. 概念覆盖与 OUTSIDE_COVERAGE

| 数据集 | 区间 | 交易日 |
| --- | --- | --- |
| `stock_concept` | 2025-03-05 ~ 2026-09-28 | 384 |
| `sector_daily` | 2025-09-08 ~ 2026-09-24 | 255 |
| `sector_member` | 2026-07-03 ~ 2026-09-24 | 60 |

早于/晚于区间返回 `OUTSIDE_COVERAGE`；空数据返回 `NO_COVERAGE_DATA`；不向前填充。API 未改。

## 11. API 变更

**NOT_IMPLEMENTED_PENDING_APPROVAL**：仅提案（响应头 / 可选字段），未修改 `schemas.py`、endpoint 或 API version。

## 12. 新增 / 修改文件与函数

新增模块：

- `trend_engine/price_series.py`：`metadata_from_bars`、`ensure_series_domain`、`summarize_bars_domains`、`execution_close`
- `trend_engine/pit_guard.py`：`ResearchMode`、`evaluate_backtest_eligibility`、`require_backtest_eligible`、`evaluate_universe_coverage`
- `trend_engine/coverage.py`：`read_coverage`、`check_coverage`、`require_coverage`、`research_window`

扩展：

- `cache_identity.py`：`SYNTHETIC_PRICE_DOMAIN`、`PIT_POLICY_VERSION`、`CacheIdentityUnavailable`、`synthetic_key_parts`、`code_sha`、`resolve_db_identity`、`build_guarded_feature_key`
- `patterns.py`：`MissingBarValue`、入口缺失/非有限校验
- `trade_sim.py`：成交价 `ExecutionBar`
- 7 个消费者：真实函数名 + 策略校验
- `api/patterns.py`、`api/pools.py`、`api/stock.py`、`research_screen.py`、`stock_phase.py`：缓存身份
- `scripts/backtest_patterns.py`：研究模式守卫

## 13. 测试结果

| 命令 | 结果 |
| --- | --- |
| `tests/test_m672_*.py` | 57 passed |
| `tests/test_m671_*.py` | 53 passed |
| `tests/test_trend_m6*.py` | 179 passed |
| `-k "pattern or trend or pool or trade or phase or rps or sector or build_bars"` | 648 passed |
| 全量 `pytest -q -p no:cacheprovider` | **2128 passed, 4 skipped**（467.12s） |
| Ruff | All checks passed |
| mypy | NOT_RUN（未安装） |

## 14. 原始库与 staging 哈希

`00-protected-hashes-before.json` vs `13-protected-hashes-after.json`：四库 `unchanged=true`；M6.4 staging **16/16**。

## 15. 真实供应商 / 生产

| 项 | 值 |
| --- | --- |
| 真实供应商请求 | **0** |
| 费用 | **0** |
| 生产连接/写入/部署 | **0** |
| 数据库 migration | **0** |
| Push / PR / merge / Tag | **0** |

## 16. Git 提交

| 提交 | 内容 |
| --- | --- |
| `1b0d1c9` | `feat(m672): wire price-domain contracts, cache identity and PIT guards into production paths`（53 文件） |
| 本报告提交 | `docs(m672): add final acceptance report` |

未 amend / rebase / reset；未修改 M6.7/M6.7.1 提交。

## 17. 未解决 P0/P1/P2

| 级别 | 项 |
| --- | --- |
| P0 | 无 |
| P1 | R-02 的 `PriceBar/SignalBar` 未构造；R-04 无历史状态源；R-05 无历史 universe 数据；N-04 API 未输出价格域 |
| P2 | 量额缺失仍回退 0；体检缓存未含 data_revision；16 处缓存按 N/A 处理 |

## 18. 仍需真实数据/许可的 Gate

| Gate | 状态 | 原因 |
| --- | --- | --- |
| G3 | 未通过 | 无授权历史数据/成分 |
| G9-PRICE | 未通过 | 无验证复权因子 |
| G9-PIT | 未通过 | 无历史 ST/退市源 |
| G2 | PARTIAL | 板块日线区间/快照口径 |

**工程接线完成不等于 G3/G9 PASS。**

## 19. 需要用户批准的最小事项

1. 审查 `1b0d1c9` 与本地提交（不 push）；
2. 授权历史状态源与复权因子源；
3. 批准 B9 的 API Phase 1（响应头）或 Phase 2（可选字段）；
4. 批准是否在隔离库安装 `data_revision` 触发器；
5. 在真实数据验收前保持 G3/G9 冻结、Model A/B 不解冻。
