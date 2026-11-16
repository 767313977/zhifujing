# M6.7.4 B6：volume / amount mask 全消费者闭环

## 1. 问题

M6.7.3 只加了掩码与入口拒绝，数值仍以 0 占位。现场审计发现 **42 处**
`bars.volume` / `bars.amount` 直接读取（pattern 判定、量价评分、研究筛选），
占位 0 会被当成真实观测：例如全市场某日成交量为 0 时，「缩量回踩」会误命中。

## 2. 统一访问方式

`patterns.py` 新增：

| API | 返回 | 语义 |
| --- | --- | --- |
| `volume_series(bars)` | `np.ndarray` | 缺失位置 NaN；**掩码缺失 → 全 NaN** |
| `amount_series(bars)` | `np.ndarray` | 同上 |
| `volume_at(bars, i)` | `QuantityReading(value, valid, status)` | 缺失 `value=None`，状态 `VOLUME_MISSING` |
| `amount_at(bars, i)` | 同上 | 状态 `AMOUNT_MISSING` |
| `quantity_status(bars)` | `OK / VOLUME_MISSING / AMOUNT_MISSING / MASK_UNAVAILABLE` | 取最差 |

规则：

1. 真实 0 是合法观测（`valid=True, value=0.0`）；
2. missing 永不返回 0（`value=None`）；
3. 掩码缺失（旧构造器）→ `MASK_UNAVAILABLE` + 全 NaN（fail closed）；
4. 窗口内任一值缺失 → 均值/比率返回 NaN/None，不用剩余值冒充完整窗口
   （`_safe_mean` 改为严格）。

## 3. 消费者改造

- `patterns.py`：42 处直接读取全部改为 `volume_series(bars)` / `amount_series(bars)`；
- `_safe_mean`：窗口含 NaN 返回 NaN（价格序列不受影响，永远有限）；
- `_volume_ratio`：任一端缺失返回 0（不可用，不伪造放量）；
- `volume_price.evaluate`：NaN 序列 + `quantity_status`，缺失写入 `missing`；
- `indicators.volume_ratio`：分子非有限 → `None`；
- `research_screen._amount_ratio`：窗口含 NaN → `None`；
- `scripts/backtest_trend_engine.slice_bars`：此前重建 `Bars` 时丢掉掩码与价格域，
  导致切片后量价指标被判为「掩码缺失」→ Model A 全体无信号。本轮已修复为保留
  `price_domain/price_metadata/volume_missing/amount_missing`（全量回归发现，
  `test_trend_backtest::test_scan_is_point_in_time` 覆盖）。

**未修改**：价格类公式、形态阈值、打分权重、成交模拟的费用/滑点。
在有完整量额的历史数据上，信号输出与改造前一致（由既有 80+ 形态/回测测试验证）。

## 4. 测试

`tests/test_m674_volume_amount_all_consumers.py`（13 项）：

- 真实 0 ≠ missing；
- 单字段缺失隔离；
- 切片保留掩码；
- 量依赖指标不可用（ratio None / `_volume_ratio` 0）；
- 纯价格指标继续；
- mask 丢失 fail closed（全 NaN + `MASK_UNAVAILABLE`）；
- 导出不把 missing 显示成 0；
- 数组构造器掩码保留；
- AST 静态检查：`patterns.py` 除 accessor 外不得直接读 `bars.volume/amount`；
- `volume_price` / `research_screen` 必须走 accessor。

## 5. 残留

- `api/stock.py` 的 K 线展示仍按库内原值渲染（展示层，非研究消费）；
- `trade_sim.BarPanel` 的 `amount` 仍用 `or 0.0` 存储表示，但 `amount_ratio`
  在 `amount_missing` 时返回 `None`（既有实现）。
