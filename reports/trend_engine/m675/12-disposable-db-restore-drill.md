# M6.7.5 B12：Disposable DB 恢复演练

测试：`test_m675_revision_preflight_security.py::test_full_disposable_drill`
DB：`tmp_path/m675_drill.db`（一次性；未触碰四个原始库）

## 演练步骤与结果

| # | 步骤 | 记录 | 结果 |
| --- | --- | --- | --- |
| 1 | preflight（未安装） | exists=true, ready=false | PASS |
| 2 | backup | `m675_drill.backup.db` + SHA256 | PASS |
| 3 | install | schema fingerprint 变化；status ready | PASS |
| 4 | DML | revision=1 | PASS |
| 5 | cache invalidation | revision 变化 → 缓存键变化 | PASS |
| 6 | WAL checkpoint（仅 disposable） | `wal_checkpoint(FULL)` | PASS |
| 7 | backup restore（复制备份） | SHA256 与备份一致 | PASS |
| 8 | post-restore verification | 备份早于安装 → ready=false | PASS |
| 9 | rollback | uninstall → ready=false | PASS |
| 10 | reinstall | ready=true，revision=0 | PASS |
| 11 | duplicate install | 幂等，revision=0 | PASS |
| 12 | 触发器缺失 | ready=false；重装恢复 | PASS |
| 13 | revision 行损坏 | ready=false（fail closed） | PASS |
| 14 | schema drift | install 前后指纹不同 | PASS |
| 15 | 备份文件校验 | SHA256 一致 | PASS |

## 结论

- disposable DB 上安装/回滚/恢复/重复安装/损坏检测全部通过；
- 备份恢复后 revision 从备份点继续，不会与回滚后的数据混用；
- **未在任何现有研究库执行**；未安装到 staging；
- 真实环境安装仍需 B12 审批包 + 用户批准。
