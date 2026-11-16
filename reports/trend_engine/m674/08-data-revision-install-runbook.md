# data_revision 安装 Runbook（M6.7.4 提案，未执行）

> 本轮**没有**执行本手册中的任何写操作。四个原始研究库与所有 staging 均禁止安装。

## 1. 前置条件

1. 用户书面批准目标库（必须是隔离副本，不是 `b1_research.db` / `history.db` /
   `b2_final_snapshot.db` / `fupan.db`）；
2. 目标库文件名/目录含 `m674` 或显式 `M674_DISPOSABLE_DB=1`；
3. 停止所有写进程；
4. 全量备份：`sqlite3 <db> ".backup '<db>.pre-m674.bak'"`，并记录 SHA256；
5. 记录 `PRAGMA integrity_check` 与 `PRAGMA journal_mode`。

## 2. 预检（只读）

```
python reports/trend_engine/m674/08-data-revision-preflight.py --db <db> --json
```

预期：退出码 0（已就绪）或 2（未安装）。任何 3 = 拒绝，停止操作。

## 3. 安装

按 `08-data-revision-install-proposal.sql` 执行（只对真实存在的表执行对应段落）：
数据库缺失的表必须跳过，否则脚本会失败。

## 4. 安装后验证

```sql
SELECT count(*) FROM data_revision_meta WHERE key='db_uuid';        -- 1
SELECT domain, revision FROM data_revision ORDER BY domain;         -- 每个存在的 domain 一行
SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name LIKE 'trg_%';
```

再做一次「插入 + 回滚」验证 revision 不变、提交后 +1。

## 5. 缓存失效

- `data_revision.status()` 就绪后，`resolve_db_identity` 才能给出稳定身份；
- 安装瞬间 revision 从无到有：所有旧进程内缓存必须重启/清空；
- 不允许用 `MAX(trade_date)`、文件 mtime、`PRAGMA data_version` 代替 revision。

## 6. 回滚

1. 停止写进程；
2. 备份当前库（含 `-wal/-shm`）；
3. 执行 `08-data-revision-rollback.sql`；
4. 重启服务 → 缓存自动 fail closed（no-cache）；
5. 如回滚后要恢复旧结果，必须重新生成，不得复用回滚前缓存键。

## 7. 恢复一致性检查

- `integrity_check` = ok；
- revision 单调：恢复后的值 ≥ 备份点；
- 若备份早于安装：恢复后必须重新安装并重建基线；
- 禁止把不同文件的 revision 混用（缓存键包含文件身份）。
