# M6.7.1 B4：双价格域契约接入生产消费者（R-02）

## 1. 结论先行

本阶段完成的是**契约接线与强制校验**，不是数据接线：

- `pricing.py` 从「参考契约」升级为带策略、校验、构造与展示函数的统一入口；
- 7 个合成链消费者 + 交易模拟器都有了明确的域声明与测试；
- **生产仍未构造** `PriceBar / SignalBar / ExecutionBar`，因为没有可验证的复权因子；
- 因此 R-02 记为**部分修复**，报告不得宣称「双价格域已落地到数据层」。

## 2. 消费者契约清单

| 消费者 | 入口 | required | accepted | forbidden | 缺失行为 | 输出质量 | 缓存身份字段 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 个股 K 线（展示） | `api/stock.py:667` | — | 全部（DISPLAY_POLICY） | — | DEGRADE_WITH_STATUS | `PARTIAL`（合成）/`OK`（RAW） | 代码、日期、参数、库 revision |
| 选股池 | `services/pools.py:549` | `VERIFIED_QFQ` 理想 | `VERIFIED_QFQ`、`SYNTHETIC` | `RAW` | 降级并保留 `SYNTHETIC` 标记 | `PARTIAL` | 池参数、交易日、rps revision |
| 形态扫描 | `jobs/scan_patterns.py:1003` | 同上 | 同上 | `RAW` | 同上 | `PARTIAL` | 交易日、参数集、代码版本 |
| 盘中 B1 | `jobs/intraday_b1.py:157` | 同上 | 同上 | `RAW` | 同上 | `PARTIAL` | 快照时间、代码版本 |
| 研究筛选 | `services/research_screen.py:670` | 同上 | 同上 | `RAW` | 同上 | `PARTIAL` | 窗口、taxonomy、revision |
| 阶段判定 | `services/stock_phase.py:192` | 同上 | 同上 | `RAW` | 同上 | `PARTIAL` | 代码、日期 |
| 趋势模板 | `services/trend.py:148` | 同上 | 同上 | `RAW` | 同上 | `PARTIAL` | 代码集合、参数 |
| 交易模拟（执行） | `trend_engine/trade_sim.py:244` | `RAW` | `{RAW}` | QFQ/HFQ/SYNTHETIC | REJECT（未声明 `signal_price_mode` 直接抛） | `ADJUSTED` / `RAW_APPROX` | 账本参数、信号模式、模型版本 |
| 交易模拟（信号） | 同上 `signal_bars` | `VERIFIED_QFQ` 理想 | `VERIFIED_QFQ`、`SYNTHETIC` | `RAW` | 缺失 → `RAW_APPROX` → `PENDING_REVIEW` | 同上 | factor version（接入后） |
| 报告 / 展示 | `pricing.describe_price_domain` | — | 全部 | — | 显示「价格口径未知」 | 跟随输入 | 不适用 |

## 3. 已接入的强制行为

1. **执行域**：`EXECUTION_POLICY` 禁止一切复权/合成域；交易模拟器 `signal_price_mode="INVALID"` 直接拒绝运行；
2. **信号域**：`SIGNAL_POLICY` 拒绝 RAW 与 UNKNOWN；合成链只作为降级输入；
3. **展示域**：`describe_price_domain` 对 `SYNTHETIC_RETURN_CHAIN` 输出「收益链合成（非正式复权）」，对 `UNKNOWN` 输出「价格口径未知」；
4. **混用**：`assert_compatible_price_domains` 拒绝同批多域与 UNKNOWN；
5. **元数据**：`Bars.price_metadata` 显式标注 `is_estimated=True`，不允许下游把它当正式因子结果。

## 4. 未接入 / breaking-change candidates

| 项 | 状态 | 处理 |
| --- | --- | --- |
| API 响应新增 `price_domain` 字段 | 未做 | 外部契约变更，列为 breaking-change candidate，等待评审 |
| 生产构造 `PriceBar/SignalBar/ExecutionBar` | 未做 | 需要授权复权因子，`build_verified_adjusted_series` 已就绪 |
| 消费者在运行期调用 `require_price_domain` | 未做 | 现在能拿到 `Bars.price_domain`，但未强制抛错，避免中断现有页面 |
| 特征缓存键接入 | 未做 | 见 B8，契约为 `build_feature_cache_key` |
| 执行价格口径 | 保持 | `trade_sim` 账本、已实现/未实现盈亏仍全部使用 raw 执行价，未改动 |

## 5. 交易模拟器不变量

- `signal_bars` 与 `bars_by_code` 代码集合必须一致，否则抛错；
- 执行成交、涨跌停、费用、持仓市值全部走 `execution_series`（raw）；
- 结果 `price_domain_quality` 只有 `ADJUSTED` / `RAW_APPROX` 两种；`RAW_APPROX` 强制 `metrics.status=PENDING_REVIEW`；
- M6.3/M6.6 的账本恒等式未修改。

## 6. 测试

| 文件 | 覆盖 |
| --- | --- |
| [test_m671_price_domain_integration.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m671_price_domain_integration.py) | 合成链不可执行、trade_sim 三模式、混域拒绝、展示文案 |
| [test_m671_build_bars_price_domains.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m671_build_bars_price_domains.py) | Bars 价格域、旧名兼容、数组入口 |
| [test_m671_price_domain.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m671_price_domain.py) | 策略/校验/构造 |
