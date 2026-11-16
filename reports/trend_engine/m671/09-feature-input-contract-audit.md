# M6.7.1 B9：RPS / 板块 / breadth / 趋势特征的跨模块一致性

本批次**不重训、不优化模型**，只核对数据契约与历史口径。

## 1. 逐特征输入契约

| 特征 | 生成 | 读取 | 输入价格域 | 证券池 | 板块版本 | PIT policy | 算法版本 | 缺失处理 | 输出质量 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| RPS20/50/60/120/250 | `jobs/scan_rps.py` | `rps_daily` → pools / momentum / research | `pct_chg` 复利（合成收益） | 当日有 `pct_chg` 的股票 + 90% 覆盖闸 | 不涉及 | 无 `known_at` | `services/rps.py`（唯一口径） | 覆盖 <90% 记 None；孤儿日由 `data_quality` 拒绝 | PARTIAL |
| 板块 RET20/60、板块 RPS | `sector_strength` / `sector_rps` | 报告 / API | `sector_daily.pct_chg` 复利 | 板块交易日横截面 | `taxonomy` 参数（`kph_selected`/`kph_industry`） | 无 | `CALC_VERSION=sector-strength-1.0.0` | 覆盖 <90% 记 None | PARTIAL |
| 板块广度 up_ratio | `sector_strength` | 报告 / API | 个股 `stock_daily` | `sector_member` 成员 | 同上 | 无 | 同上 | manifest 不完整 → None | PARTIAL |
| 趋势模板 | `services/trend.py` | 选股池 / 页面 | `build_return_chain_bars`（SYNTHETIC） | 调用方传入 | 不涉及 | 无 | 模块内常量 | `usable_bar` 过滤 | PARTIAL |
| 技术形态 | `services/patterns.py` | 扫描 / 选股池 / 盘中 | 同上 | 当日日线 | 不涉及 | 无 | 形态定义（未版本化） | 样本不足返回 None | PARTIAL |
| 动量/结构特征 | `trend_engine/{momentum,trend_structure}` | 模型 / 打分 | `Bars`（合成） + `rps_daily` | 调用方 | 不涉及 | 无 | 未版本化 | 缺值返回 None | PARTIAL |
| 交易模拟 | `trade_sim.py` | 回测 | 执行 raw；信号 `RAW_APPROX` 或 `ADJUSTED` | 调用方 | 不涉及 | 无 | 模型版本字符串 | 不可估值进 `unvaluable` | `ADJUSTED`/`RAW_APPROX` |

## 2. 一致性核查

| 检查项 | 结论 |
| --- | --- |
| RPS 算法版本是否贯穿生成、读取、缓存、报告 | **部分**：计算只有一份，但 `rps_daily` 无版本列；`rps_versioning.RpsVersion` 为外部契约，报告未强制携带 |
| 是否存在旧 RPS 混版本/孤儿日期进入消费者 | **已设闸门**：`data_quality.rps_day_status`（orphan/no_rps60/partial），但仅在调用方主动调用时生效 |
| breadth 日期是否按交易日历 | **是**：`sector_strength._sector_days` 从 `sector_daily` 按交易日倒序取；不对齐时返回 `sector_stale` |
| 指数/板块最近交易日缺口是否造成错位 | **有显式状态**：`coverage_flags` 返回 `sector_actual_date` 与 `sector_stale`，不静默对齐 |
| 板块 taxonomy / sector identity 是否一致 | **部分**：`taxonomy` 参数受 API 校验；`stock_basic.industry`（三级路径）与 `limit_pool.industry`/`stock_concept` 不是一套分类，已注明不可混用 |
| 当前板块快照是否被当成历史成分 | **未发现**：广度只在 manifest 完整时给出，且不向前回填 |
| 趋势特征是否混用 raw / synthetic / verified | **未发现逐字段混用**；全部为 synthetic，且已在 `Bars` 标记 |
| data revision 改变后研究缓存是否失效 | **未接线**：进程内 TTL 缓存按库绑定 + 日期，不读 `data_revision`；特征缓存契约已就绪 |

## 3. 关键风险

1. RPS 与板块强度都依赖 `pct_chg` 复利，而不是官方复权因子；口径一致，但**不满足 G9-PRICE**；
2. `rps_daily` 只存扫描跑过的日期，历史回补依赖人工触发，覆盖率不能自动保证；
3. 板块成员覆盖约 60 交易日（M6.7 实测，本阶段未重测），广度结论不能外推；
4. 形态与趋势模型没有算法版本字符串，输入变化时缓存/报告无法自动失效。

## 4. 建议（不在本阶段实施）

- 在 `rps_daily` 旁路记录 `RpsVersion.version_id`，读取时校验一致；
- 研究报告强制输出 `CALC_VERSION` / RPS 版本 / universe revision / `known_at`；
- 把 `build_feature_cache_key` 接入特征级缓存；
- 板块成员回补后，重算广度并更新覆盖说明。
