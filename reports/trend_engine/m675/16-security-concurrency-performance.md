# M6.7.5 B16：安全、并发与性能

测试：`tests/test_m675_api_security_chaos.py`（9 项）
矩阵：`16-attack-and-chaos-matrix.csv`

## 1. 安全

| 场景 | 结果 |
| --- | --- |
| 缓存键碰撞（endpoint/code/date/mode/timezone） | 5 维全部区分 |
| 日期极值（1900 / 2999） | raw display 允许但 formal=false |
| timezone 混淆 | 键不同 |
| manifest traversal / symlink | 拒绝 |
| provider 授权绕过 | AuthorizationError |
| 预检保护名单绕过 | 即使 env=1 仍拒绝 |
| 未登记状态 | 非 0，fail closed |

## 2. 并发与故障

| 场景 | 控制 | 结果 |
| --- | --- | --- |
| 并发缓存键构造 | 纯函数 + 排序序列化 | 4 线程 × 200 次稳定 |
| artifact 并发写 | 路径级写锁 + 原子替换 | 6 线程无异常，最终可校验 |
| 写入中断 | 删除临时/半成品 | 不留 artifact |
| sidecar 缺失/损坏 | verify flags | 检测 |
| SQLite 并发 | WAL + busy_timeout（B8） | 累加正确 |
| partial response / timeout | 内部纯函数无网络 | NOT_APPLICABLE |

## 3. 性能

在 disposable fixture 上测（无 M6.7.4 微基准 → **BASELINE_UNAVAILABLE**）：

| 操作 | 次数 | 上界 | 结果 |
| --- | --- | --- | --- |
| Gateway 策略判定 | 5,000 | <3s | PASS |
| 缓存键构造 | 5,000 | <3s | PASS |
| 状态映射 + 摘要 | 10,000 | <3s | PASS |

没有通过跳过质量检查换性能；未编造提升比例。

## 4. 未覆盖

- 真实 HTTP 超时/取消（本轮不改 API 行为）；
- 分布式锁（单进程写锁足够当前部署）；
- 生产密钥管理（见 B11）。
