# M6.7.5 B12：未来隔离研究库安装审批包（只生成，不执行）

## 1. 目标库身份核验

- 目标必须是隔离副本，**不得**是 `b1_research.db` / `history.db` /
  `b2_final_snapshot.db` / `fupan.db`；
- 文件名/目录含 `m674`、`m675`、`disposable`；或 `M675_DISPOSABLE_DB=1`；
- 预检必须返回 `ready=false`（未安装）或 `ready=true`（已就绪）；
- 记录目标库 SHA256、schema fingerprint、`db_uuid`、文件大小。

## 2. 安装前检查清单

1. 用户书面批准（目标库、时间窗口、回滚负责人）；
2. 停止所有写进程；
3. 全量备份（含 `-wal/-shm`），记录 SHA256；
4. `PRAGMA integrity_check` = ok；
5. 预检脚本通过（退出码 0/2，不能是 3）；
6. 记录当前 revision 不存在。

## 3. 预计停机/锁影响

- SQLite 写锁：安装 DDL + 触发器创建为一次事务；
- 预计毫秒级；大库可能因页缓存略长；
- 安装期间禁止并发写。

## 4. DDL / Rollback

- 安装：`reports/trend_engine/m674/08-data-revision-install-proposal.sql`
- 回滚：`reports/trend_engine/m674/08-data-revision-rollback.sql`

## 5. 安装后检查

```sql
SELECT count(*) FROM data_revision_meta WHERE key='db_uuid';   -- 1
SELECT domain, revision FROM data_revision ORDER BY domain;    -- 每个存在 domain 一行
SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name LIKE 'trg_%';
```

再做一次「插入 + 回滚」验证 revision 不变、提交后 +1。

## 6. revision 初始值

- 每个存在的 domain 初始 0；
- 不存在的表不建行/不建触发器；
- 安装后第一次业务写入从 1 开始。

## 7. 缓存清理

- 安装/回滚后重启所有 worker；
- 进程内缓存必须清空；
- 不允许用 mtime/MAX(trade_date) 代替 revision。

## 8. 失败恢复

- 安装失败：事务回滚，库保持原状；
- 部分触发器缺失：重新执行安装（幂等）；
- revision 行损坏/缺失：`status()` 返回 unverifiable，no-cache；
- 恢复备份：按备份点继续，禁止混用不同文件的 revision。

## 9. 操作审批表

| 项 | 值 |
| --- | --- |
| 目标库 | 待填 |
| 备份 SHA256 | 待填 |
| 执行人 | 待填 |
| 批准人 | 待填 |
| 时间窗口 | 待填 |
| 回滚命令 | 08-data-revision-rollback.sql |
| 验收人 | 待填 |

**本轮未执行；以上均为待批准模板。**
