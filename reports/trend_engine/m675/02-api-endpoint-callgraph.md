# M6.7.5 B2：API 端点调用链证据

## 1. 追踪方法

不启动服务、不请求网络，全部基于只读 AST：

1. 扫描 `backend/app/api/*.py` 的 `@router.<method>` 注册；
2. 解析函数签名（参数名、注解、默认值、`alias`）；
3. 在函数体内收集调用名与接收者；
4. 对 `from app.services import X` / `from app.services.X import Y` 解析到实际模块；
5. 读取 service 模块的 AST/源码，收集模型类名与原生 SQL 的 `FROM/JOIN` 表名；
6. 一跳追踪同文件 helper 函数；
7. 无法直接追踪时退化为同文件模型集合，并标注 `MODULE_FALLBACK`。

脚本：`scripts/m675_api_inventory.py`（只读）。
矩阵：`02-api-route-inventory.csv`（156 行）。

## 2. 典型链路

| 端点 | 调用链 | 实际数据 |
| --- | --- | --- |
| `GET /api/patterns/hits` | `hits` → 同文件 `_hits_window` / `_trend_templates` → `trend.load_bars` / `patterns` | `pattern_hit`、`stock_daily`、`rps_daily`、`stock_universe`、`trade_calendar` |
| `GET /api/pools/rps` | `rps` → `pools.rps_board` | `rps_daily`、`sector_daily`、`sector_member`、`stock_daily` |
| `GET /api/sector/theme-search` | `theme_search` → `theme_intersection.search` | `limit_pool`、`sector_basic`、`sector_member` |
| `GET /api/stock/{code}/research-context` | `stock_research_context_view` → `stock_research_context.build` | `stock_daily`、`stock_basic`、`sector_member`、`trade_calendar` 等 |
| `GET /api/quality/overview` | `overview` → `data_quality.overview` | 质量诊断表（只读） |
| `GET /api/journal/suggest` | `suggest_reason` → `PatternHit` / `StockConcept` / `StockDaily` | 形态命中、题材、日线 |
| `GET /api/sector/ranking` | `ranking` → 同文件 `_compound_returns` / `_limit_up_by_board` | `sector_daily`、`limit_pool`、`stock_concept` |
| `GET /api/auction` | `auction_list` → `_summary` / `_metrics` / `_industry_by_code` | `auction_snapshot`、`stock_daily`、`limit_pool` |
| `GET /api/limit/pool` | `limit_pool` → `_boards` / `_reasons` / `_build_ladder` | `limit_pool`、`limit_reason`、`stock_concept` |
| `GET /api/admin/kline/recent` | `kline_recent`（运维只读） | 行情表（只读） |

## 3. 关键事实

1. **没有端点 import `research_backtest` / `pit_guard` / `artifact_manifest`**，
   因此 API 层不存在正式研究产物路径。
2. **没有任何端点接收 `known_at` / `research_mode` / `universe_revision`**。
3. `as_of` 只出现在两个端点：`sector.theme_search`、`stock.stock_research_context_view`，
   均只向过去解析或带 cutoff，仍无 PIT 证据。
4. 全部 50 个历史端点都最终读取本地 SQLite 的历史行；没有“日期参数被静默忽略”的端点
   （`date_param_used=no` 为 0）。
5. 历史回看依赖**当前库的当前股票池与当前名称**，因此天然带幸存者偏差；
   这不是 PIT，不能用于正式研究结论。

## 4. B2 结论

- 真实历史展示端点 = **50**，不是 31；M6.7.4 的 AST 枚举漏掉了 `trade_date`/`day`。
- 50 个端点全部为 `HISTORICAL_RAW_DISPLAY`。
- 156 个端点中 106 个为 `CURRENT_SNAPSHOT_ONLY`。
- 没有 `HISTORICAL_PIT_DISPLAY`，也没有 `FORMAL_RESEARCH` 端点。
