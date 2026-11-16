# M6.7.1 B3：`patterns.build_bars` 修复与调用点迁移（R-01）

## 1. 问题

`build_bars` 由不复权 OHLC + `pct_chg` 复利合成序列，注释称「前复权」。该序列：

- 没有复权因子来源、版本、方向、基准日；
- 不能用于执行价格；
- 不应在 API / 报告 / 前端被展示为「前复权」。

## 2. 改动

| 项 | 之前 | 之后 |
| --- | --- | --- |
| 函数名 | `build_bars` | `build_return_chain_bars`（旧名保留为弃用包装） |
| 返回结构 | `Bars` 无价格域 | `Bars.price_domain = "SYNTHETIC_RETURN_CHAIN"` |
| 元数据 | 无 | `Bars.price_metadata`：`adjustment_type=NONE`、`factor_*=None`、`is_estimated=True`、`quality_status=PARTIAL` |
| 旧接口 | — | `build_bars` 发 `DeprecationWarning`，行为完全等价 |
| 计算逻辑 | `net = cumprod(1+pct/100)`，OHLC 同 `ratio`，量反向缩放 | **未改动**（逐行保持不变） |

证据：[patterns.py](file:///c:/Users/76731/Documents/trae_projects/fupan/backend/app/services/patterns.py#L1118-L1244)

## 3. 调用点迁移

7 个生产消费者 + 1 个回测脚本全部改为显式导入 `build_return_chain_bars as build_bars`，因此：

- 调用形式不变，行为不变；
- 新读取方可以从 `Bars.price_domain` 拿到真实语义；
- 不再触发弃用警告。

逐点见 [03-callsite-migration-matrix.csv](03-callsite-migration-matrix.csv)。

## 4. 兼容性

- 函数签名不变（`records, code=""`）；
- 返回类型不变（仍是 `Bars`），只新增带默认值的字段；
- 流式数组入口 `build_bars_from_arrays` 同样写入价格域元数据；
- 空序列仍抛 `ValueError`（消息沿用旧文案，避免日志解析中断）；
- 未删除任何旧字段/旧函数。

## 5. 明确未做

- 没有把合成链升级成正式复权；
- 没有改变任何指标公式或量纲；
- 没有修 R-03（入口 `or 0.0`），因为上游 `usable_bar` 已过滤五项，贸然改成抛错会改变历史异常行为；
- 没有在 API 响应中新增 `price_domain` 字段（breaking-change candidate，见 B4）。
