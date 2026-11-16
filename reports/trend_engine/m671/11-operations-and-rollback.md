# M6.7.1 B11：运维与回滚

## 1. 本阶段变更的运维性质

- **纯代码 + 报告 + 测试**：无数据库 migration、无 schema 变更、无数据写入；
- 未调用任何真实供应商，未产生费用；
- 未修改四个原始库、M6.4 staging、M6.5/M6.6 staging；
- 未 push / PR / merge / Tag / 部署。

因此回滚 = 代码回滚，不涉及数据库恢复。

## 2. 变更清单（可回滚单位）

| 类别 | 文件 |
| --- | --- |
| 新增模块 | `backend/app/services/trend_engine/security_status.py`、`universe.py` |
| 扩展模块 | `pricing.py`、`data_contracts.py`、`cache_identity.py`、`budget_guard.py` |
| 兼容改动 | `patterns.py`（改名 + 元数据 + 弃用包装） |
| 消费者导入 | `api/stock.py`、`services/pools.py`、`services/research_screen.py`、`services/stock_phase.py`、`services/trend.py`、`jobs/intraday_b1.py`、`jobs/scan_patterns.py`、`scripts/backtest_patterns.py` |
| 测试 | `tests/test_m671_*.py`（7 个文件） |
| 报告 | `reports/trend_engine/m671/` |

## 3. 回滚步骤（按风险从低到高）

1. **只回滚消费者导入**：把 `build_return_chain_bars as build_bars` 改回 `build_bars` —— 行为等价，仍可用；
2. **只回滚 `patterns.py`**：恢复原函数名与文档；`Bars` 多出的两个默认字段可保留（向后兼容）；
3. **回滚新增模块**：删除 `security_status.py` / `universe.py` 与其测试；生产无引用；
4. **回滚扩展模块**：`pricing.py` / `data_contracts.py` / `cache_identity.py` 的追加段删除即可，旧函数未改；
5. **整体回滚**：`git revert <m671 commit>`（不使用 reset/rebase，不修改 M6.7 冻结提交）。

> 禁止：`git reset --hard`、`git checkout --` 覆盖用户未提交文件、删除 `migration-report.json`。

## 4. 已知遗留与副作用

| 项 | 说明 |
| --- | --- |
| `reports/s6/s62/migration-report.json` | 全量测试会重写（既有行为），**不提交** |
| `reports/trend_engine/m66/08-m66-branch-push-acceptance.md` | 既有未跟踪文件，**不处置** |
| `budget_guard.py` | 仅把 `PermissionError` 纳入重试，修复 Windows 并发偶发失败；超时仍 fail closed |
| 弃用警告 | 仍调用 `build_bars` 的测试/外部代码会看到 `DeprecationWarning`，不影响运行 |

## 5. 运行期开关

| 开关 | 作用 | 默认 |
| --- | --- | --- |
| `signal_price_mode` | 交易模拟信号域（`INVALID` 拒绝运行） | `INVALID` |
| `WARMUP_PATTERN_CACHE` | 形态缓存预热 | 见 `config.py` |
| `FUPAN_SCHEMA_MODE` | schema 模式 | 见 `config.py` |

本阶段未新增环境变量。

## 6. 监控与告警建议

- 日志出现 `DeprecationWarning: build_bars 已弃用` → 有遗留调用，安排迁移；
- 日志出现 `PriceDomainViolation` / `CacheIdentityError` → 契约被绕过，需排查；
- 报告出现 `PIT_UNVERIFIED` / `UNKNOWN` 比例上升 → 数据源或覆盖退化；
- `sector_stale=True` → 板块数据未对齐交易日，不要出结论。

## 7. Gate 保持关闭的运维要求

- G3（真实历史数据）与 G9（价格/PIT）在无授权数据时**不得**因工程完成而放行；
- 任何「已接入」声明必须附来源、版本、可得时间与样本对照；
- 真实数据接入前，研究/回测结论必须标注 `PARTIAL` / `PIT_UNVERIFIED`。
