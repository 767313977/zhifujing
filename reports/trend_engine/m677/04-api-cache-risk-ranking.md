# M6.7.7 B4：API Cache 风险排序

| 排名 | 风险 | 级别 | 影响 | 当前处置 |
| --- | --- | --- | --- | --- |
| 1 | fingerprint 对“同日期同行数、值被改写”不敏感 | P1 | 可能返回旧值直到 TTL | 保留 TTL；文档明确非 revision；未来接 revision 再升级 |
| 2 | 9 个已迁移点仍使用进程内缓存，多 worker 各自一份 | P2 | 内存放大 / invalidation 不跨进程 | 记录；不引入 Redis（需授权） |
| 3 | `patterns._TREND_CACHE` 曾无 query mode / as_of | P2（已修） | 历史/当前键可能重叠 | 已改为 HISTORICAL_RAW_DISPLAY + as_of |
| 4 | `stock_phase` 缓存在历史 hits 下展示最新阶段 | P2 | 语义不一致（非缓存污染） | 保持既有行为，报告标注 |
| 5 | 服务层 etf 缓存无 schema envelope | P2 | 旧对象可能被新代码误读 | 键含日期；本轮未改，留待统一 |
| 6 | daily fingerprint 查询本身有成本（COUNT/MAX） | P3 | 每次请求多一次索引查询 | 实测可接受；性能见 B9 |
| 7 | 旧格式缓存条目在部署后首次请求会 miss | P3 | 一次冷启动 | 预期行为 |
| 8 | 缓存 key 使用 `id(bind)` 区分测试库 | P3 | 进程重启后 id 可能复用 | 键还含 fingerprint/日期，不产生错误命中 |

## 结论

- 没有发现可复现的跨 symbol / 跨日期污染；
- 最高风险是 fingerprint 的语义强度，而不是键遗漏；
- 所有“未迁移”项均有源码或测试证据，不存在仅凭文字理由的项。
