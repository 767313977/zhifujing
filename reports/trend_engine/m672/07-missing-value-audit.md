# M6.7.2 B7：缺失值与 `or 0.0` 全链路审计（R-03）

## 1. 结论

- 用户/任务书关注的「缺失收益率被当成 0」已**在入口关闭**：`build_return_chain_bars` 对
  `open/high/low/close/pct_chg` 的 `None`、`NaN`、`±inf` 抛 `MissingBarValue`；
- 剩余 18 处 `or 0.0` 全部是排序键、展示字段、ETF/外部数据或已带空值保护的路径，
  **不参与**价格/收益复利；
- 成交量/成交额缺失仍回退 0（展示口径），已记录为残余 P2。

## 2. 上游过滤是否可绕过

`usable_bar` 要求五项非空，生产调用方（`scan_patterns`、`trend.load_bars`、`pools`、
`research_screen`、`stock_phase`、`api/stock`、`intraday_b1`、回测脚本）都先过滤再构造。
本阶段又在构造器内加了断言，因此即使旁路也不会把 `None` 变成 0。

## 3. 逐处分类

见 [07-default-zero-callsite-matrix.csv](07-default-zero-callsite-matrix.csv)。

| 类别 | 数量 | 处置 |
| --- | --- | --- |
| 排序键（None 单独排在末尾） | 8 | 保留（不产生输出值） |
| 展示/评分字段 | 5 | 保留（页面语义） |
| ETF/外部数据 | 4 | 保留（独立域，非价格复利） |
| 已带空值保护（`amount_ratio`） | 1 | 保留 |

## 4. null / zero / NaN / inf 区分

| 输入 | 行为 |
| --- | --- |
| `None`（OHLC/pct_chg） | 抛 `MissingBarValue` |
| `NaN` / `±inf` | 抛 `MissingBarValue` |
| `0.0` 收益率 | 合法（真实零收益） |
| `0.0` 成交量 | 合法（真实零量） |
| `None` 成交量/成交额 | 回退 0.0（展示口径，残余 P2） |

## 5. 未解决

- 量/额缺失与真实 0 无法区分，量比类形态可能误判；
- 若要彻底解决，需要把 `Bars.volume/amount` 改为 Optional 数组或引入掩码，属于行为变更，需单独批准。

## 6. 测试

[tests/test_m672_missing_value_semantics.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m672_missing_value_semantics.py)（9 项）。
