# M6.7.7 B13：故障注入与混沌最终报告

- 测试：`tests/test_m677_runtime_chaos.py`（**14 passed**）
- 故障目录：`13-chaos-fault-catalog.csv`（18 项）
- 恢复结果：`13-chaos-recovery-results.csv`
- 路径守卫：`backend/app/services/trend_engine/disposable_guard.py`

## 1. 安全边界

`assert_disposable_path()` 拒绝：

- 四个原始库文件名；
- `backend/data/**`；
- symlink；
- hardlink（nlink > 1）；
- SQLite URI / 查询串；
- 不在系统临时目录（或显式 allowed_root）下的路径。

所有 chaos 测试只使用 `tmp_path`；无任何真实库连接。

## 2. 结果摘要

| 类别 | 结果 |
| --- | --- |
| 进程崩溃 / 事务回滚 | PASS |
| DB busy / locked | PASS（显式 StoreBusy） |
| DB 损坏副本 | PASS（StoreCorrupted） |
| 缓存旧值 | PASS（miss） |
| sink 失败 / disconnect / 慢流 | PASS（响应不变） |
| 时钟偏移 / lease 过期 | PASS |
| ledger 中断 / 旧恢复 | PASS |
| key revoke / unknown status | PASS |
| 部分写入 / 磁盘失败 | PASS（无残留） |

无“错误 PASS”、无数据丢失、无需人工介入（除旧账本恢复需人工确认 head）。

## 3. 未覆盖 / N/A

- F06 “cache backend timeout”：当前缓存是进程内 dict，无独立后端；
  如有 Redis 等外部后端需另行注入；
- 未做真实磁盘满盘（用受控写入异常模拟）；
- 未做 OS 级 SIGKILL 时序扫描（只做确定性 kill 点）。

## 4. 结论

chaos 通过**不等于**生产高可用；只是证明本地 disposable 路径
在已知故障下 fail closed、可恢复、无静默成功。
