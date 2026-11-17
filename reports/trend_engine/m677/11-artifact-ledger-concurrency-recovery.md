# M6.7.7 B11：Artifact Ledger 并发与恢复

- 测试：`tests/test_m677_artifact_ledger_multiprocess.py`（9 passed）
- worker：`scripts/m677_ledger_worker.py`
- 环境：disposable SQLite；无生产账本、无真实密钥

## 1. 多进程结果

| 场景 | 结果 |
| --- | --- |
| 4 进程登记同一 artifact 同 hash | 恰好 1 次 created，1 条记录，链有效 |
| 2 进程登记同 id 不同 hash | 1 成功 + 1 `LedgerConflict`，不覆盖 |
| 3 进程各 10 条唯一 artifact | sequence 1..30 连续，链有效 |
| 未提交 append 被 kill | 回滚，0 条记录，链仍有效 |
| 备份后继续写 / 恢复旧快照 | 旧快照自身链有效，但落后于当前 head |
| 中间记录篡改 | `ENTRY_TAMPERED` / `LedgerIntegrityError` |
| 尾部删除 | `TAIL_ROLLBACK` |
| key revoke 与 verify | `KeyRevoked` |
| retired key 策略 | 默认允许；`allow_retired=False` 拒绝 |

## 2. 原子性

`register` 在 `BEGIN IMMEDIATE` 内完成：

1. 查重（同 id 同 hash → 返回；不同 → conflict）；
2. 读取 head hash；
3. INSERT entry；
4. 更新 `ledger_meta` head sequence/hash；
5. COMMIT。

任一步失败 → ROLLBACK；进程被 kill 时 SQLite journal 回滚未提交事务。

## 3. 恢复

- 文件头/quick_check/schema_version 校验失败 → `LedgerCorrupted`；
- 打开时自动 `verify_chain()`；
- 连续 sequence、previous hash、entry hash、head 四重校验；
- 备份恢复：
  - 恢复“当前一致快照” → 链有效；
  - 恢复“旧快照” → 该快照自身一致，但**无法仅凭文件发现它落后**；
    需要外部记录最新 head（见 threat model）。

## 4. append-only trigger 的边界

能保护：

- 普通 SQL `UPDATE` / `DELETE` 被拒绝；
- 单条/多条记录被原地改动会被链哈希发现。

不能保护：

- 攻击者 `DROP TRIGGER` 后改写（链哈希仍能发现内容变化，但可重算整链）；
- 有文件系统写权限者替换整个 DB 文件；
- 整文件回滚到旧版本（本地无外部 anchor）。

## 5. 结论

本地多进程/崩溃恢复通过；**不等于生产防重放已部署**。
生产需要外部可信 head anchor（KMS/独立审计库/对象存储 WORM），本轮未接入。
