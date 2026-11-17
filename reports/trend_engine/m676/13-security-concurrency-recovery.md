# M6.7.6 B13：安全、并发、恢复与兼容性

- 测试：`tests/test_m676_runtime_security_chaos.py`（**26 passed**）
- 兼容矩阵：`13-compatibility-matrix.csv`（20 项）
- 未连接真实供应商、生产库或生产配置

## 1. API / 缓存

| 场景 | 结果 |
| --- | --- |
| 键碰撞 | 200 组不同参数 → 200 个不同键 |
| 跨股票 / 跨日期 | 键互不相同；旧值不命中新键 |
| revision 降级 | rev-2 缓存不会被 rev-1 复用 |
| 空时区 | `CacheIdentityError` |
| 大日期范围 | 键长度固定 64 hex（不随范围膨胀） |
| 未登记端点 | `UNKNOWN_UNVERIFIED`，allowed=false |
| 诊断字段漂移 | 记录字段集合逐字断言（新增/删除字段会失败） |
| 诊断注入 | 参数值不回显；malformed 只标记 `MALFORMED_DATE` |
| shadow 异常隔离 | B5/B12：响应不变；记录 `SHADOW_EVALUATION_FAILED` |

## 2. Scheduler

| 场景 | 结果 |
| --- | --- |
| 并发 stale recovery + claim | 恰好 1 个 worker 成功，其余 `ClaimLost/IllegalTransition` |
| 取消 vs 成功竞争 | 终态唯一；成功优先，取消只置请求位 |
| 不同 job_type 同参数 | 幂等键不同，产生两个 job |
| 时钟偏移（now < lease） | 不误恢复 |
| stale 上下文 | recovery 后 `original_context_json` 不变 |
| 重复投递 / DB lock / worker crash | B3/B12 覆盖 |

## 3. Artifact

| 场景 | 结果 |
| --- | --- |
| key spoofing | 用错误密钥计算签名 → verify=False |
| rotation 竞争 | 旧签名仍验证成功，不抛错 |
| manifest/artifact 替换 | `ARTIFACT_CONTENT_MISMATCH` |
| 部分写（缺 sidecar） | `SIDECAR_MISSING` |
| 路径穿越 | `ManifestError` |
| symlink | `ManifestError`（环境支持时） |
| 并发写同路径 | 路径锁串行，最终文件可验证 |
| ledger 回滚/损坏 | `LedgerIntegrityError` |

## 4. CLI / Status

| 场景 | 结果 |
| --- | --- |
| 未知状态 | 退出码 3；`describe` 抛 `UnknownStatus` |
| 授权/参数映射 | 5 / 2，不降级为 3 |
| 异常不被吞 | 返回 2，stderr 含原始消息 |
| 嵌套 Python 调用 | 返回 int，不 `sys.exit` 宿主 |
| stdout/stderr | 成功 → stdout；失败 → stderr |
| PowerShell / CMD 传播 | B8 子进程测试通过 |
| legacy 回归 | 未接 allowlist 的 119 个脚本未改 |
| feature flags | 空 / 0 / false → 全部关闭 |

## 5. 兼容性结论

`13-compatibility-matrix.csv` 20 项全部 PASS：

- API body / status / headers / endpoint 集合不变；
- Gateway 仍 shadow-only，无强制拦截；
- CLI 仅 allowlist 变更；
- scheduler 生产代码零修改；
- artifact 默认验证与旧文件读取不变；
- 缓存旧键不会污染新键；
- 模型与四个原始库由 B15 最终核验。

## 6. 未覆盖 / 限制

1. 未做真实多进程 / 多 worker 压测；
2. 未在 Linux 上验证 symlink / CMD（仅 Windows PowerShell/CMD）；
3. 未做操作系统级时钟漂移注入（仅逻辑时间偏移）；
4. 不声称生产环境同样安全，生产启用仍需审批。
