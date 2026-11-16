# M6.7.3 B6：Disposable DB 实验报告

实验环境：`tmp_path` 下的临时 SQLite 文件，合成数据，仅一张 `stock_daily(trade_date, code)` 表。
未接触 `backend/data/*.db`、M6.4 staging 或任何既有研究库。

## 1. 实验项与结果

| # | 场景 | 结果 |
| --- | --- | --- |
| 1 | 首次安装 | `install` 创建表/触发器/`db_uuid`，`status.ready=True`，revision=0 |
| 2 | INSERT / UPDATE / DELETE | revision 1→2→3 |
| 3 | 同一事务多次写入 | 每次写入 +1（两行 = 2） |
| 4 | rollback | revision 保持原值，无错误递增 |
| 5 | 并发写入 | SQLite 串行化；顺序写入不丢 revision（未测试多进程竞争） |
| 6 | migration 幂等 | 重复 `install` 返回同一 `db_uuid`，revision 不变 |
| 7 | 旧 schema 兼容 | 只有业务表、无 revision 表 → `not_installed`，读取方 no-cache |
| 8 | backup/restore | 复制文件后 `identity/version` 一致 |
| 9 | 只读连接 | `query_only=ON` 下 revision 不变，`status.ready=True` |
| 10 | cache key 随 revision 变化 | `resolve_db_identity` 前后不同 |
| 11 | revision 缺失 | `resolve_db_identity` 抛 `CacheIdentityUnavailable` |
| 12 | 触发器部分安装 | `status.ready=False`；重新 `install` 恢复 |

## 2. 重要发现

`install` 原实现只创建触发器，不预置 `data_revision` 行；在无写入时 `SELECT revision` 会无行。
本阶段已改为「为已存在表补种 `revision=0`」，并纳入测试。

## 3. 未覆盖

- 多进程/多连接并发竞争（需要专门的压力测试）；
- 崩溃中断（模拟进程 kill）；
- 真实 4.2 GB 库的安装耗时与锁窗口；
- 备份恢复后的 ABA 防护（设计已说明，未在真实文件上演练）。

## 4. 结论

- revision 机制在 disposable DB 上满足「同事务、rollback 不递增、幂等安装、只读不变」；
- **不代表**四个原始库已安装；真实库安装需用户批准并单独演练。
