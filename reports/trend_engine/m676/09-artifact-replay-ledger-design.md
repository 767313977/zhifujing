# M6.7.6 B9：Artifact Replay Ledger 设计

- 实现：`backend/app/services/trend_engine/artifact_ledger.py`
- 测试：`tests/test_m676_artifact_replay_ledger.py`（14 passed）
- 存储：disposable SQLite；**未接生产账本**

## 1. 表结构

`ledger_entries`（append-only）：

| 字段 | 说明 |
| --- | --- |
| `sequence` | `INTEGER PRIMARY KEY AUTOINCREMENT` |
| `artifact_id` | 业务产物 ID，`UNIQUE` |
| `manifest_hash` | manifest 规范哈希 |
| `artifact_hash` | 产物内容哈希 |
| `key_id` | 签名 key（无密钥材料） |
| `signature_algorithm` | `HMAC-SHA256` / `SHA256` |
| `created_at` | 产物创建时间（显式传入或登记时间） |
| `accepted_at` | 账本接受时间 |
| `acceptance_context` | 验收上下文（短标识） |
| `previous_entry_hash` | 前一条 `entry_hash`，首条为 `GENESIS` |
| `entry_hash` | 本条链哈希（排除 sequence/entry_hash） |
| `schema_version` | 1 |

辅助表：

- `ledger_schema_meta`：schema_version；
- `ledger_meta`：`head_sequence` / `head_hash`。

触发器：`ledger_no_update` / `ledger_no_delete` 直接 `RAISE(ABORT)`。

## 2. 语义

| 操作 | 结果 |
| --- | --- |
| 首次 `register` | 追加一条，`created=True` |
| 同 id + 同 manifest/artifact hash | 返回原记录，`created=False`（幂等） |
| 同 id + 不同 hash | `LedgerConflict`，不覆盖 |
| `verify` 未登记 | `registered=False, accepted=False, replay=False` |
| `verify` 完全一致 | `registered=True, accepted=True, replay=True`（重复提交） |
| `verify` 哈希不一致 | `accepted=False, replay=True, reason=HASH_MISMATCH` |

`replay=True` 表示“该 artifact 已经出现过”；一次性产物应把 `replay` 视为拒绝，
长期产物只把它当“已登记”。

## 3. 完整性

- `verify_chain()` 检查：sequence 连续、previous hash 链、每条 entry_hash、head 一致；
- `TAIL_ROLLBACK`：`head_sequence != len(entries)`（尾部被删）；
- `HEAD_HASH_MISMATCH`：head 与最后一条不一致；
- 打开账本时自动 `verify_chain()`，失败抛 `LedgerIntegrityError`；
- 文件非 SQLite / schema 不符 / `quick_check` 失败 → `LedgerCorrupted`；
- locked / busy → `LedgerUnavailable`。

## 4. 攻击场景与覆盖

| 场景 | 行为 | 测试 |
| --- | --- | --- |
| 重复提交 | 幂等，不新增 | `test_first_registration_and_idempotent_repeat` |
| 同 id 不同 hash | 拒绝 | `test_same_artifact_id_different_hash_conflicts` |
| 旧 manifest 重放 | `verify` 返回 replay | `test_verify_distinguishes_...` |
| 记录 UPDATE | trigger 拒绝 | `test_update_and_delete_are_blocked_by_triggers` |
| 记录 DELETE | trigger 拒绝 | 同上 |
| 链哈希篡改 | `ENTRY_TAMPERED` | `test_entry_hash_tamper_detected` |
| 尾部回滚 | `TAIL_ROLLBACK` | `test_tail_rollback_detected` |
| 账本文件损坏 | `LedgerCorrupted` | `test_non_sqlite_file_is_rejected` |
| schema 不匹配 | `LedgerCorrupted` | `test_schema_version_mismatch_is_rejected` |
| 账本不可用 | `LedgerUnavailable` | `test_missing_ledger_requires_create` |
| 并发登记同 artifact | 恰一条 | `test_concurrent_register_same_artifact_single_entry` |
| 并发登记不同 artifact | sequence 1..N | `test_concurrent_distinct_artifacts_sequences_unique` |
| 备份/恢复 | 链一致 | `test_backup_restore_keeps_chain` |
| 恢复旧快照 | 自身一致，但落后于当前 head | `test_restored_older_backup_is_detected_as_rollback` |

## 5. 与 KeyProvider 的组合

推荐验收顺序（B12 E2E 使用）：

1. `verify_artifact(path, signing_key=provider.resolve(key_id).secret)` 校验内容与签名；
2. `provider.resolve(key_id)` 处理 revoked / 过期 / unknown；
3. `ledger.verify(artifact_id, manifest_hash, artifact_hash)` 判定重放；
4. 首次通过后 `ledger.register(...)`。

账本不保存密钥，也不判断 key 状态；key 状态由 KeyProvider 负责。

## 6. 生产边界

- 未接入生产账本；
- 未迁移历史 artifact；
- 未改变默认签名验证行为；
- disposable 账本通过**不等于**生产防重放已部署。
