# M6.7.4 B12：安全、性能与回归

## 1. 安全

`tests/test_m674_security_performance.py` + B3/B8 测试覆盖：

| 项 | 结果 |
| --- | --- |
| 未授权 Provider purpose/storage/dataset | 拒绝（AuthorizationError） |
| FakeProvider 网络 | 无网络导入，`capabilities.network=False` |
| 预算 0 | `BudgetExceeded`，调用前拒绝 |
| 日志/模块 token、Bearer、私钥字面量 | 新模块扫描为 0 |
| artifact manifest 含绝对路径 | 拒绝（`ManifestError`） |
| 预检脚本拒绝四个原始库 | 是（即使设置 `M674_DISPOSABLE_DB=1`） |
| 预检脚本拒绝 M6.4 staging | 是（路径段 `m64_staging`） |
| 生产路径标识被普通配置覆盖 | 不允许：受保护库名优先于环境变量 |
| schema 不匹配 | fail closed（manifest / provider payload） |

## 2. 性能（BASELINE_UNAVAILABLE）

M6.7.3 没有可复现的微基准，故**不做比例对比**，只设数量级上界（本机实测远低于上界）：

| 操作 | 次数 | 上界 |
| --- | --- | --- |
| PIT guard 判定 | 5,000 | < 3s |
| manifest 构造 | 500 | < 5s |
| cache identity 构造 | 1,000 | < 5s |
| volume/amount accessor | 2,000 对 | < 2s |

**没有通过跳过正确性检查换性能**：accessor 增加的是 NaN 掩码与 `isfinite` 检查；
守卫增加的是内部重算。

## 3. 回归

本轮全量测试覆盖既有保护项（T+1、涨跌停/停牌、费用、整手/仓位、前视、
已实现/未实现分离、账本恒等、价格域不变量、量额掩码、研究准入、缓存身份）。
新增测试的专项回归：

- 价格域 UNKNOWN → 拒绝研究；
- volume mask → 低层访问器 fail closed；
- strict 无历史状态源 → 阻断；
- manifest 缺字段 → 拒绝；
- cache key 对 revision/domain/algorithm/PIT/params 敏感。

## 4. 测试执行顺序与结果

见 `12-test-matrix.csv`。全量结果：

- M6.7.4 定向：**125 passed**；
- 后端全量：**2315 passed, 4 skipped**（428.27s / 0:07:08）；
- Ruff（backend/api/jobs/tests/scripts + preflight）：**All checks passed**；
- mypy：**NOT_RUN**（未安装，未擅自安装依赖）。

全量运行中发现并修复一个真实回归：`scripts/backtest_trend_engine.slice_bars`
重建 `Bars` 时丢失 `price_domain/volume_missing/amount_missing`，导致切片后量价指标
全局不可用、Model A 无信号（`test_trend_backtest::test_scan_is_point_in_time`）。
修复后全量通过；这是「mask 在切片后必须一致」的直接证据。

## 5. 副作用记录

- 全量测试会修改 `reports/s6/s62/migration-report.json`（M6.6 起既有）；
  按任务书保留，不还原、不提交。
- 未产生新的未跟踪文件（除本轮 m674 交付物）。
