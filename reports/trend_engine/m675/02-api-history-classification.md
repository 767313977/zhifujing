# M6.7.5 B2：API 历史展示分类

## 1. 总览

- API 端点总数：**156**（AST 路由注册表，未启动服务）
- 历史日期参数端点：**50**
- 无历史日期参数（CURRENT_SNAPSHOT_ONLY）：**106**
- HISTORICAL_PIT_DISPLAY：**0**
- FORMAL_RESEARCH：**0**
- UNKNOWN_UNVERIFIED：**0**

> 与 M6.7.4 的 31 相比，本轮多出 19 个历史端点：sector 12、limit 5、market 2（另含 journal/quality 各 1）。M6.7.4 的 AST 枚举漏掉了 `alias="date"` 之外的 `trade_date`/`day` 参数。

## 2. 分类定义

| 分类 | 含义 | 本轮数量 |
| --- | --- | --- |
| CURRENT_SNAPSHOT_ONLY | 只读当前快照/无日期参数 | 106 |
| HISTORICAL_RAW_DISPLAY | 可读历史行，但无 known_at/revision/PIT | 50 |
| HISTORICAL_PIT_DISPLAY | 有可信 known_at/effective_at/revision | 0 |
| FORMAL_RESEARCH | 正式研究入口（必须 service guard） | 0 |
| UNKNOWN_UNVERIFIED | 无法确认语义 | 0 |

## 3. 历史端点逐项清单

| endpoint_id | method | route | 日期参数 | as_of | 数据表/来源 | 缓存 | 分类 | 证据级别 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| admin.kline_recent | POST | /kline/recent | trade_date | no | AppUser,CollectLog,IndexDaily,InviteCode,Lhb,LimitPool,MarketSentiment,SectorDaily,StockConcept,StockDaily | _coverage_cache,_invalidate_coverage_cache | HISTORICAL_RAW_DISPLAY | MODULE_FALLBACK |
| admin.patterns_scan | POST | /patterns/scan | trade_date | no | AppUser,CollectLog,IndexDaily,InviteCode,Lhb,LimitPool,MarketSentiment,SectorDaily,StockConcept,StockDaily | _coverage_cache,_invalidate_coverage_cache | HISTORICAL_RAW_DISPLAY | MODULE_FALLBACK |
| anomaly_map.industry_stocks | GET | /anomaly-map/industry | day | no | StockBasic,StockDaily,StockUniverse | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| auction.auction_list | GET | /auction | trade_date | no | AuctionSnapshot,LimitPool,StockBasic,StockDaily | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| auction.auction_anomaly_view | GET | /auction/anomaly | trade_date | no | AuctionSnapshot,CollectLog,StockBasic,StockConcept,StockDaily | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| auction.auction_boards | GET | /auction/boards | trade_date | no | AuctionSnapshot,StockBasic | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| cb.screen | GET | /screen | trade_date | no | CbBasic,CbDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| cb.radar | GET | /radar | trade_date | no | CbBasic,CbDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| cb.detail | GET | /{bond_code} | trade_date | no | CbBasic,CbDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| etf.screen | GET | /screen | trade_date | no | EtfBar,EtfBasic,EtfCategory,EtfShare | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| etf.categories | GET | /categories | trade_date | no | EtfBar,EtfBasic,EtfCategory,EtfShare | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| etf.detail | GET | /{code} | trade_date | no | EtfBar,EtfBasic,EtfCategory,EtfShare | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| journal.suggest_reason | GET | /suggest | date | no | AppUser,PatternHit,StockConcept,StockDaily | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| limit.limit_pool | GET | /limit/pool | trade_date | no | LimitPool,LimitReason,StockConcept,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| limit.ladder_board | GET | /limit/ladder-board | trade_date | no | LimitPool,LimitReason,StockBasic,StockConcept,StockDaily | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| limit.lhb_list | GET | /lhb | trade_date | no | Lhb | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| limit.limit_themes | GET | /limit/themes | trade_date | no | Lhb,LimitPool,LimitReason,StockBasic,StockConcept,StockDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | MODULE_FALLBACK |
| limit.promotion_funnel | GET | /limit/promotion-funnel | trade_date | no | Lhb,LimitPool,LimitReason,StockBasic,StockConcept,StockDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | MODULE_FALLBACK |
| market.overview | GET | /overview | trade_date | no | FearGreedDaily,IndexDaily,MarketSentiment | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| market.advance_decline | GET | /advance-decline | trade_date | no | StockDaily | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| patterns.preview | GET | /preview | trade_date | no | PatternHit,StockDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| patterns.hits | GET | /hits | trade_date | no | PatternHit,RpsDaily,StockDaily,StockUniverse,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| patterns.track_detail | GET | /track/detail | trade_date | no | PatternHit,StockDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| patterns.summary | GET | /summary | trade_date | no | PatternHit | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| plans.list_plans | GET | (root) | plan_date | no | AppUser,PatternHit,StockBasic,StockDaily,TradeCalendar,TradeJournal,TradePlan | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| pools.rps | GET | /rps | trade_date | no | LimitPool,PatternHit,RpsDaily,SectorDaily,SectorMember,StockBasic,StockConcept,StockDaily,TradeCalendar | _cached | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| pools.first_board | GET | /first-board | trade_date | no | LimitPool,PatternHit,RpsDaily,SectorDaily,SectorMember,StockBasic,StockConcept,StockDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| pools.sector_rps | GET | /sector-rps | trade_date | no | SectorDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| pools.sector_rps_members | GET | /sector-rps/members | trade_date | no | SectorMember | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| pools.sector_stock | GET | /sector-stock | trade_date | no | LimitPool,PatternHit,RpsDaily,SectorDaily,SectorMember,StockBasic,StockConcept,StockDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| premarket.summary | GET | /summary | trade_date | no | AppUser,AuctionSnapshot,CbBasic,EtfBasic,LimitPool,PatternHit,StockBasic,StockDaily,Watchlist | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| quality.overview | GET | /overview | date | no | AppUser,AuctionSnapshot,CollectLog,LimitPool,MarketSentiment,SectorBasic,SectorMember,StockDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| research.workbench | GET | /workbench | date | no | AppUser,StockDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| research.trend | GET | /trend | trade_date | no | RpsDaily,SectorDaily,SectorMember,StockBasic,StockDaily,StockUniverse,TradeCalendar,sql:rps_daily,sql:sector_member_back | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| research.low_start | GET | /low-start | trade_date | no | RpsDaily,SectorDaily,SectorMember,StockBasic,StockDaily,StockUniverse,TradeCalendar,sql:rps_daily,sql:sector_member_back | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| research.sector_state | GET | /sector-state | trade_date | no | RpsDaily,SectorDaily,SectorMember,StockBasic,StockDaily,StockUniverse,TradeCalendar,sql:rps_daily,sql:sector_member_back | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| sector.ranking | GET | /ranking | trade_date | no | LimitPool,SectorDaily,StockConcept | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| sector.series | GET | /series | trade_date | no | SectorDaily | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| sector.heat | GET | /heat | trade_date | no | SectorDaily | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| sector.rotation | GET | /rotation | trade_date | no | SectorDaily | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| sector.rotation_leaders | GET | /rotation/leaders | trade_date | no | LimitPool,SectorDaily,StockConcept | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| sector.fund_flow | GET | /fund-flow | trade_date | no | SectorDaily | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| sector.fund_flow_history | GET | /fund-flow/history | trade_date | no | SectorDaily | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| sector.fund_flow_matrix | GET | /fund-flow/matrix | trade_date | no | SectorDaily | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| sector.compare | GET | /compare | trade_date | no | SectorDaily | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| sector.members | GET | /members | trade_date | no | AppUser,LimitPool,SectorBasic,SectorMember | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| sector.theme_search | GET | /theme-search | as_of | yes | AppUser,LimitPool,SectorBasic,SectorMember | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| sector.resonance | GET | /resonance | date | no | AppUser,CollectLog,LimitPool,MarketSentiment,SectorBasic,SectorMember,StockDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| stock.stock_research_context_view | GET | /{code}/research-context | as_of | yes | AppUser,CollectLog,LimitPool,MarketSentiment,SectorBasic,SectorMember,StockBasic,StockConcept,StockDaily,TradeCalendar | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |
| themes.board | GET | /board | trade_date | no | EtfBasic,LimitPool,SectorDaily | - | HISTORICAL_RAW_DISPLAY | DIRECT_OR_ONE_HOP |

## 4. 数据源与调用链说明

- `tables` 来自 endpoint 函数体的模型名 + 一跳 service 模块的模型名/原生 SQL 表名；
- `evidence_level=DIRECT_OR_ONE_HOP` 表示可直接追踪；`MODULE_FALLBACK` 表示退化为同文件模型集合；
- 详细链路样本见 `02-api-endpoint-callgraph.md`。

## 5. 结论

- 所有 50 个历史端点均**没有** known_at / data_revision / PIT 证据；
- 没有端点具备 `HISTORICAL_PIT_DISPLAY` 资格；
- 50 个端点全部归为 `HISTORICAL_RAW_DISPLAY`，不得用于正式研究；
- 106 个无日期参数端点保持 `CURRENT_SNAPSHOT_ONLY`。
