# M6.7.4 B8：data_revision 深度 disposable DB 故障注入

## 1. 边界

- 只在 `tmp_path` 下的一次性 SQLite 执行；
- **未在四个原始研究库、M6.4 staging 或任何既有研究库安装**；
- 预检脚本与 SQL 只生成提案，未执行。

## 2. 18 项故障注入结果

测试：`tests/test_m674_data_revision_fault_injection.py`（24 项，含 6 项预检）

| # | 场景 | 期望 | 结果 |
| --- | --- | --- | --- |
| 1 | transaction 写入后 commit | revision +1 | PASS |
| 2 | 写入后 rollback | 不变 | PASS |
| 3 | savepoint rollback | 只计保留行 | PASS |
| 4 | bulk import 中途失败 | 整批回滚 | PASS |
| 5 | 多连接并发写入（3×5 行，WAL） | revision = 15 | PASS |
| 6 | 写入进程异常退出 | 不留下 revision | PASS |
| 7 | migration 执行一半中断 | not_installed；重装修复 | PASS |
| 8 | 触发器缺一部分后重装 | 修复为 ready | PASS |
| 9 | WAL 模式备份 | 备份库 ready、revision 一致 | PASS |
| 10 | 备份恢复 | 版本向量一致；文件身份不同 | PASS |
| 11 | restore 后 revision 单调 | +1 | PASS |
| 12 | revision 行损坏（文本） | `unverifiable` | PASS（本轮加固） |
| 13 | revision 行缺失 | `unverifiable` | PASS（本轮加固） |
| 14 | cache key 与 revision 同步变化 | 键变化 | PASS |
| 15 | read-only 连接写入 | `OperationalError`，revision 不变 | PASS |
| 16 | 空事务 | 不递增 | PASS |
| 17 | 同事务多次 DML | 按行递增（3 行 → 3） | PASS |
| 18 | commit 失败 | 不留下虚假 revision | PASS |

## 3. 规则结论

1. **粒度**：domain 级；同一 domain 多表共享计数。
2. **同事务多次 DML**：按行递增，不按事务递增——用于缓存精确失效。
3. **空事务**：不触发、不递增。
4. **rollback / savepoint / crash**：SQLite 事务语义保证 revision 与数据一致。
5. **并发**：WAL + busy_timeout 下写锁串行化，多 writer 累加正确。
6. **备份恢复**：revision 随文件恢复；文件身份（路径/inode）不同，
   缓存键不会跨文件误命中。
7. **只读连接**：不能推进 revision。
8. **损坏/缺失行**：`status()` 返回 `unverifiable`（fail closed，本轮加固）。

## 4. 预检脚本（只读，不执行安装）

`reports/trend_engine/m674/08-data-revision-preflight.py`

- 拒绝四个原始库（按文件名）；
- 拒绝 `m64_staging` / `staging` / `research` 路径段；
- 未标记 disposable（文件名/目录需含 `m674` / `disposable` / `tmp`，
  或显式 `M674_DISPOSABLE_DB=1`）→ 拒绝；
- 打开方式 `file:...?mode=ro`，不创建缺失文件；
- 输出表/触发器/revision 行/`integrity_check` 与 `ready`；
- 退出码：0 ready、2 未就绪、3 拒绝。

## 5. 提案文件（未执行）

- `08-data-revision-install-proposal.sql`
- `08-data-revision-rollback.sql`
- `08-data-revision-install-runbook.md`

## 6. 明确未做

- 未执行任何安装 SQL；
- 未在四个原始库或 staging 建表/建触发器；
- 未把 disposable 实验结果表述为「现有库已安装 revision」。
