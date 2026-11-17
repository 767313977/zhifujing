# M6.7.6 B4：Scheduler 现有运行路径审计

- 对象：`backend/app/jobs/scheduler.py`（1944 行）+ `backend/app/jobs/*`
- 方式：只读源码 + `git grep`，未运行任何生产 job
- 结论：现有调度**全部是 current snapshot 语义**，补跑属于 historical raw，
  **没有任何任务写 artifact manifest**，也没有任何任务使用 11 维缓存身份。

## 1. 入口清单

APScheduler 注册（`DailyScheduler.start`）：

| job_id | 入口 | 触发 | 数据语义 | 状态 |
| --- | --- | --- | --- | --- |
| `collect_daily` | `_run_daily` | 交易日 15:05 | current snapshot | 默认启用 |
| `collect_late` | `_run_late` | 17:30 | current snapshot（当日发布项） | 默认启用 |
| `collect_late_retry` | `_run_late` | 19:30 | 同上（兜底） | 默认启用 |
| `collect_late_final` | `_run_late(skip_done=True)` | 22:00 | 同上（终局，跳过已完成） | 默认启用 |
| `prefetch_members` | `_run_members` | 22:00 | current snapshot（当日成分） | 默认启用 |
| `prefetch_members_retry` | `_run_members` | 22:30 | 同上（兜底） | 默认启用 |
| `prefetch_members_morning` | `_catch_up_members_morning` | 交易日 08:30 | historical raw（补昨日及更早） | 默认启用 |
| `collect_auction` | `_run_auction` | 9:15–9:26、9:31 | intraday current | `auction_collect_enabled` |
| `collect_kph_local` | `_run_kph_local` | 15:30 | current snapshot（补空值） | `kph_local_enabled` |
| `db_backup` | `_run_backup` | 22:30 | 维护（不产生研究数据） | `backup_enabled` |
| `session_cleanup` | `_run_session_cleanup` | 每日 03:30 | 维护 | `session_cleanup_enabled` |
| `close_alert` | `_run_alert` | 20:00 + 21:00 | 诊断 | `alert_enabled` |
| `b1_intraday` | `_run_b1_intraday` | 14:50 | current snapshot，只推送不写库 | `b1_intraday_enabled` |
| 启动补采 | `_catch_up`（线程） | 进程启动 | 混合：current + historical raw | 默认 |

同步入口（非 APScheduler）：

| 入口 | 语义 | 说明 |
| --- | --- | --- |
| `_catch_up_late` | historical raw（最近 5 交易日） | 只补“当天不给就永久缺”的三项 |
| `_catch_up_members` | historical raw | 同上，成分股 |
| `_catch_up_backfill` | historical raw | 最多补 2 个交易日，受配额限制 |
| `_backfill_kline` / `_backfill_hit_kline` | historical raw | 日线增量与历史回补 |
| `_backfill_hit_dde` | historical raw | DDE 历史 |
| `_run_tail` / `_heal_derived` | 当日派生计算 | 形态扫描、简报、DDE、板块资金流 |

## 2. 逐项风险标记

| 风险维度 | 现状 |
| --- | --- |
| 补跑 | 存在：`_catch_up*` 与 `_backfill*`，均无 PIT 上下文 |
| 自动 retry | 只有 APScheduler `misfire_grace_time` + `coalesce`，没有 attempt 语义 |
| 重复投递 | `collect_guard` 串行化主采集；尾部用 `TAIL_TASK` 标记；但启动补采线程与 17:30 cron 可并发进入 `_heal_derived`（注释已承认） |
| 写 artifact | **0**（`artifact_manifest` 只在 trend_engine 内部与 cli_contract 引用） |
| 使用缓存 | `collect_etf_bar` 的两个进程内缓存（`_SHARE_CODES_CACHE` / `_FUND_TYPES_CACHE`），均无 revision |
| 外部副作用 | iFinD / akshare / 东财 / 开盘红 / 飞书推送；重跑会产生真实配额消耗 |
| 幂等键 | 无。去重依赖 `collect_log` 任务名 + 日期 |
| 重启恢复 | 无 RUNNING 概念，进程崩溃后只能靠“有没有 collect_log 记录”推断 |

## 3. 与 durable context 的差距

现有 `CollectLog(trade_date, task, status, rows, message)` 只能回答“跑过没有”：

- 不能记录 `attempt_number` / `lease_owner` / `retry_after`；
- 不能区分“当天全部成功”与“部分成功”（`partial` 有，但无失败步骤结构）；
- 不能阻止同 key 不同 payload（例如同日不同参数）混淆；
- 不能证明重试复用了原始 `data_revision` / `calendar_version`。

## 4. 安全接入方式

1. **不改现有 cron / 触发时刻 / 锁**；
2. 在 `_run_daily` / `_run_late` / `_run_members` 外层包一个可选钩子：
   `M676_SCHEDULER_PERSISTENCE=1` 时，用 `job_store` 记录 enqueue → claim →
   succeed/fail（失败时写 `CollectLog` 仍照旧）；
3. 钩子异常只记录日志，不影响采集主流程（采集失败率不能因试验而上升）；
4. 默认关闭时零行为差异；
5. 生产启用需要另行批准 schema 落点（本轮不决定）。

`04-scheduler-task-migration-matrix.csv` 给出逐任务接入方式与优先级；
`04-scheduler-opt-in-integration.md` 给出钩子契约与不做事项。

## 5. 授权边界

| 项 | 计数 |
| --- | --- |
| 修改生产调度配置 | 0 |
| 运行生产 job | 0 |
| 现有库写入 | 0 |
| 真实供应商调用 | 0 |
