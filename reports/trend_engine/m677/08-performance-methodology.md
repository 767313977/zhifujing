# M6.7.7 B8：性能测量方法学

## 1. 目标

把“可重复”与“快”分开：先证明测量稳定，再讨论数值。

## 2. 环境与隔离

- 每个 session 为独立 Python 进程；
- disposable SQLite / ledger 位于系统临时目录；
- 不连接研究库、staging、供应商；
- 不关闭系统杀毒/索引器，只记录机器信息；
- 报告不写个人路径/用户名。

## 3. 采样

| 项 | 规则 |
| --- | --- |
| warm-up | 每项 20 次，不计入 |
| 测量 | 每 session 每项 200 次 |
| session | 5 个独立进程 |
| setup | 不计入 measured operation |
| 冷/热 | 全部 warm；cold start 未测 |

## 4. 统计量

- median（主指标）
- p95 / p99（尾延迟）
- MAD（median absolute deviation）
- CV = MAD / median（跨 session 的 median 离散度）
- p95/p50（单 session 内尾比）

## 5. 判定规则（预先固定）

```
STABLE       = CV_across_sessions <= 0.15 且 max(p95/p50) <= 3.0
INCONCLUSIVE = 其它
```

- 不删除慢样本；
- 不挑选最好一轮；
- 不稳定就保持 INCONCLUSIVE；
- 不把 median 稳定但尾延迟大的项标成 STABLE。

## 6. 异常值

- 原始样本全部保存在 `08-performance-raw-samples.json`；
- 不剔除任何样本；
- 若需分析尾部，单独报告 p95/p99 与最大值，不修改判定。

## 7. 与门槛的关系

只有 STABLE 项才可能进入 warning-first CI 门槛（见 B9）；
INCONCLUSIVE 不进入门槛，也不作为“性能问题”结论。
