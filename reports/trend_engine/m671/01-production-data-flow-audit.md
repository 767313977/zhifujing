# M6.7.1 B1：生产数据链路审计（先审计再修改）

- 日期：2026-11-16
- 分支：`feat/trend-engine-m671-production-data-path-hardening`
- 基线：`7c5e570f163ce1c389b27fd3694a7b556ea989ec`
- 方法：全仓静态检索（`build_bars` / `pct_chg` / `StockBasic` / `rps_daily` / `sector_member` / `_CACHE`）+ 逐文件阅读 + 既有测试行为核对

## 1. 审计范围与规模

| 目录 | Python 模块数 | 说明 |
| --- | --- | --- |
| `backend/app/api` | 27 | HTTP 消费者（行情、形态、选股池、研究、板块） |
| `backend/app/jobs` | 31 | 采集与扫描任务（日线、板块、RPS、形态、盘中 B1） |
| `backend/app/sources` | 15 | 供应商适配器（iFinD / 东财 / 腾讯 / TDX / AKShare / 开盘红等） |
| `backend/app/services` | 56 | 业务服务（含 trend_engine 26 个模块） |
| `scripts` | — | 回测与运维脚本（`backtest_patterns.py` 等） |

审计文件合计 **155** 个模块（不含测试）。本次只读审计，未调用任何真实供应商。

## 2. 生产链路

```
sources/*（iFinD/东财/腾讯/TDX/AKShare…）
        │  jobs/collect_daily、collect_sectors、collect_universe、collect_kline …
        ▼
SQLite 研究库
  b1_research.db     stock_daily / stock_basic / stock_universe / rps_daily /
                     sector_daily / sector_member / stock_concept / trade_calendar
  history.db         历史回补与快照
  b2_final_snapshot.db  冻结快照
  fupan.db           应用库（自选、推送、迁移报告等）
        │
        ├─ services/patterns.build_return_chain_bars（原 build_bars）
        │     → 7 个生产消费者（个股 K 线、选股池、形态扫描、盘中 B1、研究筛选、阶段判定、趋势模板）
        ├─ services/rps.py + jobs/scan_rps（RPS 五窗口，写入 rps_daily）
        ├─ services/sector_rps.py / trend_engine/sector_strength.py（板块强度与广度）
        ├─ services/trend_engine/{trend_structure,momentum,volume_price,risk_engine,breakout_model,continuation_model}
        ├─ services/trend_engine/trade_sim.py（回测执行，raw 与 signal 双域已分离）
        └─ api/* → 前端页面 / 研究报告 / 推送
```

## 3. 价格域调用点

现场重新搜索确认：`patterns.build_bars` 的真实生产调用 **7 处** + 回测脚本 **1 处**，另有 1 处流式数组入口 `build_bars_from_arrays`。逐点见 [01-price-domain-callsite-matrix.csv](01-price-domain-callsite-matrix.csv)。

关键结论：

1. 7 个消费者拿到的都是「raw OHLC + `pct_chg` 复利」的合成序列，**没有任何一处**拿到带因子血缘的正式复权序列；
2. `pricing.py` 的 `PriceBar` / `SignalBar` / `ExecutionBar` 在生产中**仍未被构造**（M6.7 的 R-02 结论在本阶段开始时依然成立）；
3. `trade_sim.simulate` 已强制声明 `signal_price_mode`，是唯一已经强制双域分离的执行路径。

## 4. 重点错误模式逐项核查

| 模式 | 结论 | 证据 |
| --- | --- | --- |
| `pct_chg` 合成序列被命名为 qfq/前复权 | **存在**（R-01） | `patterns.py` 旧文档与旧函数名；本阶段改名并加元数据 |
| raw OHLC 与 adjusted close 混合 | **未发现** | 合成序列四价同一 ratio 换算，无逐字段混用 |
| 只调整 close、不调整 open/high/low | **未发现** | `build_bars_from_arrays` 对 OHLC 使用同一 `ratio` |
| 因子方向未知仍算 adjusted | **未发生** | 生产无数因子；`build_price_bar` 仅在接受 `FORWARD/BACKWARD` 时产出 adjusted |
| 不同基准日因子拼接 | **不适用** | 无因子数据 |
| 当日收盘信息决定当日开盘仓位 | **未发现新增** | 回测以次日开盘成交（`trade_sim` 既有约束） |
| 用当前 ST 名称判历史 ST | **存在**（R-04） | `services/limit_rules.py:127` `"ST" in name.upper()` |
| 当前行业/市值/板块回填历史 | **存在**（R-05） | `stock_basic` 只有当前快照（无 `list_date/status`）；`stock_universe` 为当前池 |
| 退市股票被池过滤 | **无法排除**（R-05） | 证券池取自 `rps_daily ∩ stock_daily`，无历史成分证据 |
| 停牌/缺失日用前值填充算收益 | **未发现** | RPS 按交易日窗口 + 90% 覆盖闸；形态要求 `usable_bar` 五项齐全 |
| 空值用 0 代替 | **仍存在**（R-03，P2） | `build_return_chain_bars` 对 `volume/amount/pct_chg` 使用 `or 0.0`（上游已用 `BAR_REQUIRED_FIELDS` 过滤，但入口未强制） |
| RPS 混版本 / 孤儿日进入消费者 | **已有闸门** | `trend_engine/data_quality.rps_day_status`；`rps_versioning.classify_legacy_day` |
| cache key 不含价格域/revision/算法版本 | **部分存在**（R-06） | 39 处进程内 TTL 缓存主要按 `bind + 日期 + 参数` 键入；特征缓存键本阶段才补齐 |
| 供应商失败被当空成功 | **未发现新增** | 采集任务有覆盖率闸（`coverage_ok`）与「不写不清」三前提 |
| 日期参数被忽略仍返回成功 | **未发现** | 各 API 显式解析 `trade_date`；板块返回 `sector_actual_date/sector_stale` |

## 5. 缓存与版本现状

- 进程内缓存：39 处 `_CACHE/_cache` 定义，均为「绑定库 + 交易日 + 参数 + TTL」，覆盖新闻、题材、ETF、板块广度、形态预热等；
- 数据修订：`services/data_revision.py` 提供 `data_revision` / `data_revision_meta` 与触发器，仅在隔离库安装过，生产读取时 **fail closed**（不安装就不读写缓存）；
- RPS：`services/rps.py` 为唯一计算口径（`pct_chg` 复利 + 交易日窗口 + 中位秩 + 90% 覆盖），`rps_versioning.py` 提供服务版本对象与旧日质量判定；
- 特征缓存身份：`trend_engine/cache_identity.py` 本阶段新增 `build_feature_cache_key`，但**尚未接线**到任一生产缓存（见 B8）。

## 6. 与 M6.7 报告的差异

| 项 | M6.7 结论 | 本阶段核对 |
| --- | --- | --- |
| `build_bars` 调用数 | 8 处 | 7 处生产 + 1 处脚本（`scripts/backtest_patterns.py`），数组入口另计 |
| R-02 双价格域 | 契约未接线 | **仍成立**：只新增策略/校验与测试，生产对象未构造 |
| R-03 NULL→0 | P2，未修 | **仍成立**：本阶段未改入口断言，避免改变历史序列 |
| R-04 历史 ST | 不可还原 | **仍成立**：只新增 PIT 契约，无授权历史源 |
| R-05 历史 universe | 无历史成分证据 | **仍成立**：`sector_member` 仍有 manifest 完整性闸门，但覆盖仅约 60 交易日 |

无静默沿用：以上差异均已记录，未把 M6.7 的「待办」写成「已完成」。

## 7. Gate 影响

| Gate | 本阶段后状态 | 原因 |
| --- | --- | --- |
| G9-PRICE | 仍 FAIL | 生产无验证复权因子；合成链只是被**正确命名**，不是可用作 G9 证据的正式复权 |
| G9-PIT | 仍 PARTIAL/FAIL | 历史 ST/退市状态无授权来源，严格 PIT 一律 `PIT_UNVERIFIED` |
| G2 | 仍 PARTIAL | 板块日线为区间/快照口径（R-05），未变 |
| 工程契约 | 通过 | 价格域、PIT、universe、缓存身份均有契约与测试，但**不等于**真实数据准入 |
