# M6.7.2 B3：8 个价格域调用点最终迁移

## 1. 全仓重新搜索

搜索 `build_bars` / `build_return_chain_bars` / `build_bars_from_arrays`，结果：

- 定义：`patterns.py`（新名 + 弃用包装）、`patterns.build_bars_from_arrays`；
- 生产消费者 7 处 + 回测脚本 1 处；
- 测试中仍有旧名调用（兼容性验证用途）。

## 2. 迁移结果

| 调用点 | 之前 | 之后 |
| --- | --- | --- |
| `api/stock.py:667` | `build_bars` | `build_return_chain_bars` |
| `jobs/intraday_b1.py:157` | `build_bars` | `build_return_chain_bars` |
| `jobs/scan_patterns.py:1003` | `build_bars` | `build_return_chain_bars` |
| `services/pools.py:549` | `build_bars` | `build_return_chain_bars` |
| `services/research_screen.py:670` | `build_bars` | `build_return_chain_bars` |
| `services/stock_phase.py:192` | `build_bars` | `build_return_chain_bars` |
| `services/trend.py:148` | `build_bars` | `build_return_chain_bars` |
| `scripts/backtest_patterns.py:1949` | `build_bars` | `build_return_chain_bars` |

- 所有消费者不再使用本地别名 `as build_bars`；
- 旧 `patterns.build_bars` 仅保留兼容包装；
- `scripts/backtest_patterns.py` 保留模块级别名 `build_bars = build_return_chain_bars`，只为兼容既有测试引用，不再有内部调用；
- **没有修改任何计算公式**。

## 3. 消费者需要的价格域

| 消费者 | 需要 | 当前可得 | 结果 |
| --- | --- | --- | --- |
| 展示（K 线） | DISPLAY | 合成链 | 允许，标记未在 API 输出 |
| 信号/形态/趋势/阶段 | SIGNAL | 合成链 | 允许（`PARTIAL`），显式校验 |
| 执行/回测成交 | RAW | raw | 由 `execution_close` 构造 `ExecutionBar` |
| 正式复权信号 | VERIFIED_QFQ | 不可得 | 未构造，返回不可用 |

## 4. 兼容性

- 旧名仍可用，但会触发 `DeprecationWarning`；
- 新名与旧名数值完全一致（既有 parity 测试通过）；
- 没有删除任何对外符号。

## 5. 测试

[tests/test_m672_all_price_callers.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m672_all_price_callers.py)：AST 检查生产模块不再导入/调用旧名（4 项）。
