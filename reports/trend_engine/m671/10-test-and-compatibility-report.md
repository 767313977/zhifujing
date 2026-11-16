# M6.7.1 B10：测试、兼容性与确定性报告

## 1. 测试命令与结果

| 序 | 命令 | 退出码 | 结果 |
| --- | --- | --- | --- |
| 1 | `pytest -q -p no:cacheprovider tests/test_m671_*.py` | 0 | **53 passed** |
| 2 | `pytest -q -p no:cacheprovider tests/test_trend_m6*.py`（M6.1–M6.7 契约回归） | 0 | **179 passed** |
| 3 | `pytest -q -p no:cacheprovider -k "pattern or trend or pool or trade or phase or rps or sector or build_bars"` | 0 | **644 passed, 1431 deselected** |
| 4 | `pytest -q -p no:cacheprovider`（全量） | 0 | **2071 passed, 4 skipped, 50 warnings**（455.41s） |
| 5 | `ruff check backend/app tests scripts` | 0 | All checks passed |
| 6 | `mypy` | — | **NOT_RUN**（未安装，未为此新增依赖） |

环境：`.venv\Scripts\python.exe`，Windows，`-p no:cacheprovider` 禁用缓存插件。

## 2. 新增 M6.7.1 测试（53 项）

| 文件 | 数量 | 覆盖 |
| --- | --- | --- |
| `test_m671_price_domain.py` | 11 | 域默认值、因子血缘、策略拒绝、混域、展示、OHLC/因子非法、正式复权缩放 |
| `test_m671_price_domain_integration.py` | 6 | 合成链不可执行、trade_sim 三模式、展示文案 |
| `test_m671_build_bars_price_domains.py` | 4 | Bars 标记、旧名兼容、数组入口、空序列 |
| `test_m671_security_status_pit.py` | 8 | 严格 PIT、无源、available 可见性、边界、冲突、撤销、当前名称、严重度 |
| `test_m671_historical_universe.py` | 5 | included/excluded/unknown、不静默丢弃、revision、覆盖率 |
| `test_m671_cache_identity.py` | 12 | 确定性、隔离、UNKNOWN 拒绝、缺字段、未登记字段、旧键 |
| `test_m671_pit_propagation.py` | 7 | 最差质量传播、known_at、未来记录、撤销、区间冲突 |

## 3. 兼容性

| 项 | 结论 |
| --- | --- |
| 旧 `build_bars` 调用 | 仍可用；仅新增 `DeprecationWarning`，数值完全一致 |
| `Bars` 结构 | 仅新增带默认值的 `price_domain` / `price_metadata`，旧构造兼容 |
| API 响应字段 | **未新增、未删除**（`price_domain` 未进 API） |
| 指标公式 | **未修改**（`build_bars_from_arrays` 逐行保持） |
| 交易模拟账本 | **未修改**（F3/F4/F6/F7 不变量测试仍通过） |
| 数据库 schema | **未修改**，无 migration |
| 非目标模块 | 除 `budget_guard.py` 的 Windows 并发重试修复外，无无关改动 |

## 4. 确定性

- `build_feature_cache_key` 对同一输入稳定（SHA256 + 排序 JSON）；
- `build_historical_universe` 输出顺序由输入顺序决定，无集合遍历随机性；
- `trade_sim` 未引入随机性；
- `budget_guard` 并发测试连续 3 次通过（Windows 偶发 `PermissionError` 已纳入重试）。

## 5. 警告说明

全量 50 条警告中，多数是旧名 `build_bars` 的 `DeprecationWarning`（`tests/test_intraday_b1.py`、`tests/test_trend_template.py` 等既有测试）。这是**预期的兼容层提示**，不是失败；新代码不再触发。

## 6. 未覆盖 / 已知缺口

- 没有真实复权因子样本，因此 `VERIFIED_QFQ/HFQ` 只有 fixture 测试；
- 没有历史 ST/退市数据，PIT 查询只验证契约语义；
- 没有 property-based 依赖，采用固定样本/固定种子；
- 没有 mypy 结果；
- 未在隔离 worktree 中重复全量（原因见 `00-baseline-and-isolation.md`），全量副作用仅重写 `reports/s6/s62/migration-report.json`（不提交）。
