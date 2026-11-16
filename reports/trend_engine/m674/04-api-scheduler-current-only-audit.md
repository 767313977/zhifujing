# M6.7.4 B4：API 当前页与调度任务边界审计

## 1. 关键发现：`N/A_CURRENT_ONLY` 分类过宽

M6.7.3 把 API 当前页与调度任务统一标为 `N/A_CURRENT_ONLY`。现场 AST 枚举发现
**31 个 API 端点接受历史日期参数**（`alias="date"` 或 `as_of`），例如：

- `api/patterns.py`：`/preview`、`/hits`、`/track/detail`、`/summary`；
- `api/pools.py`：`/rps`、`/first-board`、`/sector-rps*`、`/sector-stock`；
- `api/stock.py`：`/{code}/research-context`（`as_of` + cutoff）；
- `api/sector.py`：`/theme-search`（`as_of`，只向过去解析）。

这些端点读取的是「当前研究库里的历史行」，**没有 PIT / 历史 universe 守卫**，
但它们只做展示，不产出研究结论，也没有写报告/CSV 的路径。因此本轮把它们的
分类修正为 **`DISPLAY_HISTORICAL`**，并保留矩阵：
`04-current-only-entrypoint-matrix.csv`（31 行）。

## 2. 边界证明

| 要求 | 证据 |
| --- | --- |
| 不 import 研究栈 | 所有 `api/*.py` 均无 `research_backtest` / `pit_guard` / `artifact_manifest` / `adjustment_evidence` |
| 不暴露 research_mode / known_at / universe_revision | AST 全量枚举为 0 |
| `as_of` 只在两个展示端点 | `theme_search` / `stock_research_context_view`，均带 cutoff 或只向过去解析 |
| 不写正式产物 | 无 `write_artifact` / `require_formal_manifest` |
| 调度任务不跑研究 | `scheduler.py`、`scan_*.py`、`collect_*.py` 无 `research_backtest` / `run_signals` |
| 补跑不伪造 as_of | 调度器使用 `misfire_grace_time` / `coalesce`，不构造历史时点 |
| 缓存不能冒充当前 | 展示缓存键含交易日/日期，过期即 miss；研究缓存另用 revision 身份 |

## 3. 与“不得接受历史 as_of”的冲突处理

任务书要求 current-only 入口不得接受历史参数，但：

1. 这些端点是**公开 API**，M6.7.3 已上线，删除/拒绝 `date` 会改变公开行为；
2. 任务书同时禁止修改公开 API schema/endpoint/header；
3. 它们不产出研究结论，风险等级是「展示口径」而非「研究准入」。

因此本轮采用**分类修正 + 回归测试 + 文档**，不做行为变更。若未来要彻底收紧，
需要单独的 API 兼容性提案（会影响前端所有日期切换控件）。

## 4. 测试

`tests/test_m674_current_only_boundary.py`（7 项）：

- API 不引用研究栈；
- 不暴露 `research_mode` / `known_at` / `universe_revision`；
- `as_of` 仅在 allowlist；
- 31 个历史展示端点必须出现在矩阵中，且 `artifact_output=none`；
- scheduler 无研究入口/不伪造 as_of；
- 当前扫描 job 不 import 研究库；
- API 不写正式产物。

## 5. 结论

- 当前页/调度 = `DISPLAY_HISTORICAL` 或 `N/A_CURRENT_ONLY`，**不产出正式历史研究**；
- 真正的研究入口只有 `research_backtest.run_signals`（服务级准入）+ 两个 CLI；
- 未修改任何 API schema/endpoint/响应头/version。
