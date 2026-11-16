# M6.7.2 B8：概念数据覆盖与时间边界（R-07）

## 1. 实测覆盖（只读探针）

来源：`scripts/m672_probe_coverage.py`（SQLite `mode=ro`，未写入）。

| 数据集 | 最早 | 最新 | 交易日数 | 备注 |
| --- | --- | --- | --- | --- |
| `stock_concept` | 2025-03-05 | 2026-09-28 | 384 | 361 个概念；空概念 0 行 |
| `sector_daily`（`kph_selected`） | 2025-09-08 | 2026-09-24 | 255 | 区间/快照口径 |
| `sector_daily`（`kph_industry`） | 2025-09-08 | 2026-09-24 | 255 | 同上 |
| `sector_member` | 2026-07-03 | 2026-09-24 | 60 | 275 个板块；仅约 60 交易日 |

## 2. 实现

`trend_engine/coverage.py`：

- `read_coverage(session, dataset, taxonomy)`：只读查询最早/最新/交易日数；
- `check_coverage(day, coverage)`：`IN_COVERAGE` / `OUTSIDE_COVERAGE(BEFORE_EARLIEST|AFTER_LATEST)` / `NO_COVERAGE_DATA`；
- `require_coverage(...)`：严格入口抛 `OutsideCoverageError`；
- `research_window(...)`：报告用有效区间。

## 3. 规则

- 早于 `earliest` 或晚于 `latest` 一律 `OUTSIDE_COVERAGE`；
- 空数据是 `NO_COVERAGE_DATA`，**不得**解释为「该日没有概念成分」；
- 不向前填充当前快照；
- 不同 taxonomy 分别计算；
- 覆盖期外样本不得进入正式统计。

## 4. 接入范围

| 入口 | 状态 |
| --- | --- |
| 研究/回测脚本 | 可调用 `require_coverage`（本阶段以报告与测试为主） |
| 公开 API（`/api/sector`、`/api/stock themes` 等） | **未修改**：返回 `OUTSIDE_COVERAGE` 属于公开行为变更，等待 B9 批准 |
| 覆盖说明 | 报告输出有效区间，不再写「全历史」 |

## 5. 未解决

- `stock_concept` 只覆盖涨停股，不能当全市场题材归属；
- `sector_member` 仅 60 交易日，广度结论不能外推；
- API 层的 `OUTSIDE_COVERAGE` 状态需要与 B9 一起批准。

## 6. 测试

[tests/test_m672_concept_coverage.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m672_concept_coverage.py)（5 项，含隔离 SQLite 读取）。
