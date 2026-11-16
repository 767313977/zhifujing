# M6.7.1 B7：PIT 时间语义统一与数据血缘传播

- 实现：[data_contracts.py](file:///c:/Users/76731/Documents/trae_projects/fupan/backend/app/services/trend_engine/data_contracts.py)（追加 M6.7.1 段）
- 测试：[test_m671_pit_propagation.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m671_pit_propagation.py)（7 项）

## 1. 时间语义

| 字段 | 含义 | 是否可用于严格 PIT |
| --- | --- | --- |
| `effective_at` / `effective_from` | 事实生效 | 只决定「属于哪个区间」 |
| `announced_at` | 公开公告 | 可作弱约束，不可替代可得时间 |
| `available_at` | 策略系统最早可获得 | **严格 PIT 唯一依据** |
| `ingested_at` | 实际采集入库 | 不能替代 `available_at` |
| `retrieved_at` | 本次读取 | 不参与历史判定 |

## 2. 新增/复用函数

| 函数 | 作用 | 生产调用 |
| --- | --- | --- |
| `evaluate_pit_eligibility`（已有） | 判定记录是否 PIT 合格 | 未接线 |
| `evaluate_snapshot_historical_eligibility`（已有） | 板块快照能否回填历史 | 未接线 |
| `evaluate_data_lineage_completeness`（已有） | 血缘字段完整性 | 未接线 |
| `classify_data_quality`（已有） | 质量状态归类 | 未接线 |
| `propagate_quality_status`（新增） | 转换链按最差状态传播 | 未接线（契约） |
| `resolve_as_of_record`（新增） | 按 `as_of + known_at` 选记录 | 未接线（契约） |
| `detect_temporal_conflict`（新增） | 检测同一主体区间重叠 | 未接线（契约） |

说明：这些函数目前只在测试与离线审计中使用。**不得**因为函数存在就宣称生产 PIT 已接通。

## 3. 关键数据对象的 PIT 覆盖

| 对象 | 生效时间 | 可得时间 | 版本/修订 | 当前状态 |
| --- | --- | --- | --- | --- |
| `stock_daily` | `trade_date` | 采集时间（近似 `updated_at`） | 无行级 revision | 行情可用；不是严格 PIT 证据 |
| `rps_daily` | `trade_date` | 扫描写入时间 | 无版本列；`rps_versioning` 为外部契约 | 有孤儿日/混版本闸门 |
| `sector_daily` | `trade_date` | 导入时间 | 无 | 区间/快照口径 |
| `sector_member` | 导入区间 | 导入时间 | manifest | 覆盖约 60 交易日 |
| `stock_basic` | 无 | 采集时间 | 无 | 当前快照，禁止回填历史 |
| `stock_universe` | 无 | 建池时间 | 无 | 当前快照 |
| `security_status`（新增） | `effective_from/to` | `available_at` | `revision_id` | 契约可用；无真实数据 |

## 4. 生产接入状态

- API 与报告目前**没有**区分 `PASS / PARTIAL / PIT_UNVERIFIED / FAIL` 的统一字段，只在局部返回（如 `rps_day_status`、`sector_stale`）；
- 严格 PIT 查询只在新增的 `security_status` 与 `universe` 契约中生效；
- 因此 B7 的结论是：**语义与函数已统一，生产接入未完成**。

## 5. 后续接入清单

1. 在 `stock_daily/sector_daily/rps_daily` 增加或旁路 `available_at`（或明确以采集完成时间作为可得时间，并在报告中声明）；
2. 研究/回测入口调用 `resolve_as_of_record`，缺 `known_at` 时返回 `PIT_UNVERIFIED`；
3. 报告模板增加质量字段：`PASS / PARTIAL / PIT_UNVERIFIED / FAIL`；
4. 对多来源冲突调用 `detect_temporal_conflict` 并保留 provenance；
5. 在任何一步完成前，G9-PIT 不得放行。
