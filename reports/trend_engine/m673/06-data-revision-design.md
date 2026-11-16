# M6.7.3 B6：data_revision 设计

**状态：仅 disposable DB 预演，未在四个原始库或任何 staging 安装。**

## 1. 存储与粒度

- 表 `data_revision(domain TEXT PRIMARY KEY, revision INTEGER NOT NULL)`；
- 表 `data_revision_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)`，至少含 `db_uuid`；
- 粒度：逻辑数据集（`stock_daily / stock_basic / stock_universe / trade_calendar / rps / sector_daily / sector_member / backfill_manifest`）；
- 多表同域（如 RPS 只有一张表）共享一个 revision；不同域互不影响。

## 2. 事务与并发

- 触发器与业务写入同一事务：INSERT/UPDATE/DELETE 各自 `revision = revision + 1`；
- rollback 会回滚 revision，不会留下“失败事务递增”；
- SQLite 写锁串行化，单条 UPDATE 原子 +1；不丢 revision；
- 读连接（`PRAGMA query_only=ON`）不改变 revision。

## 3. 失败与恢复

| 场景 | 行为 |
| --- | --- |
| revision 表缺失/触发器部分安装 | `status.ready=False` → 调用方 no-cache（fail closed） |
| `db_uuid` 缺失 | no-cache |
| 数据库文件不可 stat | `unverifiable` → no-cache |
| 备份恢复 | `db_uuid + revision` 随文件一起恢复；若恢复旧备份，revision 回到旧值 → 旧缓存可能命中（ABA） |
| ABA 防护 | 恢复备份后必须提升 revision 基线（`UPDATE data_revision SET revision = revision + 1`）或清空缓存，禁止直接使用 |

## 4. 迁移与兼容

- `install(session)` 幂等：缺表补表、缺触发器补触发器、为已存在表补种 `revision=0`；
- 旧库（无表）→ `not_installed`，读取方 no-cache，不报错；
- 回滚 DDL 只删 revision 基础设施，不动业务数据；
- 不使用 wall-clock / mtime / `MAX(trade_date)` 作为 revision。

## 5. 文件

- [06-data-revision-proposal.sql](06-data-revision-proposal.sql)
- [06-data-revision-rollback.sql](06-data-revision-rollback.sql)
- 实验报告：[06-disposable-db-experiment-report.md](06-disposable-db-experiment-report.md)
- 测试：[tests/test_m673_data_revision_disposable_db.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m673_data_revision_disposable_db.py)
