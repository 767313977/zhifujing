# M6.7.2 B1：M6.7.1 变更独立复核

复核对象为 `5f343d8`（代码）与 `0e96cc3`（报告）的实际内容，不采信报告描述本身。

## 1. 十项复核结论

| # | 检查项 | 结论 | 证据 |
| --- | --- | --- | --- |
| 1 | `build_return_chain_bars` 输出 metadata 恒为 `SYNTHETIC_RETURN_CHAIN` | **成立** | `patterns.py:1157-1250`，两条构造路径都写入域与元数据 |
| 2 | 旧 `build_bars` 弃用包装 | **成立** | `patterns.py:1178-1189`，`DeprecationWarning` + 等价返回 |
| 3 | 消费者别名是否造成混淆 | **存在**：7 个消费者用 `as build_bars` | 本阶段已全部改为真实函数名（见 B3） |
| 4 | `PriceDomainPolicy` 覆盖 EXECUTION/SIGNAL/DISPLAY | **成立** | `pricing.py` 三个策略常量 |
| 5 | `PriceBar/SignalBar` 是否在别处未接入 | **仅在 `pricing.py` 定义，无生产构造** | 本阶段新增 `price_series.execution_close` 并接入 `trade_sim` |
| 6 | `build_feature_cache_key` 必填字段在真实调用时是否可得 | **不可得**：`db_sha256/code_sha` 无生产提供者 | 本阶段新增 `resolve_db_identity` + `code_sha()` 与 `build_guarded_feature_key` |
| 7 | `UNKNOWN` 是否所有路径都拒绝缓存 | **成立** | `ALLOWED_PRICE_DOMAINS` 不含 UNKNOWN |
| 8 | `resolve_as_of_record` 的 effective/available/known_at 区分 | **成立** | `effective <= as_of`、`available <= known_at` 两个独立条件 |
| 9 | `security_status.py` / `universe.py` 是否只有契约 | **是**，无生产消费者 | 本阶段接入回测准入守卫与脚本入口 |
| 10 | M6.7.1 测试是否只测纯函数 | **大部分是**；仅 `test_m671_price_domain_integration` 触达 `trade_sim` | 本阶段新增生产入口测试（45 项） |

## 2. 复核发现的问题

1. **别名掩盖语义**：`build_return_chain_bars as build_bars` 让调用方看起来仍在调用旧函数，代码审阅时无法一眼看出价格域。已在 B3 全部移除。
2. **契约无法在生产调用**：`build_feature_cache_key` 要求 `db_sha256/code_sha`，但仓库没有提供者，任何生产接线都会卡在参数准备阶段。已补 `resolve_db_identity` / `code_sha()`。
3. **`build_bars` 的 `or 0.0` 仍在**：M6.7.1 报告称「上游已过滤」，但没有入口断言。本阶段已加 `MissingBarValue`（B7）。
4. **`PriceBar` 执行路径只有异常类被引用**：`trade_sim` 只 import 了 `PriceDomainError`。本阶段用 `execution_close` 在生产成交点构造 `ExecutionBar`。
5. **测试覆盖偏纯函数**：没有验证消费者是否真的读取 `Bars.price_domain`。本阶段在 `trend/pools/research_screen/stock_phase/scan_patterns/intraday_b1/api stock` 入口调用 `ensure_series_domain` 并补测试。

## 3. 与报告一致性

M6.7.1 的结论基本准确，但两处表述需要修正：

- 「39 处缓存」实为现场匹配 42 条，其中 23 个是真实缓存存储，19 个是 TTL/容量/锁/版本常量；
- 「部分修复（契约+测试）」容易被读成已可生产使用；实际缺 `db/code` 身份提供者，本阶段才补齐。

无静默沿用：以上差异已记入 `01-open-risk-register.csv`。
