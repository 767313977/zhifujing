# M6.7.1 B6：历史证券池与其他历史属性审计（R-05）

- 实现：[universe.py](file:///c:/Users/76731/Documents/trae_projects/fupan/backend/app/services/trend_engine/universe.py)
- 测试：[test_m671_historical_universe.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m671_historical_universe.py)（5 项）

## 1. 历史可还原性总览

逐字段明细见 [06-universe-field-coverage.csv](06-universe-field-coverage.csv)。结论：

| 类别 | 可还原 | 说明 |
| --- | --- | --- |
| 上市/退市状态 | **否** | `stock_basic` 无 `list_date/status`；无退市名单历史 |
| ST / *ST | **否** | 只有当前简称 |
| 停牌 | **否（无事件证据）** | 仅能从「当日无日线」间接观察，不能当状态 |
| 涨跌停规则 | **部分** | 规则可按板块/日期回溯；ST 档位依赖历史状态 |
| 历史行业/概念归属 | **否** | `stock_basic.industry` 为当前值；`stock_concept` 覆盖起点有限 |
| 历史市值/股本 | **否** | 只有带 `asof` 的快照 |
| 证券类型/交易板块 | **是** | 代码前缀规则稳定（代码变更除外） |
| 历史指数/板块成分 | **部分** | `sector_member` 有 manifest 完整性闸门，但覆盖仅约 60 交易日 |
| IPO / 重新上市 / 退市整理期 | **否** | 无事件表 |
| 代码变更 / 合并 | **否** | 无映射表，存在实体混淆风险 |

## 2. universe 契约

`build_historical_universe(securities, as_of_date, known_at, repository, universe_revision, strict_pit=True)` 输出：

- `included`：有证据且状态允许；
- `excluded`：有证据且命中 `DELISTED / DELISTING_ARRANGEMENT / SUSPENDED`，附 `reason`；
- `unknown`：无状态证据的证券，**保留不丢弃、不默认纳入**；
- `evidence_ids`、`as_of_date`、`known_at`、`universe_revision`、`quality_status`、`coverage`。

`is_backtest_eligible(decision)`：只有 `unknown` 为空才允许宣称历史池完整。

## 3. 幸存者偏差专项检查

| 检查项 | 结论 |
| --- | --- |
| 当前证券池是否遗漏已退市股票 | **可能遗漏**：池来自 `rps_daily ∩ stock_daily` / 当前建池快照，无退市名单历史 |
| 历史回测是否只从当前股票列表取样 | **否（部分）**：回测按当日 `stock_daily` 有行即纳入，不用当前 `stock_basic` 过滤；但日线本身可能未回补退市股 |
| 历史行业成分是否来自当前快照 | **是**：`stock_basic.industry` 与 `stock_universe` 均为当前 |
| 代码复用/变更是否造成实体混淆 | **存在风险**：无代码变更映射，`security_id` 建议用稳定主键 |
| 覆盖率是否可解释 | `coverage` 输出四项计数与两个比例；无数据时明确 `unknown`，不编造 included |

## 4. 历史 universe 统计

本阶段**没有**授权历史状态数据，因此：

- included / excluded / unknown 的真实统计：**N/A**；
- 不输出任何编造的覆盖率数字；
- 在真实数据接入后，用同一契约重新计算并以 CSV 归档。

## 5. 建议

1. 先接入历史上市/退市与 ST 事件（同一 `security_id`），再接板块成分；
2. 板块成分回补前，`sector_strength` 广度继续使用 manifest 闸门，超出区间返回缺失；
3. 回测/研究报告必须打印 `universe_revision + known_at + coverage`，禁止只写「全市场」；
4. 在 G9-PIT 放行前，历史回测结论必须标注「universe PIT 未验证」。
