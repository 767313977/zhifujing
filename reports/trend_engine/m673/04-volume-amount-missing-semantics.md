# M6.7.3 B4：成交量/成交额缺失语义闭环

## 1. 语义定义

| 状态 | 含义 | 处理 |
| --- | --- | --- |
| 真实 0 | 来源明确给出 0 | 保留为 0，`*_missing=False` |
| NULL | 字段缺失 | 数值按 0 存放仅为兼容，`*_missing=True` |
| NOT_COLLECTED | 未采集 | 同 NULL（无法区分时按 NULL） |
| INVALID | NaN/inf/负值 | `MissingBarValue`（记录路径）或掩码=True（数组路径） |

## 2. 实现

- `Bars.volume_missing/amount_missing: np.ndarray | None`；
- `build_return_chain_bars`：量额 `None` 原样传入；NaN/inf/负数抛 `MissingBarValue`；
- `build_bars_from_arrays`：`_optional_volume_array` 生成数值（缺失→0）与掩码；支持显式掩码；
- `has_missing_volume/has_missing_amount`：系列级判定；
- 切片（`pools._slice_bars`、`risk_engine._state_at`、`backtest_patterns._upto`）保留掩码；
- `trade_sim.Series.amount_missing`：当前日或 20 日回看窗口任一缺失 → `amount_ratio()` 返回 `None`；
- `scripts/backtest_trend_engine.py`：pct 非有限直接过滤，不再 `nan_to_num` 成 0。

## 3. 消费者

| 消费者 | 是否必需 | 缺失行为 |
| --- | --- | --- |
| 纯价格指标（MA/ATR/结构） | 否 | 可继续 |
| 量能形态（放量/缩量/量比） | 是 | 掩码为缺失时不得当成 0；下游应返回不可用 |
| 流动性/成交额比 | 是 | `amount_ratio` 返回 None |
| RPS/收益 | 否（用 pct） | 不受影响 |
| 展示 | 否 | 显示缺失标记，不显示 0 |

## 4. 残余风险

- `Bars.volume/amount` 数值仍是 0，第三方若直接读数值而不看掩码会误判；
- 要彻底消除，需要把数组改为 Optional 或全链路传递掩码，属于行为变更，需单独批准；
- `trade_sim.DailyBar` 没有独立掩码字段，用 `amount is None` 判断。

## 5. 测试

[tests/test_m673_volume_amount_semantics.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m673_volume_amount_semantics.py)（9 项）：0/NULL/NaN/inf/单字段/双字段/纯价格/切片。
