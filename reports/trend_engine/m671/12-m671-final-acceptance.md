# M6.7.1 最终验收报告

- 状态：**M671_ENGINEERING_ACCEPTED_PENDING_REAL_DATA**
- 日期：2026-11-16

## 1. 基线 / 分支 / HEAD

| 项 | 值 |
| --- | --- |
| 基线冻结提交 | `7c5e570f163ce1c389b27fd3694a7b556ea989ec` |
| 基线父提交（M6.6） | `b310d630dcc13ea0fa46b197f4b67c28d27708d0` |
| 工作分支 | `feat/trend-engine-m671-production-data-path-hardening` |
| 代码与 B0–B11 报告提交 | `5f343d84d77c94ce7e45e9451a44f49055deacda` |
| 最终 HEAD | 本报告所在提交（以 `git rev-parse HEAD` 为准；未 push） |

## 2. B0–B12 批次状态

| 批次 | 状态 | 说明 |
| --- | --- | --- |
| B0 基线与隔离 | 完成 | 主线分支 + 写入边界；未用 worktree（理由见 00 报告） |
| B1 全仓审计 | 完成 | 155 模块、8 个 `build_bars` 调用点、39 处缓存 |
| B2 价格域统一 | 完成（契约层） | `pricing.py` 策略/校验/构造/展示 |
| B3 build_bars 修复 | 完成 | 改名 + 元数据 + 弃用包装；公式未动 |
| B4 消费者接入 | 部分完成 | 契约接线与测试；生产对象未构造、API 未加字段 |
| B5 历史状态 PIT | 契约完成 | 无授权历史源，严格 PIT 返回 `PIT_UNVERIFIED` |
| B6 历史 universe | 契约完成 | included/excluded/unknown/coverage；真实统计 N/A |
| B7 PIT 传播 | 契约完成 | 三个新函数，生产未接线 |
| B8 缓存身份 | 契约完成 | `build_feature_cache_key`；未接线生产缓存 |
| B9 跨模块一致性 | 完成（审计） | RPS/板块/广度/趋势契约核对 |
| B10 测试与兼容 | 完成 | 全量 2071 passed / 4 skipped |
| B11 文档与运维 | 完成 | 开发者指南 + 回滚方案 |
| B12 验收与提交 | 完成 | 本地提交，未 push |

## 3. 审计规模

| 指标 | 数量 |
| --- | --- |
| 审计模块文件 | 155（api 27 / jobs 31 / sources 15 / services 56 / trend_engine 26） |
| 审计与新增/修改函数 | 26 |
| 价格域调用点 | 8（7 生产 + 1 回测脚本），数组入口另计 |
| 缓存点 | 39 处定义（17 个代表点入矩阵） |

## 4. R-01 ~ R-07 结论

| 编号 | 结论 | 证据 |
| --- | --- | --- |
| R-01 | **已修复（命名与元数据）** | `build_return_chain_bars` + `SYNTHETIC_RETURN_CHAIN` |
| R-02 | **部分修复** | 契约/策略/校验/测试完成；生产 `PriceBar/SignalBar` 未构造 |
| R-03 | **未解决（P2）** | 入口 `or 0.0` 保留，上游 `usable_bar` 已过滤 |
| R-04 | **部分修复** | PIT 契约完成；无授权历史源，生产不可用于历史回测 |
| R-05 | **部分修复** | universe 契约完成；无历史成分/退市数据 |
| R-06 | **部分修复** | 缓存身份契约完成；未接线 39 处进程内缓存 |
| R-07 | **未解决（数据覆盖）** | 概念数据覆盖起点限制 |

## 5. 修改文件与函数

| 文件 | 变更 |
| --- | --- |
| `backend/app/services/patterns.py` | `build_return_chain_bars`（原 `build_bars`）、`build_bars` 弃用包装、`Bars.price_domain/price_metadata`、`build_bars_from_arrays` 元数据 |
| `backend/app/services/trend_engine/pricing.py` | `PriceDomain`、`PriceSeriesMetadata`、`PriceDomainPolicy`、`EXECUTION/SIGNAL/DISPLAY_POLICY`、`validate_price_series`、`require_price_domain`、`assert_compatible_price_domains`、`build_verified_adjusted_series`、`mark_synthetic_return_chain`、`describe_price_domain`、`PriceDomainViolation` |
| `backend/app/services/trend_engine/data_contracts.py` | `propagate_quality_status`、`resolve_as_of_record`、`detect_temporal_conflict`、`QUALITY_ORDER` |
| `backend/app/services/trend_engine/cache_identity.py` | `REQUIRED/OPTIONAL_IDENTITY_FIELDS`、`build_feature_cache_key` |
| `backend/app/services/trend_engine/budget_guard.py` | 锁重试纳入 `PermissionError` |
| 7 个消费者 + `scripts/backtest_patterns.py` | 导入改为 `build_return_chain_bars as build_bars` |

## 6. 新增类型/函数/服务/测试

- 模块：`security_status.py`、`universe.py`
- 类型：`SecurityStatus`、`SecurityStatusEvent`、`SecurityStatusSnapshot`、`UniverseDecision`、`SecurityRef`、`PriceDomain`、`PriceSeriesMetadata`、`PriceDomainPolicy`
- 纯函数：见第 5 节
- schema / migration：**无新增**（未执行任何 migration）
- 测试：7 个 `tests/test_m671_*.py`，53 项

## 7. 价格域调用点迁移矩阵

见 [03-callsite-migration-matrix.csv](03-callsite-migration-matrix.csv)（10 行，含定义处与数组入口）；原始清单见 [01-price-domain-callsite-matrix.csv](01-price-domain-callsite-matrix.csv)。

## 8. 历史 ST / PIT 覆盖率

见 [05-security-status-coverage-matrix.csv](05-security-status-coverage-matrix.csv)：

- 有授权历史 PIT 支撑的状态：**无**；
- 规则类（证券类型/板块、非 ST 涨跌停）可回溯；
- ST / 退市 / 停牌 / 行业 / 市值 均为当前快照或缺失，`backtest_eligible=否`。

## 9. 历史 universe 统计

- included / excluded / unknown：**N/A**（无授权历史状态数据，不编造）；
- 契约输出包含 `coverage`（total/included/excluded/unknown/included_ratio/unknown_ratio）与 `quality_status`；
- `is_backtest_eligible` 仅在 `unknown` 为空时返回 `eligible=True`。

## 10. 缓存身份与失效策略

- 必填：`price_domain`、`data_revision`、`algorithm_version`、`pit_policy_version`、`db_sha256`、`code_sha`、`params`；
- 可选：provider/dataset/schema/adjustment_type/factor_version/factor_base_date/universe_revision/sector_taxonomy_version/as_of_date/known_at；
- `UNKNOWN` 域拒绝缓存；未登记字段报错；
- 新键前缀 `m671:`，旧 `m63:` 保留不迁移；进程内 TTL 缓存不持久化，重启清空。

## 11. 测试命令与结果

| 命令 | 退出码 | 结果 |
| --- | --- | --- |
| `pytest -q -p no:cacheprovider tests/test_m671_*.py` | 0 | 53 passed |
| `pytest -q -p no:cacheprovider tests/test_trend_m6*.py` | 0 | 179 passed |
| `pytest -q -p no:cacheprovider -k "pattern or trend or pool or trade or phase or rps or sector or build_bars"` | 0 | 644 passed, 1431 deselected |
| `pytest -q -p no:cacheprovider` | 0 | **2071 passed, 4 skipped, 50 warnings**（455.41s） |

## 12. Ruff / mypy

- Ruff：**All checks passed**（`backend/app tests scripts`）；
- mypy：**NOT_RUN**（未安装；未新增依赖）。

## 13. 原始库与 staging 哈希

`00-protected-hashes-before.json` 与 `13-protected-hashes-after.json` 对比：

| 对象 | 前 | 后 | 结果 |
| --- | --- | --- | --- |
| `b1_research.db` | `A93BC080…C1C56B` | 同 | 一致 |
| `history.db` | `92676521…5F921A6A` | 同 | 一致 |
| `b2_final_snapshot.db` | `371512BC…001520D3` | 同 | 一致 |
| `fupan.db` | `B65D59A6…996337EE` | 同 | 一致 |
| M6.4 staging | 16/16 | 16/16 | 一致 |

## 14. 真实供应商 / 费用 / 生产

| 项 | 值 |
| --- | --- |
| 真实供应商请求数 | **0** |
| 费用 | **0** |
| 生产连接/写入/部署 | **0** |
| 数据库 migration 执行 | **0** |
| Push / PR / merge / Tag | **0** |

## 15. Git 提交列表

| 提交 | 内容 |
| --- | --- |
| `5f343d8` | `feat(m671): harden production price domains, PIT status and cache identity`（48 文件，+2735/−13） |
| 本报告提交 | `docs(m671): add final acceptance report` |

未使用 amend / rebase / reset；未修改 M6.7 冻结提交 `7c5e570`。

## 16. 未解决 P0 / P1

| 级别 | 项 |
| --- | --- |
| P0 | 无新增 |
| P1 | R-02 生产未构造价格域对象；R-04 无历史 ST/退市源；R-05 无历史 universe 数据；N-04 API 未输出 `price_domain` |
| P2 | R-03 入口 `or 0.0`；R-06 缓存身份未接线；R-07 概念覆盖起点 |

## 17. 仍需真实数据/许可的 Gate

| Gate | 状态 | 阻塞原因 |
| --- | --- | --- |
| G3 | 未通过 | 需要授权真实历史数据与来源证据 |
| G9-PRICE | 未通过 | 需要可验证复权因子（本阶段只有合成链标记） |
| G9-PIT | 未通过 | 需要历史 ST/退市状态源 |
| G2 | PARTIAL | 板块日线区间/快照口径 |

**明确声明：工程契约、测试与 fixture 完成，不等于 G3/G9 PASS。**

## 18. 用户下一步需批准的最小事项

1. 批准本分支的本地提交审查（不 push）；
2. 授权一个可持久化的历史状态源（ST/退市）与复权因子源，用于 staging 验证；
3. 批准在隔离库安装 `data_revision` 触发器并做小样本对照；
4. 批准是否在 API 响应中新增 `price_domain` 字段（breaking-change candidate）；
5. 在真实数据验收前，G3/G9 保持关闭。
