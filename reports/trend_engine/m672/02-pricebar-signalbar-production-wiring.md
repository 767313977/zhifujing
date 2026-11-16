# M6.7.2 B2：PriceBar / SignalBar 生产对象接线（R-02）

## 1. 对象边界

不新建与现有 `patterns.Bars` 冲突的容器。生产链路的做法是：

```
DB row（stock_daily）
   → patterns.build_return_chain_bars / build_bars_from_arrays
   → Bars（price_domain=SYNTHETIC_RETURN_CHAIN + price_metadata）
   → price_series.metadata_from_bars → PriceSeriesMetadata
   → 消费者策略校验（SIGNAL / DISPLAY）
   → 指标 / 形态 / 阶段判定
   → trade_sim.execution_close → ExecutionBar（RAW）→ 成交价
```

`PriceBar` / `SignalBar` 仍未逐根构造：没有真实复权因子，逐根构造只会得到 `UNKNOWN` 或合成语义，
对生产没有增益。**执行侧的 `ExecutionBar` 已在真实成交点构造并校验。**

## 2. 新增生产接线点

| 入口 | 文件 | 接线内容 | 策略 | 失败行为 |
| --- | --- | --- | --- | --- |
| 个股 K 线展示 | `api/stock.py` | `ensure_series_domain(bars, DISPLAY_POLICY)` | DISPLAY | 抛 `PriceDomainViolation` |
| 趋势模板取数 | `services/trend.py:load_bars` | 逐票校验 | SIGNAL | 抛错 |
| 选股池趋势 | `services/pools.py` | 逐票校验 | SIGNAL | 抛错 |
| 研究筛选 | `services/research_screen.py` | 逐票校验 | SIGNAL | 抛错 |
| 阶段判定 | `services/stock_phase.py` | 逐票校验 | SIGNAL | 抛错 |
| 形态扫描 | `jobs/scan_patterns.py` | 整批 `summarize_bars_domains` | SIGNAL | 任一条不合法即抛 |
| 盘中 B1 | `jobs/intraday_b1.py` | 逐票校验 | SIGNAL | 抛错 |
| 回测脚本 | `scripts/backtest_patterns.py` | 构造后进入研究准入守卫 | SIGNAL/回测 | 严格模式阻断 |
| 交易成交 | `trend_engine/trade_sim.py` | `execution_close` 构造 `ExecutionBar` | EXECUTION | 非正价格抛错 |

## 3. 元数据传播

- `Bars.price_domain` 恒为 `SYNTHETIC_RETURN_CHAIN`；
- `Bars.price_metadata` 含 `adjustment_type=NONE`、`factor_*=None`、`is_estimated=True`、`quality_status=PARTIAL`；
- `metadata_from_bars` 把上述字段还原为 `PriceSeriesMetadata`；
- 消费者不修改元数据，只校验；结果质量由调用方按 `quality_status` 传播（当前未写入公开 API）。

## 4. 执行价与信号价分离

- 执行成交：`execution_close(code, trade_date, close=bar.open)` → `ExecutionBar` → 滑点后成交价；
- 信号指标：继续使用 `Bars`（合成收益链）；
- `SimConfig.signal_price_mode` 仍强制声明，`INVALID` 拒绝运行；
- 未用信号价冒充成交价。

## 5. 明确未做

- 未构造 `VERIFIED_QFQ/HFQ`；
- 未逐根构造 `PriceBar/SignalBar`；
- 未把 `price_domain` 写入公开 API；
- 未修改任何指标公式或账本逻辑。

## 6. 测试

[tests/test_m672_pricebar_signalbar_wiring.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m672_pricebar_signalbar_wiring.py)（7 项）
