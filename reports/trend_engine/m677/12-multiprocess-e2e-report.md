# M6.7.7 B12：多进程 E2E 报告

- 测试：`tests/test_m677_multiprocess_e2e.py`（**24 passed**）
- 矩阵：`12-multiprocess-e2e-matrix.csv`
- 数据：全部 synthetic；不作为 G3/G9 证据

## 1. 链路

```
API route registry → shadow gateway → cache policy/identity → synthetic data
→ diagnostic_id → typed result → SqliteJobStore → artifact manifest
→ KeyProvider → Replay Ledger
```

## 2. 真实多进程点

| 场景 | 方式 |
| --- | --- |
| 01 同任务并发 | 2 个 `scripts/m677_job_worker.py` 子进程 |
| 02 同 cache key | 2 个独立 Python 进程计算键 |
| 07 worker 崩溃 | 子进程 `os._exit(17)` |

其余场景在单进程内验证模块契约；多进程专项另见 B2（scheduler）与 B11（ledger）。

## 3. 关键不变量

- 同 key 同 payload 只产生 1 个 job；
- 终态不可被覆盖；失败不返回成功；
- PIT 缺 revision 拒绝；共享缓存缺 identity 拒绝；
- shadow 异常/sink 异常不改变响应；
- artifact 篡改/重放可识别；key revoke 拒绝；
- route drift 可检测；unknown status fail closed。

## 4. 限制

- 不验证真实 HTTP 服务器 / 多机部署；
- 不验证 G3/G9；
- 不宣称生产 scheduler/ledger 可用。
