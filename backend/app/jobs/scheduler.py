"""定时采集任务。

交易日**收盘后**自动采集当日数据（时刻定义在 `config.collect_hour/collect_minute`，
链条起点，简报在采集跑完后紧接着发）。

⚠️ 时刻**不能贴着收盘取**：龙虎榜与机构席位（东财 datacenter）要等收盘后一段时间才发布，
而采集是按「当天」取的 —— 取不到就留下一个没人回头补的洞（实测 2026-09-24：
15:25 取当天龙虎榜空、17:05 有 42 行）。

2026-09-28 用户要求改成 **15:05**，代价就是接受那个洞（当天龙虎榜不入库），
换来一收盘就能看到简报与形态 —— 见 `config.collect_hour` 下那段完整记录。

另有三处针对「本机不常开」的处理：
- **启动补采**：错过采集时刻才开机时，启动后在后台补跑一次
- **错过触发的宽限**：misfire_grace_time 一小时内仍会补跑，且 coalesce 保证只跑一次
- **尾部链路每交易日只跑一次**：补采与定时采集共用同一个入口，见 `TAIL_TASK` ——
  没有这道闸的话，**每次重启都会把尾部重跑一遍**（部署日一天能重启十几次）

不要用多 worker 启动本服务：每个 worker 会各自拉起一个调度器，
同一时刻会重复采集。默认单 worker 运行即符合预期。
"""

import logging
import threading
import time
from datetime import date, datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import func, select

from app.config import Settings, get_settings
from app.db import session_scope
from app.jobs.collect_auction import collect_auction
from app.jobs.collect_daily import CollectionBusy, DailyCollector, collect_guard
from app.jobs.collect_sectors import SectorCollector
from app.models import CollectLog
from app.services.usage import QuotaLevel, quota_level
from app.services.trading_days import (
    is_trade_day_fresh,
    previous_trade_day,
    recent_trade_days,
)
from app.sources.ifind import IfindError
from app.timeutil import now_cn, today_cn

logger = logging.getLogger(__name__)

TIMEZONE = "Asia/Shanghai"
JOB_ID = "collect_daily"
# 收盘后那一趟（龙虎榜 / 机构席位 / 涨停题材 / 两融 / 北向成交）。为什么单独一个 job：
# 这几样在 15:05 还没发布，见 `app.jobs.collect_daily.DailyCollector.run_late` 的说明。
LATE_JOB_ID = "collect_late"
# 同一趟的**兜底重跑**（见 config.late_retry_hour）：这些来源当天什么时候更新不在我们
# 手上，问早了又**不报错、只给前一天的**，所以固定跑两趟，赌错的那天还有第二次机会。
LATE_RETRY_JOB_ID = "collect_late_retry"
# 晚间链的**终局收尾**（见 config.late_final_hour）：上交所 ETF 份额 22:15 前后才发布，
# 而上面两趟都在 19:30 之前 —— 不加这一趟，ETF 当天能不能落库就取决于「那晚有没有部署」。
# 它传 `skip_done=True`：当天已 ok 的步骤全跳过，成本接近 0。
LATE_FINAL_JOB_ID = "collect_late_final"
# 当天板块成分股的预取（见 config.members_collect_hour）：开盘红要到晚上才发布当天
# 成分股，所以这一趟比「收盘后」那两趟都晚。
MEMBERS_JOB_ID = "prefetch_members"
# 它的兜底重跑（见 config.members_retry_hour）：22:00 撞上「还没发布」时再给一次机会。
# 正常日子这一趟几乎不花请求（已在库的板块全跳过）。
MEMBERS_RETRY_JOB_ID = "prefetch_members_retry"
#: 次日 08:30 补「昨天及更早」漏掉的成分股（2026-10-26 加，见 `_catch_up_members_morning`）
MEMBERS_MORNING_JOB_ID = "prefetch_members_morning"
# 集合竞价采样（交易日 9:15–9:26 每分钟一跑，见 `jobs/collect_auction.py`）。
AUCTION_JOB_ID = "collect_auction"
# 数据库备份（见 config.backup_hour）：晚于 22:30 的成分股兜底，把当天最后一次写库也覆盖。
BACKUP_JOB_ID = "db_backup"
# 收盘链路告警（见 config.alert_hour）：检查简报 / 尾部 / 配额，异常单独推一条。
ALERT_JOB_ID = "close_alert"
# 知行B1 盘中预览（见 config.b1_intraday_hour）：14:50 拉当天快照、只推飞书，不写库。
B1_INTRADAY_JOB_ID = "b1_intraday"
# 过期登录会话清理（见 config.session_cleanup_hour，2026-10-23 加）：每天凌晨删一次
# `user_session` 里已过期 / 超绝对上限的行，别让长期不登录的账号一直占着。
SESSION_CLEANUP_JOB_ID = "session_cleanup"
# 开盘红本地数据服务的补采（见 config.kph_local_hour）：只补 `market_sentiment`
# 里 iFinD 没采到的空值。**默认不注册**，要 `kph_local_enabled=true` 才挂上 ——
# 那个服务跑在内网，云端 VPS 一般访问不到。
KPH_LOCAL_JOB_ID = "collect_kph_local"

# 「错过 17:30 / 22:00」的回看上限（单位：交易日）。本机常年关机，重启往往发生在
# 次日 —— 那一天的**龙虎榜 / 机构席位 / 涨停题材**（`_run_late`）与**板块成分股**
# （`_run_members`）如果不回头补，就**永久缺**（这几项数据源都只按日给，没有
# 「下次自动补回来」的窗口；两融 / 北向有 30 天回看能自愈，故不在此列）。
# 但补采必须有上限，否则每天开机都会把最近 N 天重打一遍：收盘后那三项是一次
# akshare + 一次开盘啦请求，而成分股一轮最多约 370 个板块请求 —— 无限回溯的代价
# 随天数线性膨胀。取最近 5 个交易日（约一周），足够覆盖「周末整天关机」这种情况。
CATCHUP_LOOKBACK_TRADING_DAYS = 5

# 启动回看「整条基础采集」时，一次最多补几个交易日（2026-10-22 加）。
# 与上面的 5 天窗口是两件事：**看**最近 5 天，但**补**只补最近 2 天 ——
# 补一天约 30~50 次 iFinD 调用，一次补 5 天会直接吃掉当月配额的一大截。
CATCHUP_BACKFILL_MAX_DAYS = 2

# 回看补采写进 `collect_log` 的任务名（既用于展示，也用于「这天只尝试一次」的去重）
BACKFILL_TASK = "backfill"

# 15:05 主采集拿不到采集锁时的重试（见 `_run_daily`）：会员自选同步 / 个股同步 /
# 定时采集共用同一把 `collect_guard`，别人正持锁时直接放弃会让「只能当天取」的
# 涨跌家数等指标**永久缺一天**。所以隔几分钟重试若干次，都失败再明确记日志放弃。
COLLECT_LOCK_RETRIES = 4
COLLECT_LOCK_RETRY_SECONDS = 180

# `_run_late` 里按日期取的这三步（见 `DailyCollector.run_late`）。用来去
# `collect_log` 里判断某天是否漏采 —— 只有这三项「当天不给就永久缺」。
LATE_TASKS = ("lhb", "lhb_institution", "themes")

# 成分股预取写进 `collect_log` 的任务名（`_run_members` 自己写、`_catch_up_members` 读）。
MEMBERS_TASK = "members"


def _recent_trade_days(end: date, count: int) -> list[date]:
    """`end` 之前（不含 `end`）最近的 `count` 个交易日，由近及远。

    统一转调 `services.trading_days.recent_trade_days`（2026-10-31 收口）——
    保留这个薄壳是为了测试与调用点的 monkeypatch 不用改。
    """
    return recent_trade_days(end, count)


def _logged_tasks(day: date, tasks: tuple[str, ...], status: str | None) -> set[str]:
    """该日 `collect_log` 里命中的任务名。`status=None` 表示不限状态（任意记录都算）。"""
    with session_scope() as session:
        statement = select(CollectLog.task).where(
            CollectLog.trade_date == day, CollectLog.task.in_(tasks)
        )
        if status is not None:
            statement = statement.where(CollectLog.status == status)
        return set(session.scalars(statement))


def _latest_logged_tasks(
    day: date, tasks: tuple[str, ...], status: str | None
) -> set[str]:
    """该日**每个任务最后一条**记录命中 `status` 的任务名。

    与 `_logged_tasks` 的区别：后者是「当天只要有过一条 ok 就算」，于是
    「先 ok、后来重跑又失败」的日子会被判成已采完，回看补采不再重试
    （2026-11-01 审计 P1-1 的顺带项）。这里按自增 id 取每个任务的最后一条，
    只看那条的状态；`status=None` 表示不限状态（有记录就算）。
    """
    with session_scope() as session:
        latest = (
            select(func.max(CollectLog.id).label("last_id"))
            .where(CollectLog.trade_date == day, CollectLog.task.in_(tasks))
            .group_by(CollectLog.task)
            .subquery()
        )
        statement = select(CollectLog.task).join(
            latest, CollectLog.id == latest.c.last_id
        )
        if status is not None:
            statement = statement.where(CollectLog.status == status)
        return set(session.scalars(statement))


def _record_log(day: date, task: str, status: str, rows: int, message: str | None) -> None:
    """`scheduler` 自己写的采集日志（成分股预取这类不走 `DailyCollector._log` 的任务）。
    记录失败只告警：它的作用是给回看留一个终态标记，写不进去最多多跑一遍。"""
    try:
        with session_scope() as session:
            session.add(
                CollectLog(trade_date=day, task=task, status=status, rows=rows, message=message)
            )
    except Exception:  # noqa: BLE001 - 见 docstring
        logger.warning("写采集日志失败：%s %s", task, day, exc_info=True)


# 尾部链路的去重标记（写在 `collect_log`），每个交易日一条。
#
# 尾部指的是采集之后那一串：日线增量 → 历史回补 → 形态扫描 → 简报/形态推送 →
# DDE 扫描 → 板块资金流。采集本身有「今天有没有数据」这道守卫（`has_collected`）
# 挡着，所以重复触发不会重复花钱；**尾部没有**，于是它跟着 `_run_daily` 的每一次
# 调用重跑一遍。
#
# 而 `_run_daily` 的调用方有两个：17:30 的 cron，以及**每次服务启动**的
# `_catch_up`（过了采集时刻就补跑）。后者在部署日会被反复触发 —— 实测 2026-09-21
# 那天晚上的 19:39~23:50 跑了 18 轮日线回补（每轮 4 天 / 56 次调用，合计约 950 次
# iFinD 调用），09-22 又跑了 5 轮（约 280 次），两天占了那个订阅周期真实消耗的
# 三分之一。而这本是个「每天往前啃一小段历史」的慢活（见 `kline_backfill_days`），
# 一天跑 18 遍只会把配额提前烧掉，并不会让历史补得更完整。
#
# DDE 扫描同理：09-22 那天连扫 5 轮（每轮 19 次），因为前面几轮都「无命中、未推送」，
# `already_pushed` 那道去重对没推送成功的情况不起作用。
TAIL_TASK = "daily_tail"

# 「命中前 N 只 DDE 补齐」在 `_tail_failures` 与 `collect_log` 里的任务名。
HIT_DDE_TASK = "backfill_hit_dde"
# 命中 DDE 缺口自愈的日志任务名（每个交易日最多尝试一次，防止反复花配额）。
HIT_DDE_HEAL_TASK = "hit_dde_heal"
# 单次自愈最多重试几只：命中前 N 只里可能存在「来源本身就没历史」的新股，
# 覆盖率永远不达标，必须限制重试数量。
HIT_DDE_HEAL_MAX_CODES = 5
# 命中日线缺口自愈的日志任务名（每个交易日最多尝试一次）
HIT_KLINE_HEAL_TASK = "hit_kline_heal"


def tail_done(day: date) -> bool:
    """该日的尾部链路是否已经完整跑过一遍。

    ⚠️ **`partial` 也算「跑过」**（2026-10-10 加）。尾部链里有要花 iFinD 配额的
    DDE 扫描、以及 370 多次开盘啦请求的板块资金流，**重复跑一遍代价很大**；而
    `ok` 与 `partial` 都表示「这一天整条尾巴已经走过一遍」。所以这里刻意不把
    `partial` 排除 —— **可见性优先于自动重跑**：某步失败只记进 `collect_log`
    （在数据管理页看得到，见 `_mark_tail`），不在同一个 tick 里反复重跑整条尾巴。
    代价是失败那一步当天不会自动补，需等次日新一轮或手动重采。
    """
    with session_scope() as session:
        return bool(
            session.scalar(
                select(func.count())
                .select_from(CollectLog)
                .where(
                    CollectLog.trade_date == day,
                    CollectLog.task == TAIL_TASK,
                    CollectLog.status.in_(("ok", "partial")),
                )
            )
        )


def tail_partial(day: date) -> bool:
    """该日尾部链是否**只留下 `partial`**（跑过、但有步骤失败）。

    与 `tail_done` 分开：`partial` 仍算「跑过」—— 整条尾巴重跑要烧 DDE 与 370 次
    开盘啦请求，那笔账没变；但**零配额的派生步骤值得补跑**（见 `_heal_derived`）。
    判据刻意不看顺序、只看状态集合：一旦后来跑出过 `ok`，这里就自动不再触发。
    """
    with session_scope() as session:
        statuses = set(
            session.scalars(
                select(CollectLog.status).where(
                    CollectLog.trade_date == day,
                    CollectLog.task == TAIL_TASK,
                )
            )
        )
    return "partial" in statuses and "ok" not in statuses


def _mark_tail(day: date, reason: str, failures: list[str] | None = None) -> None:
    """记下「这天的尾部跑完了」。

    `failures` 是本次尾部链路里失败的步骤名：**为空才 `status="ok"`**，否则记
    `partial` 并把失败步骤列进 `message`（数据管理页一眼能看出这天缺了什么，
    取值见 `CollectLog.status`）。原来无条件写 `ok` —— 某步静默失败时这一天
    看着像完整采过，`tail_done` 又据此判定「跑过了」，缺口再没人补。

    记录本身失败只告警：它的唯一作用是抑制重复触发，写不进去最多退回旧行为
    （重启再跑一遍），不该把一次已经跑完的采集标成失败。
    """
    failed = list(dict.fromkeys(failures or []))  # 去重且保序
    if failed:
        status = "partial"
        message = f"尾部链路部分失败（{reason}）：{'、'.join(failed)}"
    else:
        status = "ok"
        message = f"尾部链路完成（{reason}）"
    try:
        with session_scope() as session:
            session.add(
                CollectLog(
                    trade_date=day,
                    task=TAIL_TASK,
                    status=status,
                    message=message,
                )
            )
    except Exception:  # noqa: BLE001 - 见 docstring：记录失败不能影响采集
        logger.warning("写尾部链路记录失败，下次重启可能重跑一遍", exc_info=True)


def _split_step_statuses(steps: dict[str, dict]) -> tuple[list[str], list[str]]:
    """把一次采集结果里的步骤分成「失败」与「跳过」两组名字。

    `skipped` **不是失败**（2026-10-22 体检）：`run_late(skip_done=True)` 下已经采过的
    步骤、以及「上游还没发布」的步骤都会返回 skipped。原来补采路径用
    `status != "ok"` 算「本次失败」，于是重启多的日子日志里会刷出
    「失败 ['lhb','themes','etf']」这种与事实相反的行（`_run_late_unguarded` 早已改成
    只认 failed，这里把两处统一到同一个 helper）。
    """
    failed = [name for name, step in steps.items() if step.get("status") == "failed"]
    skipped = [name for name, step in steps.items() if step.get("status") == "skipped"]
    return failed, skipped


class DailyScheduler:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._scheduler: BackgroundScheduler | None = None
        self._last_run: datetime | None = None
        self._last_result: dict | None = None
        # 本轮尾部链路失败的**步骤名**。尾部各步都自己 try/except 吞异常（一步失败
        # 不能让整条尾巴断掉），于是外面无从知道「这天其实缺了东西」—— 让它们在
        # except 分支里把步骤名登记到这里，`_run_tail` 结束时据此把记录记成
        # `partial`（见 `_mark_tail`）。用实例属性而不是加参数：各步的签名与行为
        # 保持不动（见任务约束）。
        #
        # ⚠️ **并发语义（2026-11-01 对齐注释与实现）**：整条尾部链在采集锁内串行执行，
        # 但 `_heal_derived`（尾部已跑过、只补零配额派生步骤那条路）是在**锁外**调的。
        # 它与启动补采线程可能同时进入，`list.append` 本身是原子的，最坏结果是
        # 日志串味 / 重复登记 —— 而派生步骤都是 `refresh()` 幂等重算，不影响结果；
        # 真要彻底串行化会把「补几个只读读数」也压进采集锁、挡住用户触发的同步，
        # 代价大于收益。知道这一点即可，别再照着「不会有并发写」去推理。
        self._tail_failures: list[str] = []
        # 本轮命中 DDE 补齐是否因配额让路而整段跳过；`_verify_hit_dde` 据此不把它
        # 当成失败（让路是预期行为，缺口等配额正常后再补）。
        self._hit_dde_skipped = False

    # ---------------------------------------------------------------- 生命周期

    def start(self) -> None:
        if not self.settings.scheduler_enabled:
            logger.info("定时采集已关闭（scheduler_enabled=false）")
            return
        if self._scheduler is not None:
            return

        scheduler = BackgroundScheduler(timezone=TIMEZONE)
        scheduler.add_job(
            self._run_daily,
            CronTrigger(
                day_of_week="mon-fri",
                hour=self.settings.collect_hour,
                minute=self.settings.collect_minute,
                timezone=TIMEZONE,
            ),
            id=JOB_ID,
            name="交易日收盘采集",
            replace_existing=True,
            # 机器休眠等原因错过触发点，一小时内仍补跑；错过多次只跑一次
            misfire_grace_time=3600,
            coalesce=True,
        )
        # 收盘后那一趟：15:05 采不到的那几类（龙虎榜 / 机构席位 / 涨停题材 / 两融 / 北向）
        #
        # **挂成两个 job、跑同一份代码**（2026-09-30）：这些来源「当天什么时候更新」不在
        # 我们手上，只赌一个时刻，赌错的那天就整天空着（问早了不报错、只给前一天的，
        # 见设计文档 §8.78）。17:30 尽早拿一次、19:30 兜底再拿一次，各步都是幂等重跑，
        # 成本见 config.late_retry_hour。
        #
        # ⚠️ 为什么不是「一个 job 带两个 trigger」：apscheduler 3.x 的 `add_job` **不接受
        # trigger 列表**（3.11.3 实测直接 TypeError: Expected a trigger instance or string,
        # got list instead）。两个 id 各挂一个，`status()` 里取两者较早的 next_run。
        for job_id, label, hour, minute in (
            (
                LATE_JOB_ID,
                "收盘后数据补采",
                self.settings.late_collect_hour,
                self.settings.late_collect_minute,
            ),
            (
                LATE_RETRY_JOB_ID,
                "收盘后数据补采（兜底）",
                self.settings.late_retry_hour,
                self.settings.late_retry_minute,
            ),
        ):
            scheduler.add_job(
                self._run_late,
                CronTrigger(
                    day_of_week="mon-fri", hour=hour, minute=minute, timezone=TIMEZONE
                ),
                kwargs={"reason": label},
                id=job_id,
                name=label,
                replace_existing=True,
                misfire_grace_time=3600,
                coalesce=True,
            )
        # 第三趟：**终局收尾**，只补还缺的步骤（`skip_done=True`）。
        # 上交所 ETF 份额 22:15 前后发布，前两趟（17:30 / 19:30）必然拿到 skipped；
        # 不加这一趟，ETF 当天能否落库完全取决于当晚有没有部署重启 —— 线上 10-15、
        # 10-20 就是这么缺的（`etf_share` 0 行），而 10-19、10-21 有数据只是因为
        # 那两晚恰好有部署。详见 `config.late_final_hour`。
        scheduler.add_job(
            self._run_late,
            CronTrigger(
                day_of_week="mon-fri",
                hour=self.settings.late_final_hour,
                minute=self.settings.late_final_minute,
                timezone=TIMEZONE,
            ),
            kwargs={"reason": "收盘后数据补采（终局）", "skip_done": True},
            id=LATE_FINAL_JOB_ID,
            name="收盘后数据补采（终局）",
            replace_existing=True,
            # 这是「最后一班车」，晚到多久都该跑（比如机器 22:50 才唤醒）
            misfire_grace_time=3600,
            coalesce=True,
        )
        # 当天板块成分股预取（见 config.members_collect_hour）：开盘红要到晚上才发布
        # 当天成分股，所以它比上面那两趟都晚 —— 不是为了「早」，而是为了「发布之后立刻
        # 取一遍」，让之后打开任何板块都是读库。
        #
        # 同样给两个时刻（22:00 + 22:30）：开盘红「当晚几点发布」不确定，22:00 撞上还没
        # 发布时那一轮会整轮中止，22:30 再给一次机会。第二次**几乎不花请求** ——
        # 已经在库的板块全跳过，正常日子只会打一条「都已在库，无需重取」。
        for job_id, label, hour, minute in (
            (
                MEMBERS_JOB_ID,
                "板块成分股预取",
                self.settings.members_collect_hour,
                self.settings.members_collect_minute,
            ),
            (
                MEMBERS_RETRY_JOB_ID,
                "板块成分股预取（兜底）",
                self.settings.members_retry_hour,
                self.settings.members_retry_minute,
            ),
        ):
            scheduler.add_job(
                self._run_members,
                CronTrigger(
                    day_of_week="mon-fri", hour=hour, minute=minute, timezone=TIMEZONE
                ),
                kwargs={"reason": label},
                id=job_id,
                name=label,
                replace_existing=True,
                misfire_grace_time=3600,
                coalesce=True,
            )
        # 次日早间补采：开盘红有时到第二天早上才发布前一天的名单（2026-10-26 实测
        # 22:00/22:30 都是 errcode=1020，次日 08:39 才有），那天的「龙一」就一直是空。
        # 这一趟只补「今天之前」，与上面两趟互补，不重复跑今天。
        scheduler.add_job(
            self._catch_up_members_morning,
            CronTrigger(
                day_of_week="mon-fri",
                hour=self.settings.members_morning_hour,
                minute=self.settings.members_morning_minute,
                timezone=TIMEZONE,
            ),
            id=MEMBERS_MORNING_JOB_ID,
            name="板块成分股预取（次日早间补采）",
            replace_existing=True,
            misfire_grace_time=3600,
            coalesce=True,
        )
        # 集合竞价采样：交易日 9:15–9:26 每分钟一次 + 9:31 补一帧量比（见 jobs/collect_auction.py）。
        # 固定在开盘前，与收盘后那几趟互不影响；单分钟失败只告警，下一分钟还会再跑。
        # S6.10：真实竞价数据未验收前默认不注册该 job；生产需显式
        # `AUCTION_COLLECT_ENABLED=true` 才开启。
        if self.settings.auction_collect_enabled:
            scheduler.add_job(
                self._run_auction,
                CronTrigger(
                    day_of_week="mon-fri", hour=9, minute="15-26,31", timezone=TIMEZONE
                ),
                id=AUCTION_JOB_ID,
                name="集合竞价采样",
                replace_existing=True,
                # 晚到超过 90 秒就跳过这一分钟（下一分钟马上又来），别积压。
                # ⚠️ 90 秒内迟到并不等于可以直接写上一帧：采集器还必须用
                # `source_quote_time` 证明源报价仍在计划分钟，否则整帧跳过（P0-A-01）。
                misfire_grace_time=90,
                coalesce=True,
            )
        # 开盘红本地服务补采（2026-11-08 加）：只补 `market_sentiment` 里 iFinD 没采到的
        # 空值（`upsert_fill`），跑在 15:30、晚于主链。默认关闭 —— 那个服务在内网，
        # 云端访问不到；本机跑站点时把 `KPH_LOCAL_ENABLED=true` 打开即可。
        if self.settings.kph_local_enabled:
            scheduler.add_job(
                self._run_kph_local,
                CronTrigger(
                    day_of_week="mon-fri",
                    hour=self.settings.kph_local_hour,
                    minute=self.settings.kph_local_minute,
                    timezone=TIMEZONE,
                ),
                id=KPH_LOCAL_JOB_ID,
                name="开盘红本地补采（情绪）",
                replace_existing=True,
                misfire_grace_time=1800,
                coalesce=True,
            )
        scheduler.start()
        self._scheduler = scheduler
        # 数据库备份：放在 22:30 成分股兜底之后，把当天所有写库都收进去。
        # 用在线备份 API（见 jobs/backup.py），不拿采集锁 —— WAL 下读写可并行。
        if self.settings.backup_enabled:
            scheduler.add_job(
                self._run_backup,
                CronTrigger(
                    day_of_week="mon-fri",
                    hour=self.settings.backup_hour,
                    minute=self.settings.backup_minute,
                    timezone=TIMEZONE,
                ),
                id=BACKUP_JOB_ID,
                name="数据库备份",
                replace_existing=True,
                misfire_grace_time=3600,
                coalesce=True,
            )
        # 过期登录会话清理（2026-10-23 加，见 `services.auth.delete_expired_sessions`）。
        # **不限定工作日**：过期会话与交易日无关；凌晨 03:30 跑，避开所有采集/备份。
        if self.settings.session_cleanup_enabled:
            scheduler.add_job(
                self._run_session_cleanup,
                CronTrigger(
                    hour=self.settings.session_cleanup_hour,
                    minute=self.settings.session_cleanup_minute,
                    timezone=TIMEZONE,
                ),
                id=SESSION_CLEANUP_JOB_ID,
                name="过期登录会话清理",
                replace_existing=True,
                misfire_grace_time=3600,
                coalesce=True,
            )
        # 收盘链路告警：20:00 时简报（15:05）与尾部链早已结束，查一遍状态。
        if self.settings.alert_enabled:
            scheduler.add_job(
                self._run_alert,
                CronTrigger(
                    day_of_week="mon-fri",
                    hour=self.settings.alert_hour,
                    minute=self.settings.alert_minute,
                    timezone=TIMEZONE,
                ),
                id=ALERT_JOB_ID,
                name="收盘链路告警",
                replace_existing=True,
                misfire_grace_time=3600,
                coalesce=True,
            )
            # 兜底：告警推送本身也可能失败（网络抖动 / 飞书限流），失败后当天不重试
            # 就成了「出问题那天连告警都没有」的静默失败。一小时后重跑一次 ——
            # 去重只认 sent（jobs/alerts.py），failed 会自动重试，sent 直接跳过。
            scheduler.add_job(
                self._run_alert,
                CronTrigger(
                    day_of_week="mon-fri",
                    hour=min(self.settings.alert_hour + 1, 23),
                    minute=self.settings.alert_minute,
                    timezone=TIMEZONE,
                ),
                id=f"{ALERT_JOB_ID}_retry",
                name="收盘链路告警（兜底）",
                replace_existing=True,
                misfire_grace_time=3600,
                coalesce=True,
            )
        # 知行B1 盘中预览：必须在 14:57 连续竞价结束前跑完，所以只给 10 分钟宽限。
        if self.settings.b1_intraday_enabled:
            scheduler.add_job(
                self._run_b1_intraday,
                CronTrigger(
                    day_of_week="mon-fri",
                    hour=self.settings.b1_intraday_hour,
                    minute=self.settings.b1_intraday_minute,
                    timezone=TIMEZONE,
                ),
                id=B1_INTRADAY_JOB_ID,
                name="知行B1 盘中预览",
                replace_existing=True,
                misfire_grace_time=600,
                coalesce=True,
            )
        logger.info(
            "定时采集已启动：交易日 %02d:%02d（收盘后补采 %02d:%02d / 兜底 %02d:%02d / "
            "终局 %02d:%02d，"
            "成分股预取 %02d:%02d / 兜底 %02d:%02d / 次日 %02d:%02d；"
            "集合竞价 09:15–09:26 每分钟 + 09:31 补量比；"
            "告警 %02d:%02d；盘中B1 %02d:%02d；备份 %02d:%02d）",
            self.settings.collect_hour,
            self.settings.collect_minute,
            self.settings.late_collect_hour,
            self.settings.late_collect_minute,
            self.settings.late_retry_hour,
            self.settings.late_retry_minute,
            self.settings.late_final_hour,
            self.settings.late_final_minute,
            self.settings.members_collect_hour,
            self.settings.members_collect_minute,
            self.settings.members_retry_hour,
            self.settings.members_retry_minute,
            self.settings.members_morning_hour,
            self.settings.members_morning_minute,
            self.settings.alert_hour,
            self.settings.alert_minute,
            self.settings.b1_intraday_hour,
            self.settings.b1_intraday_minute,
            self.settings.backup_hour,
            self.settings.backup_minute,
        )

        if self.settings.catchup_on_start:
            self._catch_up()

    def shutdown(self) -> None:
        if self._scheduler is None:
            return
        self._scheduler.shutdown(wait=False)
        self._scheduler = None
        logger.info("定时采集已停止")

    # -------------------------------------------------------------------- 状态

    def status(self) -> dict:
        job = self._scheduler.get_job(JOB_ID) if self._scheduler else None
        next_run = getattr(job, "next_run_time", None) if job else None
        # 收盘后那两个 job（正点 + 兜底）取**较早**的下次运行：页面只显示一个「下次运行」，
        # 写较早的那个才不会被误读成「17:30 不跑了」
        late_nexts = [
            getattr(self._scheduler.get_job(job_id), "next_run_time", None)
            for job_id in (LATE_JOB_ID, LATE_RETRY_JOB_ID, LATE_FINAL_JOB_ID)
            if self._scheduler
        ]
        late_nexts = [value for value in late_nexts if value is not None]
        late_next = min(late_nexts) if late_nexts else None
        return {
            "enabled": self.settings.scheduler_enabled,
            "running": bool(self._scheduler and self._scheduler.running),
            "collect_time": (
                f"{self.settings.collect_hour:02d}:{self.settings.collect_minute:02d}"
            ),
            # 收盘后那一趟（15:05 采不到的那几类）—— 页面要显示它，否则用户看到
            # 「龙虎榜 0 条」会以为是坏了
            "late_collect_time": (
                f"{self.settings.late_collect_hour:02d}:{self.settings.late_collect_minute:02d}"
            ),
            # 同一趟的兜底时刻（见 config.late_retry_hour）。`late_next_run_time` 是这几个
            # 时刻里**较早**的那个 —— 三个触发挂在同一个 job 上，apscheduler 自己取最早
            "late_retry_time": (
                f"{self.settings.late_retry_hour:02d}:{self.settings.late_retry_minute:02d}"
            ),
            # 终局收尾（见 config.late_final_hour）：只补还缺的步骤，主要等上交所 ETF 份额
            "late_final_time": (
                f"{self.settings.late_final_hour:02d}:{self.settings.late_final_minute:02d}"
            ),
            # 当天板块成分股的预取时刻（见 config.members_collect_hour）
            "members_collect_time": (
                f"{self.settings.members_collect_hour:02d}:"
                f"{self.settings.members_collect_minute:02d}"
            ),
            # 它的兜底时刻（见 config.members_retry_hour）：22:00 撞上「还没发布」时再试一次。
            # 正常日子那一趟几乎不花请求（已在库的板块全跳过）
            "members_retry_time": (
                f"{self.settings.members_retry_hour:02d}:"
                f"{self.settings.members_retry_minute:02d}"
            ),
            "late_next_run_time": late_next.isoformat() if late_next else None,
            "catchup_on_start": self.settings.catchup_on_start,
            "next_run_time": next_run.isoformat() if next_run else None,
            "last_run": self._last_run.isoformat() if self._last_run else None,
            "last_result": self._last_result,
        }

    # -------------------------------------------------------------------- 执行

    def _run_backup(self) -> None:
        """定时备份数据库。失败只记日志，不影响其它任务。"""
        from app.jobs.backup import run as run_backup

        try:
            result = run_backup(self.settings)
            logger.info("数据库备份完成：%s", result)
        except Exception:  # noqa: BLE001 - 备份失败不能把调度器带崩
            logger.exception("数据库备份失败")

    def _run_session_cleanup(self) -> None:
        """删过期登录会话（2026-10-23 加）。失败只记日志，不影响其它任务。

        与 `_run_backup` 同一套：读/写库都走 `session_scope`，异常吞在本方法内 ——
        凌晨这一趟失败不该把调度器带崩（下一次触发在 24 小时后，过期行多留一天
        没有任何副作用）。
        """
        from app.services.auth import delete_expired_sessions

        try:
            with session_scope() as session:
                removed = delete_expired_sessions(session)
            logger.info("过期登录会话清理完成：删除 %d 行", removed)
        except Exception:  # noqa: BLE001 - 清理失败不能把调度器带崩
            logger.exception("过期登录会话清理失败")

    def _run_alert(self) -> None:
        """收盘链路告警检查。失败只记日志。"""
        from app.jobs.alerts import check

        try:
            result = check(settings=self.settings)
            logger.info("收盘链路告警检查：%s", result)
        except Exception:  # noqa: BLE001 - 告警检查失败不能把调度器带崩
            logger.exception("收盘链路告警检查失败")

    def _run_b1_intraday(self) -> None:
        """知行B1 盘中预览。失败只记日志（14:50 只有一次机会，但不该带崩调度器）。

        ⚠️ **必须进采集锁**（2026-10-22 体检）：这一步要 13 次 iFinD 选股调用，而它
        原先既没拿锁、又用了一个新建的 `IfindClient`（独立令牌桶）—— 用户此刻触发的
        个股同步 / 自选同步 / 个股 DDE 都持着锁在打 iFinD，两边并发等于实际 QPS 翻倍，
        直接把 iFinD 打到 429。拿不到锁就跳过：14:50 这一趟错过就当天没有预览，
        宁可如此也不和主采集抢（数据源层已改成共享客户端，见 `intraday_b1._fetch_snapshot`）。
        """
        from app.jobs.intraday_b1 import run as run_intraday

        # 无 token 时**软跳过**（2026-10-31 加）：这一步整条都依赖 iFinD，没配
        # token 时 `IfindClient` 构造即抛 `IfindError`，会走下面的 `logger.exception`
        # 每天刷一整段堆栈 —— 而这是**配置问题、不是故障**。主采集 / 收盘后 / 成分股
        # 三处入口在构造 `DailyCollector` 时已经是「warning + return」，这里补齐。
        if not self.settings.ifind_auth_token:
            logger.warning("知行B1 盘中预览跳过：未配置 IFIND_AUTH_TOKEN")
            return

        try:
            with collect_guard("B1盘中预览"):
                result = run_intraday(settings=self.settings)
        except CollectionBusy as exc:
            logger.warning("知行B1 盘中预览跳过（%s）：已有采集任务在跑", exc)
            return
        except Exception:  # noqa: BLE001 - 见上
            logger.exception("知行B1 盘中预览失败")
            return
        logger.info("知行B1 盘中预览：%s", result)

    def _run_auction(self) -> None:
        """跑一次集合竞价采样（见 `jobs/collect_auction.py`）。

        单分钟失败只告警、不重试：下一分钟马上还有一次，而且竞价数据没有历史可补。
        """
        try:
            count = collect_auction()
        except Exception:  # noqa: BLE001 - 见 docstring
            logger.warning("集合竞价采样异常", exc_info=True)
            return
        if count == 0:
            logger.debug("集合竞价采样：本次无数据（非交易日 / 不在采样窗口）")

    def _run_kph_local(self) -> None:
        """跑一次开盘红本地补采（见 `jobs/collect_kph.py`）。

        失败只告警、不重试：它补的是 `market_sentiment` 的空值，主链 iFinD 已经写过一遍，
        失败不影响当天的主数据；第二天同一时刻会自然再补。
        """
        from app.jobs.collect_kph import KphCollector, TASK  # 局部导入：可选链路，别拖慢启动

        try:
            summary = KphCollector(self.settings).collect(today_cn())
        except Exception:  # noqa: BLE001 - 见 docstring
            logger.warning("%s 补采失败", TASK, exc_info=True)
            return
        logger.info("%s 补采：%s", TASK, summary)

    def _run_daily(self, reason: str = "定时采集") -> None:
        today = today_cn()
        try:
            collector = DailyCollector(self.settings)
        except IfindError as exc:
            logger.warning("%s 跳过：%s", reason, exc)
            return

        if not collector.is_trade_day(today):
            # 交易日历为空时 `is_trade_day` 保守返回 False，于是**全新部署的库**
            # 在这里直接 return —— 日历永远采不到，整条定时链一次都跑不起来
            # （2026-09-27 修；日志还会显示成「今天不是交易日」，很有误导性）。
            # ⚠️ 另有「跨年停更」（2026-10-10 加）：日历最大日期早于今天（上游还没
            # 发布次年日历）时同样被判成「不是交易日」，而且**无法自愈** —— 所以
            # 判据从「日历表为空」放宽成「为空**或**已落后」，每天都补一次，上游一
            # 发布次年日历就能自己恢复。两种都先补一次再判断。
            if collector.calendar_needs_refresh():
                logger.info(
                    "%s：交易日历为空或已落后（最大日期早于今天），先补一次再判断", reason
                )
                try:
                    collector.collect_calendar()
                except Exception:  # noqa: BLE001 - 补不到就照旧跳过，别让调度崩掉
                    logger.exception("%s：补交易日历失败", reason)
            if not collector.is_trade_day(today):
                # 占位符是**两个**（跳过的原因 + 哪一天），少传一个会让 logging 抛
                # TypeError —— 它被 logging 自己接住，只往 stderr 打一段栈，日志里
                # 反而看不到「不是交易日」这句（2026-09-27 部署当天实测踩到）
                logger.info("%s 跳过：%s 不是交易日", reason, today)
                return
        if collector.has_collected(today):
            logger.info("%s 跳过：%s 已有数据", reason, today)
        else:
            # 拿不到采集锁时**延后重试**（2026-10-10 修）：会员自选同步 / 个股同步 /
            # 定时采集共用一把锁，15:05 这一趟若被别的任务占着，直接放弃会让
            # 「只能当天取」的涨跌家数永久缺一天。隔几分钟重试若干次，都失败再放弃。
            result = None
            for attempt in range(1, COLLECT_LOCK_RETRIES + 1):
                try:
                    with collect_guard(reason):
                        result = collector.run(today)
                    break
                except CollectionBusy as exc:
                    if attempt >= COLLECT_LOCK_RETRIES:
                        logger.warning(
                            "%s 放弃：重试 %d 次仍拿不到采集锁（%s），"
                            "本轮采集未执行 —— 只能当天取的指标会缺一天",
                            reason,
                            attempt,
                            exc,
                        )
                        # **给尾部链路留一个可见、可补的缺口**（2026-10-11 修）：
                        # 以前这里直接 return，而 tail 闸门在更后面 —— 当天的形态扫描 /
                        # 飞书简报 / DDE 推送一条都不跑，且次日不重扫历史，永久缺失，
                        # 数据管理页还什么都看不出来。写一条 `failed`（tail_done 只认
                        # ok/partial，failed 不挡补跑）：① 页面上看得到这天尾巴没跑；
                        # ② 17:30 / 19:30 的收盘后任务（`_run_late_unguarded` 末尾）会
                        # 据此把当天尾部补掉 —— 那时锁早释放了。
                        # ⚠️ 只记「尾部未跑」，别假装基础采集成功（日线那些仍缺）。
                        # 写之前先看一眼（2026-10-11 同日补）：**拿到锁的那一方**若已经
                        # 把尾部跑完（ok/partial），这条 failed 就是与事实相反的噪声，
                        # 不写。挡不住的只剩「赢家还在跑、12 分钟后才收尾」的罕见交错
                        # —— 那时同日会先后出现 failed 与 ok 两条，message 已注明以后者为准。
                        if tail_done(today):
                            logger.info(
                                "%s：持锁方已完成当天尾部链路，不再写缺口记录", reason
                            )
                            return
                        try:
                            _record_log(
                                today,
                                TAIL_TASK,
                                "failed",
                                0,
                                f"{reason}：主采集重试 {attempt} 次仍拿不到锁，尾部未跑，"
                                "等收盘后任务补（若本日稍后出现 ok/partial 记录，以那条为准）",
                            )
                        except Exception:  # noqa: BLE001 - 记账失败不能盖住主流程
                            logger.warning("写尾部缺口记录失败", exc_info=True)
                        return
                    logger.warning(
                        "%s 拿不到采集锁（第 %d/%d 次），%d 秒后重试：%s",
                        reason,
                        attempt,
                        COLLECT_LOCK_RETRIES,
                        COLLECT_LOCK_RETRY_SECONDS,
                        exc,
                    )
                    time.sleep(COLLECT_LOCK_RETRY_SECONDS)
                except Exception:  # noqa: BLE001 - 定时任务绝不能因异常中断调度
                    logger.exception("%s 失败", reason)
                    return

            # 北京时（2026-10-28 体检）：原来用 `datetime.now()`（本机 naive 时间），
            # 服务器若是 UTC，状态页的「上次运行」会差 8 小时且不带时区。
            # 全项目其余地方一律走 `now_cn()`（见 `timeutil.py`），这里漏了一处。
            self._last_run = now_cn()
            self._last_result = result
            # ⚠️ 只把 `failed` 当失败（2026-10-22 体检）：`lhb` 在 15:05 空返回现在
            # 记 `partial`（东财还没发布，晚间那趟会重采），那是**预期**；用 `!= "ok"`
            # 会让每天 15:05 都刷一条「部分步骤失败」的假告警。单步真失败由 `_step`
            # 记 `failed`，这条判据仍然抓得到。
            failed = [
                name
                for name, step in result.get("steps", {}).items()
                if step.get("status") == "failed"
            ]
            if failed:
                logger.warning("%s 完成但部分步骤失败：%s", reason, failed)
            else:
                logger.info("%s 完成：%s", reason, result.get("trade_date"))

        # 尾部链路每个交易日只跑一次，见 TAIL_TASK。
        # 闸门放在这里而不是 `_catch_up` 里：cron 与启动补采走的是同一个入口，
        # 放在入口内两条路才受同一份记录约束（重启后的补采是重复触发的主要来源）。
        if tail_done(today):
            logger.info("%s：%s 的尾部链路已跑过，跳过", reason, today)
            # 但「部分失败」时补跑**零配额**的派生步骤：日线晚到（配额耗尽后到 20:30
            # 才补上）、或中途某步失败，会让宽度 / 平均股价 / ERP / 基差 / 波指缺当天。
            # 整条尾巴重跑要烧 DDE 与 370 次开盘啦请求，很不划算；而这几步是
            # `refresh()` 自愈型、可重复跑，补一次的代价可以忽略（见 `_heal_derived`）。
            if tail_partial(today):
                self._heal_derived(today)
            return

        # 整条尾巴包进采集锁（2026-09-27 修）：`tail_done` 与 `_mark_tail` 是
        # 「先查后写」，两个 `_run_daily` 并发时（部署日重启、旧进程的尾巴还没跑完）
        # 会**都看到「没跑过」而双跑** —— DDE 全市场扫描一轮十几次调用、板块资金流
        # 三百七十多次请求，纯属白烧。（这道锁以前还要挡并发的
        # `POST /api/admin/collect`，那个接口 2026-09-28 已删 —— 现在并发的来源只有
        # cron 与启动补采两条路，都走这个入口。）
        # 拿不到锁就跳过且**不写标记**（尾巴确实没跑完），下次触发还会再试。
        #
        # `allow_push`：基础采集没采全时**只跳推送、日线/派生步骤照跑**（2026-10-22
        # 体检）。否则基础数据缺的那天也会把一份残缺简报推出去并记 ok —— 而
        # `already_pushed` 只认 ok，之后即便补回数据也永远不重发（见 `_run_tail`）。
        try:
            with collect_guard(f"{reason} 尾部"):
                self._run_tail(
                    today, reason, allow_push=collector.has_collected(today)
                )
        except CollectionBusy as exc:
            logger.warning("%s：尾部链路跳过（%s）", reason, exc)

    def _run_late(self, reason: str = "收盘后补采", skip_done: bool = False) -> None:
        """17:30 那一趟：只补「收盘后才发布」的数据（见 `DailyCollector.run_late`）。

        定时触发的那两趟（17:30 / 19:30）传 `skip_done=False`：它们就是「上游可能
        还没发布，再抓一次」的兜底，全量重跑才对。
        **启动补采 / 回看补采传 `skip_done=True`**：那两条路径是按「服务重启」触发的，
        线上一天重启 28 次就等于整条链跑 28 遍（2026-10-21 实测 EDB 52 次/天、配额
        被打到 9042/9000），已经 ok 的步骤必须跳过 —— 详见 `run_late` 的说明。

        ⚠️ **整趟包进采集锁**（2026-10-10 修）：这一趟里的两融 / 北向走 iFinD EDB，
        而 `_run_daily` 那趟也在花 iFinD 配额 —— 两个 `DailyCollector` **各有各的令牌桶**，
        并发跑等于实际请求速率翻倍，直接触发 iFinD 429（`collect_daily` 顶部「整个采集
        过程必须串行」说的就是这件事，但当时只有 `_run_daily` 自己包了；`_catch_up`
        又会把这两趟**同时**起线程）。
        拿不到锁就跳过：**不会真丢** —— `_catch_up_late` 会回看最近 5 个交易日，
        下一天的这一趟会把它补上。
        """
        today = today_cn()
        try:
            collector = DailyCollector(self.settings)
        except IfindError as exc:
            logger.warning("%s 跳过：%s", reason, exc)
            return

        try:
            with collect_guard(f"{reason} 收盘后"):
                self._run_late_unguarded(collector, today, reason, skip_done)
        except CollectionBusy as exc:
            logger.warning("%s 跳过：%s（等下一趟或次日回看补采）", reason, exc)

    def _run_late_unguarded(
        self, collector: DailyCollector, today: date, reason: str, skip_done: bool = False
    ) -> None:
        """`_run_late` 的主体。单独一个方法只为让上面那个 `with` 包得干净。"""
        # 先把最近漏掉的补上（不受今天是否交易日影响：今天休市也可能漏着上一交易日的）。
        # 放在这里而不是 `_run_late` 末尾：跨天重启时今天可能已经跑过、但漏的那天还没有。
        self._catch_up_late(collector, today, reason)

        # 带日历自愈（2026-11-01）：裸 `is_trade_day` 在日历停更期间保守返回 False，
        # 会让「收盘后链路」跨年那几天静默空跑；日历为空/落后时先补一次再判断。
        if not is_trade_day_fresh(today):
            logger.info("%s 跳过：%s 不是交易日", reason, today)
            return

        try:
            result = collector.run_late(today, skip_done=skip_done)
        except Exception:  # noqa: BLE001 - 定时任务绝不能因异常中断调度
            logger.exception("%s 失败", reason)
            return

        # `skipped` 不算失败：它要么是「上游还没发布」（ETF 22:15 才有）、要么是
        # 「当天已采过」（`skip_done`）。原来把 skipped 也当失败报，重启多的日子
        # 会刷出一堆假的「部分步骤失败」。
        failed, skipped = _split_step_statuses(result.get("steps", {}))
        if skipped:
            logger.info("%s：跳过 %s（当天已采过 / 上游未发布）", reason, skipped)
        if failed:
            logger.warning("%s 完成但部分步骤失败：%s", reason, failed)
        else:
            logger.info("%s 完成：%s", reason, result.get("trade_date"))

        # **顺手补当天的尾部链路**（2026-10-11 修）。15:05 那趟若在锁上重试
        # `COLLECT_LOCK_RETRIES` 次仍失败，会直接放弃、尾部不跑（形态扫描 / 飞书简报 /
        # DDE 推送当天永久缺，次日也不重扫）。这里是当天最晚的两个定时触发点之一
        #（17:30 / 19:30），此刻锁必已释放，而本方法本就在采集锁内，直接补即可。
        # ⚠️ 两道判据缺一不可：
        #   - `tail_done`：正常跑过（ok/partial）就别重复 —— 尾部一遍要花十几次
        #     iFinD 调用 + 三百多次开盘红请求，还会再推一条飞书；
        #   - `has_collected`：只在「当天基础数据确实采到了」时才补 —— 否则形态扫描
        #     扫的是昨天的日线、还会把昨天的结论再推一遍。基础数据都没采到时宁可留缺口，
        #     等启动补采 / 次日回看，也不能推错。
        if not tail_done(today) and collector.has_collected(today):
            logger.info("%s：当天尾部链路还没跑（基础数据已在），顺手补上", reason)
            try:
                self._run_tail(today, f"{reason} 兼补尾部")
            except Exception:  # noqa: BLE001 - 补尾部失败不该拖垮收盘后这一趟
                logger.exception("%s：补当天尾部链路失败", reason)

        # 恐贪要在**两融入库之后**再算一遍（2026-10-31 用户要求）：两融当天到晚上才
        # 发布，15:05 那趟算出的当天读数缺这一项（实测 10-30 只用了 5 项、分数被抬高
        # 约 4 分）。`refresh()` 只读库、重算最近 30 个交易日、幂等且零配额，所以
        # 17:30 / 19:30 / 22:35 各跑一次没负担；哪一趟拿到两融，当晚就修正当天分数。
        self._collect_fear_greed(today, record_failure=False)

        # 指数估值（蛋卷）同理：当日采样常在下午晚些才更新，15:05 那趟只拿到前一日；
        # 晚间再刷一遍（零配额、16 次 HTTP 约 4 秒），当天 PE/PB 分位才不会一直慢一档。
        self._collect_valuation(today, record_failure=False)

        # 期权隐含波动率同理：上交所风险指标当天盘后才发布，晚间再刷最近 3 个交易日
        # （最多 3 次 HTTP），当天读数才不会一直慢一档。
        self._collect_qvix(today, record_failure=False)

        # 15:05 的推送若因「基础采集没采全」被推迟，在这里补推（2026-10-22 复查 P1-2）。
        # 三条定时链（17:30 / 19:30 / 22:35）与启动补采都会走到这里。
        self._push_if_ready(collector, today, reason)

        # 命中 DDE 历史缺口自愈：补最近几个「尾部 partial」交易日里仍不达标的票。
        # 覆盖率达标的票不会再发请求，且每个交易日最多尝试一次（`hit_dde_heal` 标记）。
        self._heal_hit_dde_gaps(today)
        # 命中日线缺口自愈：同套路，补最近 partial 交易日的命中前 N 只日线
        self._heal_hit_kline_gaps(today)

        # 转债强赎提醒必须**排在这里**（2026-10-30 复查 P1-2）：它读的是当天的转债
        # 快照，而快照在 `run_late` 的 `cb` 步骤才采（17:30）。放进 15:05 的复盘简报
        # 里时那一节永远是空的，而且「新进入」只认当天，漏了就永久丢。
        # 这里去重按券记，17:30 / 19:30 / 22:35 三趟只会推一次。
        self._push_cb_redeem(today, reason)

    def _push_cb_redeem(self, trade_date: date, reason: str) -> None:
        """推送「自选里的转债已公告强赎」（见 `push_brief.push_cb_redeem`）。

        失败只记日志、绝不抛：它是提醒，不是采集步骤，不能把已经成功的收盘后这一趟
        记成失败（那样 `has_collected` 与补采逻辑都会跟着乱）。
        """
        from app.jobs.push_brief import push_cb_redeem

        try:
            result = push_cb_redeem(trade_date, self.settings)
        except Exception:  # noqa: BLE001 - 提醒失败不能拖垮调度
            logger.exception("%s：推送转债强赎提醒失败", reason)
            return
        if result.get("status") == "failed":
            logger.warning("%s：转债强赎提醒推送失败：%s", reason, result.get("reason") or "")
        elif result.get("status") == "ok":
            logger.info("%s：转债强赎提醒已推送 %s 只", reason, result.get("rows"))

    def _push_if_ready(
        self, collector: DailyCollector, today: date, reason: str
    ) -> None:
        """基础数据齐了、但当天还没推送成功时，补推收盘简报与形态（2026-10-22 复查 P1-2）。

        **为什么需要单独一步**：15:05 若 `has_collected=False`，`_run_tail` 会跳过
        两步推送（避免发一份缺段的消息），但整条尾巴仍会落一条 **partial** 记录；
        而 `tail_done` 把 partial 也算「跑过」，于是 17:30 / 19:30 / 22:35 都不会
        再走 `_run_tail` —— 推送就再也没人做了（日志还是绿的）。

        `already_pushed` 只认 `ok`：推失败那次不算推过，下一趟会再试；成功之后
        这里只剩一次索引查询，几乎没有成本。

        ⚠️ **两条消息各判各的去重**（2026-10-28 体检）：原来这里只有一道
        `if already_pushed(today): return`，而它查的是**简报**那个任务名。于是
        「简报推成功、形态推送失败」的组合下 —— 尾巴记 partial、`tail_done` 算跑过、
        这里又被简报的去重挡住 —— 那条形态消息**当天再也不会补发**（日志只在数据
        管理页留一条 partial）。两者的发送条件本来就不同（见 `_push_pattern` 的说明），
        去重也必须分开查。
        """
        if not collector.has_collected(today):
            return
        # 尾部压根没跑（不是 partial）：上面那段会走 `_run_tail`，推送在那里做
        if not tail_done(today):
            return
        from app.jobs.push_brief import PUSH_PATTERNS, already_pushed

        pattern = "limit_surge_flat"
        pattern_task = PUSH_PATTERNS[pattern][1]
        try:
            if not already_pushed(today):
                logger.info("%s：基础数据已齐，补推 %s 的收盘简报", reason, today)
                self._push_brief(today)
        except Exception:  # noqa: BLE001 - 补推失败不能拖垮收盘后这一趟
            logger.exception("%s：补推收盘简报失败", reason)
        try:
            if not already_pushed(today, pattern_task):
                logger.info("%s：基础数据已齐，补推 %s 的 %s", reason, today, pattern)
                self._push_pattern(pattern, today)
        except Exception:  # noqa: BLE001 - 同上
            logger.exception("%s：补推 %s 失败", reason, pattern)

        # 15:05 若仅因 push_deferred 记了 partial，晚间推送成功后要补一条复核通过，
        # 否则 20:00 告警仍会误报「尾部链只留下 partial」。
        try:
            if already_pushed(today):
                with session_scope() as session:
                    pattern_failed = bool(
                        session.scalar(
                            select(func.count())
                            .select_from(CollectLog)
                            .where(
                                CollectLog.trade_date == today,
                                CollectLog.task == pattern_task,
                                CollectLog.status == "failed",
                            )
                        )
                    )
                if not pattern_failed:
                    self._clear_push_deferred(today)
        except Exception:  # noqa: BLE001 - 复核失败不该拖垮收盘后这一趟
            logger.exception("%s：push_deferred 复核失败", reason)

    def _clear_push_deferred(self, trade_date: date) -> None:
        """当天尾部唯一失败是 `push_deferred` 且晚间补推完成后，追加一条 `daily_tail ok`。

        背景：2026-10-22 起 15:05 基础采集未齐时 `_run_tail(allow_push=False)` 会跳过
        推送并登记 `push_deferred`，尾部记 partial；晚间 `_push_if_ready` 补推成功后
        原 partial 永远不会更新，20:00 仍会报「尾部链只留下 partial」。这里只在失败
        清单恰好只有 `push_deferred` 时解除，其它步骤失败仍保留 partial；原 partial
        记录保留用于审计。
        """
        with session_scope() as session:
            latest = session.scalars(
                select(CollectLog)
                .where(
                    CollectLog.trade_date == trade_date,
                    CollectLog.task == TAIL_TASK,
                    CollectLog.status == "partial",
                )
                .order_by(CollectLog.id.desc())
            ).first()
            if latest is None:
                return
            message = latest.message or ""
            if "：" not in message:
                return
            failed = {
                item.strip()
                for item in message.split("：", 1)[1].split("、")
                if item.strip()
            }
            if failed != {"push_deferred"}:
                return
            has_ok = session.scalar(
                select(func.count())
                .select_from(CollectLog)
                .where(
                    CollectLog.trade_date == trade_date,
                    CollectLog.task == TAIL_TASK,
                    CollectLog.status == "ok",
                    CollectLog.id > latest.id,
                )
            )
            if has_ok:
                return
        _record_log(
            trade_date,
            TAIL_TASK,
            "ok",
            0,
            "晚间补推后复核通过：push_deferred 已解除（原 15:05 partial 记录保留）",
        )
        logger.info("%s：push_deferred 已解除，补写 daily_tail ok", trade_date)

    def _catch_up_late(self, collector: DailyCollector, today: date, reason: str) -> None:
        """把最近几天漏采的「收盘后那一趟」补上（上限 `CATCHUP_LOOKBACK_TRADING_DAYS`）。

        **为什么要有**：`_run_late` 只看 `today_cn()`，而本机常年关机、重启跨天，
        17:30 那一趟一旦错过，龙虎榜 / 机构席位 / 涨停题材当天就**永久缺** ——
        它们的数据源都按日期给、没有「下次自动补回来」的窗口（两融 / 北向有 30 天
        回看，故不在此列，也不做无谓重采）。

        **判据用 `collect_log`**：某天这三项只要没**全部**落 `ok`，就认为那天漏了，
        整跑一遍 `run_late(day)`（这些步骤都幂等）。只补最近 5 个交易日 —— 上限的
        理由见 `CATCHUP_LOOKBACK_TRADING_DAYS`（避免无限回溯每天重打一遍）。

        `run_late` 会连两融 / 北向一起跑（各有 1 次 EDB 调用），只有确实漏采的日子
        才会走到，且被 5 天上限兜住 —— 为「不漏」付出的这点配额是可以接受的。
        """
        for day in _recent_trade_days(today, CATCHUP_LOOKBACK_TRADING_DAYS):
            # 用「每个任务的最后一条」判：先 ok、后来重跑又失败的日子要能再补
            if _latest_logged_tasks(day, LATE_TASKS, "ok") >= set(LATE_TASKS):
                continue
            try:
                # `skip_done=True`：回看补采只为「补缺口」，已经 ok 的步骤不要再花
                # 一次配额（过去这里整跑一遍，重启多的日子会重复烧 EDB 与涨停题材）。
                result = collector.run_late(day, skip_done=True)
            except Exception:  # noqa: BLE001 - 补历史失败不该中断调度
                logger.exception("%s：回看补采 %s 的收盘后数据失败", reason, day)
                continue
            # `skipped` 不是失败（`skip_done=True` 下「已采过」就是 skipped）——
            # 与 `_run_late_unguarded` 用同一个 helper，免得日志里出现与事实相反的
            # 「本次失败 ['lhb','themes',...]」（2026-10-22 体检）。
            failed, skipped = _split_step_statuses(result.get("steps", {}))
            logger.info(
                "%s：回看补采 %s 的收盘后数据（本次失败 %s；跳过 %s）",
                reason,
                day,
                failed or "无",
                skipped or "无",
            )

    def _catch_up_members(
        self, today: date, reason: str, *, retry_non_ok: bool = False
    ) -> None:
        """把最近几天漏采的「板块成分股预取」补上（上限同上）。

        **为什么要有**：`_run_members` 只看当天，跨天重启时那天的成分股名单就永久缺
        （`api/sector` 只能回落到更早一天，页面显示的不是当天那份）。开盘红的成分股
        接口**历史与当日同一条路径**（`sources/kaipanhong._post` 按日期切历史域名），
        所以传历史日期能真取到那天的名单。

        **判据用 `collect_log`**：某天有 **`ok`** 记录才跳过。只有 `empty`/`failed`
        时的处理分两种（2026-10-30 修）：

        - `retry_non_ok=False`（22:00 / 22:30 / 启动回看）：仍然跳过 —— 否则「当天名单
          一直没发布」的日子会每晚重打约 370 个板块请求；
        - `retry_non_ok=True`（次日早间那趟）：只给**最近一个交易日**一次机会。开盘红
          的当日名单经常要次日早上才发布（实测 10-26 到次日 08:39 才有），而先前写的
          `empty` 记录会把它永久挡在门外 —— 2026-10-29 就是这样丢了一天成分股，
          `sector_daily.leader_name`（页面上的「龙一」）跟着空了一整天。
        """
        for index, day in enumerate(_recent_trade_days(today, CATCHUP_LOOKBACK_TRADING_DAYS)):
            if _logged_tasks(day, (MEMBERS_TASK,), "ok"):
                continue
            if _logged_tasks(day, (MEMBERS_TASK,), None) and not (retry_non_ok and index == 0):
                continue
            try:
                result = SectorCollector(self.settings).collect_all_members(day)
            except Exception:  # noqa: BLE001 - 补历史失败不该中断调度
                logger.exception("%s：回看补采 %s 的成分股失败", reason, day)
                _record_log(day, MEMBERS_TASK, "failed", 0, "回看预取异常")
                continue
            if result.get("aborted"):
                # 那天名单没发布（连 PROBE_BOARDS 个板块都取不到）：记 empty 收口，
                # 免得每晚为它重打一轮请求
                _record_log(day, MEMBERS_TASK, "empty", 0, "回看时开盘红该日名单未发布")
            else:
                _record_log(
                    day,
                    MEMBERS_TASK,
                    "ok",
                    result.get("written", 0),
                    f"回看补采 {result.get('boards', 0)} 个板块，失败 {result.get('failed', 0)} 个",
                )
            logger.info(
                "%s：回看补采 %s 的成分股 —— %d 个板块，写入 %d 行，失败 %d 个",
                reason,
                day,
                result.get("boards", 0),
                result.get("written", 0),
                result.get("failed", 0),
            )

    def _catch_up_backfill(
        self,
        reason: str = "启动补采（回看）",
        wait_for: list[threading.Thread] | None = None,
    ) -> None:
        """回看最近 `CATCHUP_LOOKBACK_TRADING_DAYS` 个交易日，把整条基础采集漏掉的日子补上。

        `_catch_up` 只补「今天」：进程连停几天时（本机常年关机、服务器故障），中间
        那些天就永远空着 —— 而指数 / 涨停三池 / 龙虎榜 / 机构席位 / 板块 / 情绪
        本来都能按日期取（见 `DailyCollector.run_backfill`），不补白不补。

        `wait_for` 是**当天那几趟**的线程：先等它们跑完再动手（2026-10-22 复查 P2，
        原因见 `_start_backfill`）。

        **三道闸**（2026-10-22 加，都在体检报告的第 5 条里）：
        1. 一次最多补 `CATCHUP_BACKFILL_MAX_DAYS` 天 —— 补一天要几十次 iFinD 调用；
        2. 配额到 CORE_ONLY 档就整趟跳过，让路给当天的主线采集；
        3. 每个日子**只尝试一次**：补完写一条 `backfill` 日志收口。否则那些本来就
           补不回来的老日子（三池只留 15 个交易日）每次重启都会再烧一遍配额。

        ⚠️ 第 3 条只对**成功**的日子收口（2026-10-22 体检）：有失败步骤时**不写**
        `backfill` 标记，下次启动再试。原来无论成败都写一条，于是 `backfill_index`
        静默空返回（`_step` 记 ok rows=0）那天被封口后再也不重试；反过来，真失败
        那天也被封口 —— 两种情况都让「日志绿色 + 数据永久缺」成立。重试成本由
        上面两道闸（2 天/次 + CORE_ONLY 跳过）兜住。
        """
        for thread in wait_for or []:
            if thread.is_alive():
                logger.info("%s：等当天的补采（%s）跑完再开始", reason, thread.name)
                thread.join()
        if quota_level(settings=self.settings) >= QuotaLevel.CORE_ONLY:
            logger.info("%s 跳过：配额已到 CORE_ONLY 档，先保证当天采集", reason)
            return
        try:
            collector = DailyCollector(self.settings)
        except IfindError as exc:
            logger.warning("%s 跳过：%s", reason, exc)
            return
        try:
            days = _recent_trade_days(today_cn(), CATCHUP_LOOKBACK_TRADING_DAYS)
        except Exception:  # noqa: BLE001 - 读日历失败不能影响服务启动
            logger.exception("%s：读交易日历失败", reason)
            return

        attempted = 0
        for day in days:
            if attempted >= CATCHUP_BACKFILL_MAX_DAYS:
                break
            if _logged_tasks(day, (BACKFILL_TASK,), None):
                continue  # 这天已经成功补过，不再重复烧配额
            try:
                if collector.has_collected(day):
                    continue
            except Exception:  # noqa: BLE001 - 单天判断失败不该中断其余日子
                logger.exception("%s：检查 %s 是否采过失败", reason, day)
                continue
            try:
                with collect_guard(f"{reason} {day}"):
                    result = collector.run_backfill(day)
            except CollectionBusy as exc:
                # 锁在别处（当天采集 / 个股同步）：什么都没写，不记日志，下次启动再试
                logger.warning("%s 跳过 %s：%s", reason, day, exc)
                continue
            except Exception:  # noqa: BLE001 - 补历史失败不该中断调度
                logger.exception("%s：补采 %s 失败", reason, day)
                continue
            attempted += 1
            failed, skipped = _split_step_statuses(result.get("steps", {}))
            if failed:
                # **不写 `backfill` 标记**：写了就再也轮不到这天（见 docstring）。
                logger.warning(
                    "%s：补采 %s 有失败步骤 %s（跳过 %s），不写收口标记，下次启动再试",
                    reason,
                    day,
                    failed,
                    skipped or "无",
                )
                continue
            _record_log(
                day,
                BACKFILL_TASK,
                "ok",
                0,
                f"回看补采完成（跳过步骤：{'、'.join(skipped) or '无'}）",
            )
            logger.info("%s：补采 %s 完成（跳过：%s）", reason, day, skipped or "无")

    def _run_members(self, reason: str = "板块成分股预取") -> None:
        """22:00 那一趟（+ 22:30 兜底）：把当天的**板块成分股**一次性预取进库。

        为什么单独一趟：开盘红要到**晚上**才发布当天成分股（实测 21:20 还是
        `errcode=1020`、21:55 才有），所以白天点开任何板块都是「0 只 + 一句说明」，
        而发布之后每个板块又要各等几秒现取。这一趟跑完，之后都是读库。
        零 iFinD 配额（开盘红），已在库的板块自动跳过 —— 所以重复触发很便宜。

        **不需要「今天采过没有」那道守卫**：`collect_all_members(only_missing=True)`
        本身就是幂等跳过；也正因为如此，22:30 那趟兜底在正常日子只会打一条
        「都已在库，无需重取」，不必做成条件调度。

        ⚠️ **也包进采集锁**（2026-10-10 修）：它自己不花 iFinD 配额（全是开盘啦），
        但一轮 370 多次请求撞上 `_run_daily` 尾部的几百次请求会互相挤（而 `_catch_up`
        本来是**同时**起三个线程的）。采集锁的语义是「整条采集链串行」，这里同样适用。
        拿不到锁就跳过：22:30 那趟兜底会再来，次日回看也会补。
        """
        today = today_cn()
        try:
            with collect_guard(reason):
                self._run_members_unguarded(today, reason)
        except CollectionBusy as exc:
            logger.warning("%s 跳过：%s（22:30 兜底或次日回看会补）", reason, exc)

    def _catch_up_members_morning(self) -> None:
        """交易日 08:30：补「昨天及更早」漏掉的板块成分股（2026-10-26 加）。

        **为什么要单独一趟**：开盘红发布当天名单的时刻不稳定 —— 2026-10-26 那天
        22:00 与 22:30 两趟都是 `errcode=1020`（未发布），到**次日 08:39** 才取得到。
        而 `sector_daily.leader_name`（页面上的「龙一」）就是这趟顺带写的，于是整个
        10-26 白天 344 个板块里只有 5 个有龙一（用户报「龙一只有银行」）。

        `_catch_up_members` 只看「今天之前」的日子（`_recent_trade_days` 不含 `end`），
        所以不会给今天写 `collect_log` —— 今天那份仍由 22:00 / 22:30 负责。

        `retry_non_ok=True`：前一天的记录若是 `empty`（当晚还没发布），这趟要再试一次，
        否则它会永久缺 —— 见 `_catch_up_members` 的说明。
        """
        if not is_trade_day_fresh(today_cn()):
            return
        try:
            self._catch_up_members(today_cn(), "次日早间补采成分股", retry_non_ok=True)
        except Exception:  # noqa: BLE001 - 定时任务绝不能因异常中断调度
            logger.exception("次日早间补采成分股失败")

    def _run_members_unguarded(self, today: date, reason: str) -> None:
        """`_run_members` 的主体。单独一个方法只为让上面那个 `with` 包得干净。"""
        # 先补最近几天漏掉的（跨天重启时那天的名单就永久缺，见 `_catch_up_members`）。
        #
        # ⚠️ 以前这里**不给「今天」写 collect_log**，理由是「`has_collected` 会把当天任何
        # 一条 failed 当成没采完，让基础采集白跑一遍」。那条判据 2026-10-10 已经收窄成
        # 「只看 `RUN_STEP_TASKS` 里各步的最新状态」，而 `members` 不在那张表里 ——
        # 所以写记录**不会**触发重采（2026-10-28 体检核对）。不写的代价反而更大：
        # 22:00/22:30 这趟的成败在「数据管理」页一行都看不到；而 `_catch_up_members`
        # 的闸门是「该日有 members 记录才跳过」，对当天恒为假 —— 次日必然把前一天当成
        # 漏采再跑一轮，还给它补一条「回看补采 ok」（与事实不符，只靠 `only_missing`
        # 让它多数时候 0 请求而没被发现）。
        self._catch_up_members(today, reason)
        if not is_trade_day_fresh(today):
            logger.info("%s 跳过：%s 不是交易日", reason, today)
            return

        try:
            result = SectorCollector(self.settings).collect_all_members(today)
        except Exception:  # noqa: BLE001 - 定时任务绝不能因异常中断调度
            logger.exception("%s 失败", reason)
            # 记 failed 只是让「数据管理」页看见，并让次日的回看闸门不再误判今天的成败
            #（`members` 不在 `RUN_STEP_TASKS` 里，不会拖累 `has_collected`）
            _record_log(today, MEMBERS_TASK, "failed", 0, "成分股预取异常")
            return

        if result.get("aborted"):
            logger.warning(
                "%s 中止：开盘红 %s 的成分股还没发布（连着 %d 个板块取不到）",
                reason,
                today,
                result.get("failed", 0),
            )
            # 当日取不到就**改补「最近可用的一天」**（2026-10-09 修）。
            # 页面本来就支持「拿最近一份名单 + 当日行情」回落（`api/sector._fallback_members`），
            # 缺的只是那份名单从没被缓存 —— 于是只有**被点开过**的板块才有行，其余永久空白，
            # 面板只能显示一句说明（用户报的「板块成分股还是不显示」就是这个）。
            # 为什么不能只等「当日」：实测它发布得很晚 —— 2026-10-08 连 22:42 都还是
            # `errcode=1020`，而这一趟固定 22:00 / 22:30 跑，等于每晚必空。
            # 补最近可用日之后，每个板块都有名单可回落，页面一打开就能看到票。
            prev = previous_trade_day(today)
            if prev is None:
                _record_log(today, MEMBERS_TASK, "empty", 0, "名单未发布，且没有上一交易日可回落")
                return
            try:
                fallback = SectorCollector(self.settings).collect_all_members(prev)
            except Exception:  # noqa: BLE001 - 回落失败也不能中断调度
                logger.exception("%s 回落补 %s 失败", reason, prev)
                _record_log(today, MEMBERS_TASK, "empty", 0, f"名单未发布，回落补 {prev} 也失败")
                return
            logger.info(
                "%s 回落：%s 还没发布，改补最近可用日 %s —— 共 %d 个板块，写入 %d 行，失败 %d 个",
                reason,
                today,
                prev,
                fallback.get("boards", 0),
                fallback.get("written", 0),
                fallback.get("failed", 0),
            )
            _record_log(
                today,
                MEMBERS_TASK,
                "empty",
                fallback.get("written", 0),
                f"名单未发布，已回落补 {prev}（{fallback.get('boards', 0)} 个板块，"
                f"失败 {fallback.get('failed', 0)} 个）",
            )
            return
        logger.info(
            "%s 完成：%s 共 %d 个板块，写入 %d 行，失败 %d 个",
            reason,
            result.get("trade_date"),
            result.get("boards", 0),
            result.get("written", 0),
            result.get("failed", 0),
        )
        _record_log(
            today,
            MEMBERS_TASK,
            "ok",
            result.get("written", 0),
            # 名单不全的板块数一并写进 message（2026-10-28 复查）：它们仍会落库（比没有好），
            # 但「数据管理」页要能看出今天有几个板块的名单是残缺的
            f"{result.get('boards', 0)} 个板块，失败 {result.get('failed', 0)} 个"
            + (
                f"，名单不全 {result['partial']} 个"
                if result.get("partial")
                else ""
            ),
        )

    def _run_tail(
        self, trade_date: date, reason: str, *, allow_push: bool = True
    ) -> None:
        """采集之后那一串：日线 → 回补 → 形态 → 简报/推送 → DDE → 板块资金流。

        由 `_run_daily` 在**采集锁内**调用（见那里的说明）。

        `allow_push=False` 时**只跳过两步推送**（收盘简报 / 单形态推送），日线、派生
        读数、形态扫描、DDE、板块资金流照跑（2026-10-22 体检）：基础采集没采全的那天
        （`has_collected=False`）如果照样推简报，用户收到的是一份缺段的消息，而且
        `push_brief` 记 `ok`、`already_pushed` 只认 ok —— 之后哪怕数据补回来了也**永远
        不会重发**。`_run_daily` 用 `collector.has_collected(today)` 决定这个开关；
        `_run_late_unguarded` 那条补尾部路径本来就带 `has_collected` 守卫，用默认 True。
        """
        today = trade_date
        # 每次运行先清空失败清单：各步在 except 分支里往这里登记步骤名，末尾据此
        # 决定记 `ok` 还是 `partial`（见 `_mark_tail`）。
        self._tail_failures = []
        self._hit_dde_skipped = False
        # 推送与采集解耦：上面「已有数据」分支会跳过采集，但简报该发还是要发 ——
        # 否则那天采过一遍之后就不会再有简报了。
        self._collect_kline(today)
        # 历史回补排在**形态扫描之前**：它只花固定几十次调用，
        # 而形态扫描是全市场日线的下游，先让历史落库再算，两者不抢
        self._backfill_kline(today)
        # 恐惧贪婪指数：只读库、零 iFinD 配额。排在 `_collect_kline` **之后**是硬要求 ——
        # 「市场宽度」要用当天的全市场个股日线反算，排在它之前会算到昨天的宽度。
        # ⚠️ 这只是**第一版**：两融要晚上才发布，这里算出的当天读数缺那一项。
        # 收盘后那几趟（17:30 / 19:30 / 22:35）会在两融入库后重算并修正当天分数
        # （见 `_run_late_unguarded`），所以页面在 15:05~17:30 之间看到的是初值。
        self._collect_fear_greed(today)
        # 市场宽度温度计：同样只读库（stock_daily 窗口函数反算）、零配额，
        # 依赖与恐贪相同（必须在 `_collect_kline` 之后）。
        self._collect_breadth(today)
        # 平均股价（等权，自算）：同样只读库（stock_daily 全市场均值）、零配额，
        # 依赖与宽度相同（必须在 `_collect_kline` 之后）
        self._collect_avg_price(today)
        # 期指年化基差：走 akshare、零配额；不依赖当日采集结果（期货与现货源
        # 自己带当日收盘），但为了与宽度同一套「日历骨架」口径，也排在采集之后
        self._collect_futures_basis(today)
        # ERP 股债性价比：PE 走 iFinD EDB（日常 1 次调用），挂尾部链、
        # 失败只登记（增强读数）；国债走 akshare 零配额
        self._collect_erp(today)
        # 核心指数估值（PE/PB 近 10 年分位）：走蛋卷公开接口，零 iFinD 配额。
        # 排在 ERP 之后 —— 两者都读估值，但互不依赖；失败只登记，属增强读数
        self._collect_valuation(today)
        # 期权隐含波动率：上交所期权风险指标（官方、零配额）；日常只重算最近几个交易日
        self._collect_qvix(today)
        self._scan_patterns(today)
        # RPS 相对强度：只读库（全市场日线流式复利），零配额；排在形态扫描之后、
        # 命中补数之前 —— 它不依赖形态结果，但要等当天日线落库
        self._scan_rps(today)
        # 命中前 N 只的**日线**补齐：形态页那张 K 线读的就是 `stock_daily`，某只的最后
        # 一根早于最近交易日，图上最新几天就是断的（2026-10-09 用户要求）。
        # 排在形态扫描之后 —— 要先有命中才谈得上「前 50 只」。走免费源为主、
        # 常态零 iFinD 配额，所以**不像 DDE 那一步需要按配额让路**。
        self._backfill_hit_kline(today)
        if allow_push:
            self._push_brief(today)
            # 单独推送的形态：加新形态就在 `PUSH_PATTERNS` 里登记，然后在这里补一行
            self._push_pattern("limit_surge_flat", today)
        else:
            # 基础采集没采全：推送出去只会是一份缺段的消息，且 ok 之后不会再重发。
            # 日线/派生步骤已经照跑，等数据补齐后由 `_push_if_ready` 补推。
            # ⚠️ 必须**记一笔失败**，否则其它步骤都成功时这条尾巴会被 `_mark_tail`
            # 写成 ok，而 `tail_done` 把 ok 当「跑过」→ 再没人补推（2026-10-22 复查 P1-2）。
            self._tail_failures.append("push_deferred")
            logger.warning(
                "%s：基础采集未完成（has_collected=False），本次跳过收盘简报与形态推送；"
                "数据补齐后由收盘后那几趟补推",
                today,
            )
        # 命中前 N 只的 DDE 补齐**排在 DDE 扫描之前**（2026-10-10 用户要求「每天先补齐
        # 命中列表前 50 只」）：这两步都吃 iFinD 配额、共用同一道让路阈值，而「命中前 50 只」
        # 才是当天真正要看的票 —— 先把它补上，配额万一被吃掉时牺牲的是全市场扫描（增强项），
        # 而不是这几只。写库不冲突：这里按区间补历史走 `fill_only`、只写库里没有的日期；
        # `_scan_dde` 随后用 `upsert_fill` 把「当天」覆盖成全市场扫描的**精确值**
        # （区间历史行来源会取整，见 `collect_dde._store`）。
        self._backfill_hit_dde(today)
        # DDE 全市场扫描：这条链上**唯一要花十几二十次调用**的一步（前缀 × 单日）
        self._scan_dde(today)
        # 全市场扫描已经把「当天」这一行写好（覆盖全部 5000+ 只）。回头按真实覆盖率
        # 复核命中前 N 只：若刚才只是当天行冲突（像 2026-12-14 / 12-16），扫描补完
        # 后覆盖率已达标，就不该把整天记成 partial、晚间推一条误导告警。
        self._verify_hit_dde(today)
        # 板块资金流排在**最末尾**：它要用上面 DDE 那一步的逐股净流入，自己还要走
        # 370 多次开盘啦请求（约 2~3 分钟），零 iFinD 配额所以不受配额让路影响 ——
        # 依赖缺失时它自己会跳过（不写一堆 0，见 `collect_board_flow` 的守卫）
        self._collect_board_flow(today)
        self._maybe_remind_calibration(today)
        # 整条尾巴走完才落记录。中途被重启打断（部署）的话记录不写，
        # 下一次启动会重跑一遍 —— 宁可多跑一次，也不要把没跑完的当成跑过了。
        # 有步骤失败时记 `partial`（失败步骤名进 message），不再一律写 `ok`。
        _mark_tail(today, reason, self._tail_failures)

    def _collect_fear_greed(
        self, trade_date: date, *, record_failure: bool = True
    ) -> None:
        """恐惧贪婪指数：只读库、零 iFinD 配额，失败只登记不影响其它步骤。

        `refresh()` 会重算最近 `REFRESH_DAYS` 个交易日，表为空时自动退回全量回补
        （新库 / 新部署第一趟就自带完整历史），所以这里不必区分首次与日常。

        `record_failure=False` 给**收盘后那几趟**用：那里不是尾部链、没有 `partial`
        可记，失败只该进日志。同时它是「补算当天」的第二次机会 —— 两融要晚上才发布，
        15:05 算出的当天读数缺这一项（2026-10-31 实测 10-30 少了 4 分），
        晚上重算后同一天的分数会被 upsert 修正（见 `_run_late_unguarded`）。
        """
        from app.jobs.collect_fear_greed import refresh

        try:
            written = refresh()
        except Exception:  # noqa: BLE001 - 恐贪是增强读数，不该拖垮尾部链
            logger.exception("恐贪指数计算失败")
            if record_failure:
                self._tail_failures.append("fear_greed")
            return
        logger.info("恐贪指数 %s：重算写入 %d 天", trade_date, written)

    def _heal_derived(self, trade_date: date) -> None:
        """补跑尾部链里**零配额**的派生步骤（只在当天尾部只留下 `partial` 时调）。

        **为什么需要**：`tail_done` 把 `partial` 也算「跑过」，于是「日线晚到 / 中途
        配额耗尽」造成的派生序列缺口永远补不回来。2026-10-16 实况：15:05 配额耗尽 →
        全市场日线失败 → 宽度 / ERP / 平均股价算不出当天 → 尾部记 `partial`；20:30
        日线补回来之后，尾部链却已判定「跑过」，这几条序列就一直缺 10-16。

        **为什么只挑这几步**：全是 `refresh()` 自愈型（重算最近若干交易日、重复跑
        无副作用），且零 iFinD 配额（ERP 的 PE 是 1 次 EDB 调用）。`_scan_patterns` /
        `_scan_dde` / 板块资金流**不在这里** —— 它们有副作用或要花几十上百次配额，
        仍然只随整条尾巴跑。
        """
        # 各 `_collect_*` 失败时往这里登记；独立初始化，别沾上一次尾巴的残留
        self._tail_failures = []
        logger.info("尾部部分失败，补跑零配额派生步骤：%s", trade_date)
        self._collect_fear_greed(trade_date)
        self._collect_breadth(trade_date)
        self._collect_avg_price(trade_date)
        self._collect_futures_basis(trade_date)
        self._collect_erp(trade_date)
        self._collect_qvix(trade_date)
        if self._tail_failures:
            logger.warning("派生步骤补跑仍有失败：%s", "、".join(self._tail_failures))

    def _collect_breadth(self, trade_date: date) -> None:
        """市场宽度温度计：只读库（窗口函数反算 stock_daily）、零配额，失败只登记。

        与恐贪同一个自愈策略：`refresh()` 重算最近若干个交易日，表为空时自动
        退回全量回补（新部署第一趟就自带历史）。
        """
        from app.jobs.collect_breadth import refresh

        try:
            written = refresh()
        except Exception:  # noqa: BLE001 - 宽度是增强读数，不该拖垮尾部链
            logger.exception("市场宽度计算失败")
            self._tail_failures.append("breadth")
            return
        logger.info("市场宽度 %s：重算写入 %d 天", trade_date, written)

    def _collect_avg_price(self, trade_date: date) -> None:
        """平均股价（等权，自算）：只读库（stock_daily 全市场均值）、零配额，失败只登记。

        与宽度 / 恐贪同一个自愈策略：`refresh()` 重算最近若干个交易日，这条序列还
        不存在时自动退回全量回补。**必须在 `_collect_kline` 之后** —— 要用当天的
        全市场个股日线。
        """
        from app.jobs.collect_avg_price import refresh

        try:
            written = refresh()
        except Exception:  # noqa: BLE001 - 增强读数，不该拖垮尾部链
            logger.exception("平均股价计算失败")
            self._tail_failures.append("avg_price")
            return
        logger.info("平均股价 %s：重算写入 %d 天", trade_date, written)

    def _collect_qvix(self, trade_date: date, *, record_failure: bool = True) -> None:
        """期权隐含波动率（50ETF / 300ETF）：上交所期权风险指标合成、零 iFinD 配额。

        与其它尾部步骤同一个取舍：**不依赖当天采集结果**（隐含波动率来自期权市场
        自己的链），挂在尾部只是为了和别的指标同一时刻刷新。

        `record_failure=False` 给**收盘后那几趟**用：上交所风险指标当天要等盘后才发布，
        15:05 那趟常只拿到昨天的；晚间再刷一遍（只重算最近 3 个交易日），当天读数才不
        慢一档。那里不是尾部链，失败只进日志、不登记 `_tail_failures`。
        """
        from app.jobs.collect_qvix import QvixStaleError, refresh

        try:
            written = refresh()
        except QvixStaleError as exc:
            # 来源还能取到历史数据、但最新日期明显落后：必须显式失败，不能静默写回
            # 同一批旧数据还记 ok（2026-11-18 起旧源停更 5 周没被发现，2026-12-24 补上）。
            logger.warning("期权波动率来源停更：%s", exc)
            if record_failure:
                self._tail_failures.append("qvix")
                _record_log(trade_date, "qvix", "failed", 0, f"QVIX 数据停更：{exc}"[:240])
            return
        except Exception as exc:  # noqa: BLE001 - 波动率是增强读数，不该拖垮尾部链
            logger.exception("期权波动率采集失败")
            if record_failure:
                self._tail_failures.append("qvix")
                _record_log(trade_date, "qvix", "failed", 0, f"QVIX 采集失败：{type(exc).__name__}: {exc}"[:200])
            return
        logger.info("期权波动率 %s：写入 %d 行", trade_date, written)

    def _collect_futures_basis(self, trade_date: date) -> None:
        """期指年化基差：走 akshare、零配额，失败只登记不影响其它步骤。

        与宽度同一个自愈策略：`refresh()` 重算最近若干个交易日，表为空时自动
        退回全量回补（新部署第一趟就自带历史）。
        """
        from app.jobs.collect_futures_basis import refresh

        try:
            written = refresh()
        except Exception as exc:  # noqa: BLE001 - 基差是增强读数，不该拖垮尾部链
            logger.exception("期指基差计算失败")
            self._tail_failures.append("futures_basis")
            _record_log(trade_date, "futures_basis", "failed", 0, f"期指基差采集失败：{type(exc).__name__}: {exc}"[:200])
            return
        logger.info("期指基差 %s：重算写入 %d 行", trade_date, written)

    def _collect_erp(self, trade_date: date) -> None:
        """ERP 股债性价比：PE 走 iFinD EDB（日常 1 次调用），失败只登记。

        配额或网络失败时整步跳过、次日自愈（`refresh()` 重算最近若干个交易日，
        表为空时自动退回全量回补）—— 增强读数不该拖垮尾部链。
        """
        from app.jobs.collect_erp import refresh

        try:
            written = refresh()
        except Exception as exc:  # noqa: BLE001 - ERP 是增强读数，不该拖垮尾部链
            logger.exception("ERP 计算失败")
            self._tail_failures.append("erp")
            _record_log(trade_date, "erp", "failed", 0, f"ERP 计算失败：{type(exc).__name__}: {exc}"[:200])
            return
        logger.info("ERP %s：重算写入 %d 天", trade_date, written)

    def _collect_valuation(self, trade_date: date, *, record_failure: bool = True) -> None:
        """核心指数估值分位（蛋卷，零 iFinD 配额），失败只登记。

        每次整段重拉（8 个指数 × PE/PB），因为来源会回改最近几周的采样值；
        单个指数失败不影响其它指数（见 `collect_valuation.refresh`）。

        `record_failure=False` 给**收盘后那几趟**用：蛋卷的当日采样常在下午晚些才更新，
        15:05 那趟经常只拿到前一日；晚间再刷一遍（零配额、约 4 秒），当天分位才不落后。
        那里不是尾部链，失败只进日志、不登记 `_tail_failures`。
        """
        from app.jobs.collect_valuation import refresh

        try:
            written = refresh()
        except Exception as exc:  # noqa: BLE001 - 估值是增强读数，不该拖垮尾部链
            logger.exception("指数估值采集失败")
            if record_failure:
                self._tail_failures.append("valuation")
                _record_log(trade_date, "valuation", "failed", 0, f"指数估值采集失败：{type(exc).__name__}: {exc}"[:200])
            return
        logger.info("指数估值 %s：写入 %d 行", trade_date, written)

    def _scan_patterns(self, trade_date: date) -> None:
        """全市场形态扫描。

        零 iFinD 调用、0.7 秒跑完，所以它是最便宜的一环，失败也不必重试 ——
        每天跟一轮就行，漏了第二天自然会有新结果。
        """
        from app.jobs.scan_patterns import scan

        try:
            result = scan(trade_date, self.settings)
        except Exception:  # noqa: BLE001 - 形态是增强，不该影响简报与采集
            logger.exception("形态扫描失败")
            self._tail_failures.append("scan_patterns")
            return
        logger.info(
            "形态扫描完成：%s 条命中 / %s 只票，用时 %ss",
            result.get("rows"),
            result.get("codes"),
            result.get("cost_seconds"),
        )

    def _scan_rps(self, trade_date: date) -> None:
        """全市场 RPS（120/250 日涨幅的横截面分位）。

        零外部请求、零 iFinD 配额，只读 `stock_daily`（流式读约 130 万行）。
        失败只记日志、不登记 `_tail_failures` —— 它不影响简报与推送，
        明天重跑自然补上。
        """
        from app.jobs.scan_rps import scan

        try:
            result = scan(trade_date)
        except Exception:  # noqa: BLE001 - RPS 是增强读数，不该拖垮尾部链
            logger.exception("RPS 扫描失败")
            return
        if result.get("skipped"):
            # 当天日线没采全（覆盖率不到 90%）：不写库，也不当成失败 —— 明天重跑能补
            logger.warning("RPS 扫描跳过 %s：%s", result.get("trade_date"), result["skipped"])
            return
        logger.info(
            "RPS 扫描完成：%s 只 / %s，用时 %ss",
            result.get("rows"),
            result.get("trade_date"),
            result.get("cost_seconds"),
        )

    def _backfill_hit_kline(self, trade_date: date) -> None:
        """把当日命中评分前 N 只（`Settings.kline_hit_top_n`，默认 50）的**日线**补到最近交易日。
        与 `_backfill_hit_dde` 同一口径取票（`collect_dde.top_hit_codes`，就是页面上
        「评分前 50」那批）。为什么要有这一步：形态页那张 K 线读的就是 `stock_daily`，
        某只的最后一根早于最近交易日，图上最新几天就是断的。

        **不需要让路阈值**（与 DDE 那一步不同）：补法走东财 → 腾讯（都免费），iFinD 只
        在两级都不可用时兜底 —— 正常日子 **0 次 iFinD 调用**，不占用基础采集的额度。
        已经到最近交易日的票不发请求（`backfill_top_kline` 先查最后一根），重启重跑不重复花钱。
        失败**登记进 `self._tail_failures`**（原来成功/失败都不落痕）：让它在这天的
        尾部记录里可见，而不是只躺在日志里（见 `_mark_tail`）。
        """
        from app.jobs.scan_patterns import backfill_top_kline

        try:
            result = backfill_top_kline(
                trade_date,
                limit=self.settings.kline_hit_top_n,
                settings=self.settings,
            )
        except Exception as exc:  # noqa: BLE001 - 日线补齐是增强，不该影响调度
            logger.exception("命中日线补齐失败")
            self._tail_failures.append("backfill_hit_kline")
            _record_log(
                trade_date,
                "backfill_hit_kline",
                "failed",
                0,
                f"命中前 {self.settings.kline_hit_top_n} 只日线补齐异常："
                f"{type(exc).__name__}: {exc}"[:200],
            )
            return
        logger.info(
            "命中日线补齐 %s：命中 %s 只 / 需补 %s 只 → 补 %s 只"
            "（东财 %s / 腾讯 %s / iFinD %s，失败 %s），目标日 %s",
            trade_date,
            result.get("codes"),
            result.get("pending"),
            result.get("synced"),
            result.get("via_eastmoney"),
            result.get("via_tencent"),
            result.get("via_ifind"),
            result.get("failed"),
            result.get("want"),
        )
        if result.get("failed"):
            # 逐只补齐失败的票（来源无数据 / 三级源都不可用）只在日志里出现，
            # 登记进失败清单让它在这天的尾部记录里也可见；并把具体代码写进
            # collect_log，数据管理页能直接定位。
            codes = [str(code) for code in (result.get("failed_codes") or [])]
            code_text = "、".join(codes[:5])
            if len(codes) > 5:
                code_text += f" 等 {len(codes)} 只"
            _record_log(
                trade_date,
                "backfill_hit_kline",
                "partial",
                int(result.get("synced") or 0),
                (
                    f"命中前 {self.settings.kline_hit_top_n} 只日线补齐失败 "
                    f"{result.get('failed')} 只"
                    + (f"：{code_text}" if code_text else "")
                )[:300],
            )
            self._tail_failures.append("backfill_hit_kline")

    def _collect_kline(self, trade_date: date) -> None:
        """全市场日线：按需重建股票池，再做当日增量。

        刻意**不放进** `DailyCollector.run()`：那是「手动采集」和回补的入口，
        在那里挂几十次 iFinD 调用会让每次手工补数都变得很重。

        失败只记日志。日线是形态选股的地基，但它塌了不该影响已经采到的基础数据。
        """
        from app.jobs.collect_kline import KlineCollector, has_bars
        from app.jobs.collect_universe import UniverseCollector

        try:
            if has_bars(trade_date):
                logger.info("日线 %s 已在库里，跳过", trade_date)
                return
        except Exception:  # noqa: BLE001 - 守卫查询失败（如 database is locked）不能拖垮尾部
            logger.exception("检查日线是否已在库失败")
            self._tail_failures.append("collect_kline")
            return

        try:
            # 池子七天重建一次，平时这里是跳过
            pool = UniverseCollector(self.settings).collect(trade_date)
            logger.info("股票池：%s（%s）", pool.get("status"), pool.get("codes"))
        except Exception:  # noqa: BLE001 - 建池失败不该挡住日线：旧池还能用
            logger.exception("股票池重建失败，沿用旧池")
            self._tail_failures.append("collect_kline")

        try:
            result = KlineCollector(self.settings).collect(trade_date)
        except Exception:  # noqa: BLE001 - 日线失败不影响已经采到的基础数据
            logger.exception("日线采集失败")
            self._tail_failures.append("collect_kline")
            return
        if result.get("status") == "skipped":
            logger.info("日线跳过：%s", result.get("reason"))
        else:
            logger.info(
                "日线完成：采 %s 天 / %s 行 / %s 次调用，用时 %ss",
                len(result.get("fetched_days") or []),
                result.get("rows"),
                result.get("calls"),
                result.get("cost_seconds"),
            )

    def _backfill_kline(self, trade_date: date) -> None:
        """每天往前啃一小段历史（默认 4 个交易日）。

        为什么要有这一步：2 年窗口 ≈ 500 天 × 14 次 = **7000 次调用**，
        一次拉完比当前口径（5452，2026-10-19）还多 —— 直接顶穿让路阶梯、
        把当天的采集停掉。而历史恰恰是「越早的越补不回来」—— 只能拆成每天一小段，
        跨几个配额周期慢慢铺满。补完之后
        `_needs_day` 全为假，这一步就自动变成 0 调用（每天只多几条本地查询）。

        两条自我保护，见 `Settings` 里的注释：

        - **停手线比让路档更保守**（`kline_backfill_max_ratio` 0.74 vs `PAUSE_KLINE` 档）：
          回补永远不会把当天的日线采集顶停 —— 历史慢慢补，当天的行情缺了就真缺了。
        - `max_days` 卡的是**本轮补几天**（窗口从旧到新推进），不是「只看最近几天」。

        ⚠️ **当天只啃一次**（2026-10-28 体检 P1）：这一步**没有幂等性** —— 每执行一次
        就把窗口再往前推进 `kline_backfill_days` 天（4 天 × 13 次/天 ≈ **52 次** iFinD
        调用）。而 `_mark_tail` 是尾部**最后**才写的，中途被部署重启打断就不会有
        `tail_done`，下次启动补采会重跑整条尾巴 —— 于是同一个交易日可能连啃好几轮。
        其它耗配额的步骤都有各自的守卫（`_collect_kline` 看 `has_bars`、命中 DDE 看
        `dde_coverage`），只有这一步没有；这里补一条 `collect_log` 终态标记做闸门。
        """
        from app.jobs.collect_kline import KlineCollector
        from app.services.usage import quota_status

        # 闸门放在配额查询**之前**：已经啃过的日子连配额接口都不必问
        if _logged_tasks(trade_date, ("backfill_kline",), None):
            logger.info("历史回补 %s 今天已经推进过，跳过", trade_date)
            return

        try:
            usage = quota_status()
        except Exception:  # noqa: BLE001 - 守卫查询失败不能拖垮尾部（见 _collect_kline）
            logger.exception("读取配额用量失败，跳过历史回补")
            self._tail_failures.append("backfill_kline")
            return
        if usage["usage_ratio"] >= self.settings.kline_backfill_max_ratio:
            logger.info(
                "历史回补跳过：本周期已用 %s/%s（%.0f%%），到 %.0f%% 就停手，等配额重置",
                usage["cycle_calls"],
                usage["monthly_quota"],
                usage["usage_ratio"] * 100,
                self.settings.kline_backfill_max_ratio * 100,
            )
            # 落一条 skipped（2026-10-13 加）：与日线/DDE 同理，跳过原来只在日志里。
            # 若走到下面 `KlineCollector` 自己那道让路，它已经写过一条 `kline skipped`，
            # 这里不重复记。
            _record_log(
                trade_date,
                "backfill_kline",
                "skipped",
                0,
                f"到停手线就停（已用 {usage['cycle_calls']}/{usage['monthly_quota']}，"
                f"{usage['usage_ratio'] * 100:.0f}% ≥ "
                f"{self.settings.kline_backfill_max_ratio * 100:.0f}%），等配额重置",
            )
            return

        try:
            result = KlineCollector(self.settings).collect(
                trade_date, full=True, max_days=self.settings.kline_backfill_days
            )
        except Exception:  # noqa: BLE001 - 历史回补失败不该影响别的步骤
            logger.exception("历史回补失败")
            self._tail_failures.append("backfill_kline")
            return
        if result.get("status") == "skipped":
            logger.info("历史回补跳过：%s", result.get("reason"))
            return
        fetched = len(result.get("fetched_days") or [])
        logger.info(
            "历史回补：往前补了 %s 天（%s 次调用），窗口内还剩 %s 天待补",
            fetched,
            result.get("calls"),
            result.get("pending_days"),
        )
        # 终态标记：既是「今天已经推进过」的闸门（见 docstring），也让数据管理页
        # 能看到这一步每天推进了多少（原来只在 app 日志里）。
        _record_log(
            trade_date,
            "backfill_kline",
            "ok",
            fetched,
            f"往前推进 {fetched} 天（{result.get('calls')} 次调用），"
            f"窗口内还剩 {result.get('pending_days')} 天",
        )

    def _push_brief(self, trade_date: date) -> None:
        """交易日收盘后把复盘简报推给用户。

        单独一步而不是塞进 `run()`：`run()` 也是「手动采集」和回补的入口，
        在那里推送会让每次手动补数都发一条消息。

        **失败要能被尾部链路感知**（2026-10-10 修）：`push()` 内部把发送失败
        **吞成返回 `status="failed"`、不抛异常**，原来这里只看异常，于是失败也被
        记成 ok、重启后不会重发。现在把 `failed` 也登记进 `self._tail_failures`
        （这天尾部记 `partial`），重启 / 次日会再试 —— `already_pushed` 只认 `ok`，
        不会挡住重试。
        """
        # 延迟导入：push_brief 要读 collect_daily 的指数口径，模块级导入会成环
        from app.jobs.push_brief import already_pushed, push

        if not self.settings.feishu_push_enabled:
            return
        try:
            if already_pushed(trade_date):
                logger.info("简报 %s 已推送过，跳过", trade_date)
                return
        except Exception:  # noqa: BLE001 - 守卫查询失败不能拖垮尾部
            logger.exception("检查简报是否已推送失败")
            self._tail_failures.append("push_brief")
            return
        try:
            result = push(trade_date, self.settings)
        except Exception:  # noqa: BLE001 - 推送失败绝不能影响调度
            logger.exception("推送 %s 简报失败", trade_date)
            self._tail_failures.append("push_brief")
            return
        if result.get("status") == "failed":
            logger.warning("简报 %s 推送失败：%s", trade_date, result.get("reason") or "")
            self._tail_failures.append("push_brief")
            return
        logger.info("简报 %s：%s %s", trade_date, result.get("status"), result.get("reason") or "")

    def _push_pattern(self, pattern: str, trade_date: date) -> None:
        """把某个形态的命中清单单独推一条（当日没有命中就不推）。

        与复盘简报**分成两条消息**：这条回答的是「今天买什么」，混在复盘里会被淹掉。
        每个形态**各有各的去重任务名**（见 `PUSH_PATTERNS`）—— 共用一条记录的话，
        哪天简报先发成功、这条就被顶掉了，而两者的发送条件本来就不一样。

        失败处理同 `_push_brief`：`push_pattern_brief` 也是返回 `failed` 而不抛。
        """
        # 延迟导入：与 `_push_brief` 同理，避免模块级循环依赖
        from app.jobs.push_brief import PUSH_PATTERNS, already_pushed, push_pattern_brief

        task = PUSH_PATTERNS[pattern][1]
        if not self.settings.feishu_push_enabled:
            return
        try:
            if already_pushed(trade_date, task):
                logger.info("%s %s 已推送过，跳过", pattern, trade_date)
                return
        except Exception:  # noqa: BLE001 - 守卫查询失败不能拖垮尾部
            logger.exception("检查 %s 是否已推送失败", pattern)
            self._tail_failures.append("push_pattern")
            return
        try:
            result = push_pattern_brief(pattern, trade_date, self.settings)
        except Exception:  # noqa: BLE001 - 推送失败绝不能影响调度
            logger.exception("推送 %s 的 %s 失败", trade_date, pattern)
            self._tail_failures.append("push_pattern")
            return
        if result.get("status") == "failed":
            logger.warning(
                "%s %s 推送失败：%s", pattern, trade_date, result.get("reason") or ""
            )
            self._tail_failures.append("push_pattern")
            return
        logger.info(
            "%s %s：%s %s",
            pattern,
            trade_date,
            result.get("status"),
            result.get("reason") or "",
        )

    def _scan_dde(self, trade_date: date) -> None:
        """全市场 DDE 扫描并推送（条件：5日DDE 由负转正，见 `scan_dde` 模块）。

        **每天十几次 iFinD 调用**（代码前缀 × 单个交易日）。配额紧张时先让它停 ——
        它是增强项，而指数 / 涨停 / 板块 / 情绪那条主线才是复盘的地基。让路档位
        与形态日线同一档（`PAUSE_KLINE`），别等它把额度吃到影响次日的基础采集。
        """
        # 延迟导入：与 `_push_brief` 同理，避免模块级循环依赖
        from app.jobs.scan_dde import DDE_SCAN_TASK, run as run_dde_scan
        from app.services.usage import QuotaLevel, level_label, quota_level

        try:
            level = quota_level(trade_date, self.settings)
        except Exception:  # noqa: BLE001 - 守卫查询失败不能拖垮尾部（如 database is locked）
            logger.exception("读取配额档位失败，跳过 DDE 扫描")
            self._tail_failures.append("scan_dde")
            return
        if level >= QuotaLevel.PAUSE_KLINE:
            logger.warning("DDE 扫描跳过：%s", level_label(level))
            # 与 `_backfill_hit_dde` 同理落一条 skipped：这两步是尾部链路里**唯一**
            # 会因配额被整段跳过、且跳过后不留痕的步骤。全市场 DDE 只在当天抓得到
            # （`scan_dde.collect_market` 只认最近交易日），当天不记下来就再也说不清
            # 「这天为什么没有」。
            _record_log(
                trade_date,
                DDE_SCAN_TASK,
                "skipped",
                0,
                f"配额让路，未抓当天全市场 DDE：{level_label(level)}",
            )
            return
        try:
            result = run_dde_scan(trade_date, self.settings)
        except Exception:  # noqa: BLE001 - 扫描失败绝不能影响调度
            logger.exception("DDE 扫描失败")
            self._tail_failures.append("scan_dde")
            return
        logger.info("DDE 扫描 %s：%s", trade_date, result)

    def _backfill_hit_dde(self, trade_date: date) -> None:
        """把当日形态命中里**评分最高的 N 只**的 DDE 补全（`Settings.dde_hit_top_n`）。

        为什么要这一步：个股页 DDE 那一栏要的是**这几只**的历史，而 `_scan_dde` 的全市场
        扫描与请求日期无关、每天只写当天一行。补的票与页面「命中列表」同一口径
        （按股票归并取最高分），否则两边对不上。

        成本 = N 次 iFinD 调用/交易日（默认 50 ≈ 1100 次/月，约占一个周期额度的 16%），
        所以跟着让路阶梯走：配额紧张时会停它 —— 但**从 2026-10-16 起不再是第一个**。
        ETF（59 次/天）挪到了它前面：ETF 停了只影响净申赎面板的一个点，而这一步
        有每天可见的下游（选股榜的 DDE 栏）。原委见 `services.usage` 的日耗表。

        **排在 `_scan_dde` 之前**（2026-10-10 起）：两步吃的是同一份额度，先把这几只
        当天真正要看的票保住；配额不够时让全市场扫描让路，而不是让这 50 只落空。
        已经补够的票不发请求（见 `backfill_top_hits`），重启重跑不会重复花钱。

        失败**登记进 `self._tail_failures`**（原来成功/失败都不落痕）：`backfill_top_hits`
        内部把「逐只失败」吞掉、并在高失败率时**提前 break**（见那条 `logger.warning`
        "命中 DDE 补齐提前停止"），它只体现在返回的 `failed` 上 —— 不登记的话这天
        尾部仍记 `ok`，那几十只票永远补不回来也没人知道。

        失败时把失败的股票代码与原因写进 `collect_log`（2026-12-16 加）：原来只有
        「尾部链路部分失败：backfill_hit_dde」一句，数据管理页看不出是哪只票、什么错，
        必须登服务器翻 journal。现在页面直接能看到 `300880（IntegrityError: ...）`。
        """
        from app.jobs.collect_dde import backfill_top_hits
        from app.services.usage import QuotaLevel, level_label, quota_level

        try:
            level = quota_level(trade_date, self.settings)
        except Exception as exc:  # noqa: BLE001 - 守卫查询失败不能拖垮尾部（如 database is locked）
            logger.exception("读取配额档位失败，跳过命中 DDE 补齐")
            self._tail_failures.append(HIT_DDE_TASK)
            _record_log(
                trade_date,
                HIT_DDE_TASK,
                "failed",
                0,
                f"读取配额档位失败：{type(exc).__name__}: {exc}"[:200],
            )
            return
        if level >= QuotaLevel.PAUSE_HIT_DDE:
            # ⚠️ 这一档是**让路阶梯的第二级**（70 次/天、纯增强）：额度再紧一点就停它。
            # 排第一级的是 ETF（59 次/天，2026-10-16 对调）—— 同为增强，但 ETF 的下游
            # 只有净申赎面板的一个点，损失比这 50 只的 DDE 栏小
            self._hit_dde_skipped = True
            logger.warning("命中 DDE 补齐跳过：%s", level_label(level))
            # 落一条 skipped 记录（2026-10-13 加）：配额让路原来只写 logger.warning，
            # `collect_log` 里连一行都没有 → 数据管理页看不出这天缺了 DDE，而尾部仍记
            # `ok`（跳过不进 `_tail_failures`）。10-12 就这么静默丢了一天全市场 DDE，
            # 事后查库才发现只有 34 只。任务名与 `_tail_failures` 用同一个，便于对照。
            _record_log(
                trade_date,
                HIT_DDE_TASK,
                "skipped",
                0,
                f"配额让路，未补命中前 {self.settings.dde_hit_top_n} 只的 DDE 历史：{level_label(level)}",
            )
            return
        try:
            result = backfill_top_hits(
                trade_date,
                days=self.settings.dde_hit_days,
                limit=self.settings.dde_hit_top_n,
            )
        except Exception as exc:  # noqa: BLE001 - 这是增强项，不该影响调度
            logger.exception("命中 DDE 补齐失败")
            self._tail_failures.append(HIT_DDE_TASK)
            _record_log(
                trade_date,
                HIT_DDE_TASK,
                "failed",
                0,
                f"命中前 {self.settings.dde_hit_top_n} 只 DDE 补齐异常："
                f"{type(exc).__name__}: {exc}"[:200],
            )
            return
        logger.info(
            "命中 DDE 补齐 %s：命中 %s 只 / 需补 %s 只 → 写 %s 行（%s 次调用，失败 %s），窗口 %s",
            trade_date,
            result.get("codes"),
            result.get("pending"),
            result.get("written"),
            result.get("calls"),
            result.get("failed"),
            result.get("window"),
        )
        if result.get("failed"):
            failed = int(result.get("failed") or 0)
            codes = [str(code) for code in (result.get("failed_codes") or [])]
            details = [str(item) for item in (result.get("failed_details") or [])]
            code_text = "、".join(codes[:5])
            if len(codes) > 5:
                code_text += f" 等 {len(codes)} 只"
            message = f"命中前 {self.settings.dde_hit_top_n} 只 DDE 补齐失败 {failed} 只"
            if code_text:
                message += f"：{code_text}"
            if details:
                message += "；" + "；".join(details[:2])
            _record_log(
                trade_date,
                HIT_DDE_TASK,
                "partial",
                int(result.get("written") or 0),
                message[:300],
            )
            self._tail_failures.append(HIT_DDE_TASK)

    def _verify_hit_dde(self, trade_date: date) -> None:
        """全市场扫描后按**真实覆盖率**复核命中前 N 只的 DDE（2026-12-16 加）。

        背景：2026-12-14 / 12-16 的告警都是「iFinD 对同一天返回两行 → 插入撞主键」，
        而那一行随后就被 `_scan_dde` 的全市场扫描写好了；失败只发生在扫描前，数据其实
        不缺。原来只要 `backfill_hit_dde` 记了失败，整条尾部就 partial、20:00 必推
        一条告警。这里在 `_scan_dde` 之后按覆盖率复核：达标就把失败从清单里撤掉
        （尾部落 ok），确实还缺历史（像 2026-12-11 的 600777）才保留失败并写清缺口。
        配额让路（`_hit_dde_skipped`）是预期行为，不参与复核。
        """
        if getattr(self, "_hit_dde_skipped", False):
            return
        if HIT_DDE_TASK not in self._tail_failures:
            return
        from app.jobs.collect_dde import (
            FILL_RATIO,
            dde_coverage,
            recent_trade_days,
            top_hit_codes,
        )

        try:
            codes = top_hit_codes(trade_date, self.settings.dde_hit_top_n)
            trade_days = recent_trade_days(self.settings.dde_hit_days, until=trade_date)
            if not codes or not trade_days:
                return
            start, end = trade_days[0], trade_days[-1]
            need = int(len(trade_days) * FILL_RATIO)
            have = dde_coverage(codes, start, end)
        except Exception:  # noqa: BLE001 - 复核只是减少误报，失败时保留原失败状态
            logger.exception("命中 DDE 覆盖率复核失败，保留原失败记录")
            return

        missing = [code for code in codes if have.get(code, 0) < need]
        if not missing:
            self._tail_failures = [name for name in self._tail_failures if name != HIT_DDE_TASK]
            _record_log(
                trade_date,
                HIT_DDE_TASK,
                "ok",
                len(codes),
                f"覆盖率复核通过：命中前 {len(codes)} 只 DDE 均达 "
                f"{need}/{len(trade_days)}（失败部分已由后续扫描补齐）",
            )
            logger.info(
                "命中 DDE 覆盖率复核 %s：%d 只全部达标，撤回 backfill_hit_dde 失败记录",
                trade_date,
                len(codes),
            )
            return

        detail = "、".join(
            f"{code}({have.get(code, 0)}/{len(trade_days)})" for code in missing[:5]
        )
        if len(missing) > 5:
            detail += f" 等 {len(missing)} 只"
        _record_log(
            trade_date,
            HIT_DDE_TASK,
            "partial",
            0,
            f"覆盖率复核仍有缺口：{len(missing)}/{len(codes)} 只未达 "
            f"{need}/{len(trade_days)}：{detail}"[:300],
        )

    def _heal_hit_dde_gaps(self, today: date) -> None:
        """补最近几个「尾部 partial」交易日里命中前 N 只的 DDE 历史缺口（限额、幂等）。

        为什么要有：像 2026-12-11 的 600777，失败时丢了 9 个交易日；后续扫描只写
        「当天」一行，历史缺口不会自己回来，之前只能人工补。这里在晚间链（17:30 /
        19:30 / 22:35 与启动补采）里自动回看最近 `CATCHUP_LOOKBACK_TRADING_DAYS` 天，
        只处理 `daily_tail` 仍是 partial 且覆盖率不达标的票。

        限额与幂等：
        - 每个交易日只尝试一次（写一条 `hit_dde_heal` 日志作为标记），失败也不反复烧配额；
        - 单日最多重试 `HIT_DDE_HEAL_MAX_CODES` 只（新股 / 来源缺历史的票覆盖率永远不达标）；
        - 配额处于让路档时整段跳过。
        """
        from app.jobs.collect_dde import (
            FILL_RATIO,
            backfill_top_hits,
            dde_coverage,
            recent_trade_days,
            top_hit_codes,
        )
        from app.services.usage import QuotaLevel, level_label, quota_level

        try:
            days = _recent_trade_days(today, CATCHUP_LOOKBACK_TRADING_DAYS)
        except Exception:  # noqa: BLE001 - 自愈失败不能拖垮收盘后这一趟
            logger.exception("读取近期交易日失败，跳过命中 DDE 缺口自愈")
            return
        if not days:
            return
        try:
            level = quota_level(today, self.settings)
        except Exception:  # noqa: BLE001
            logger.exception("读取配额档位失败，跳过命中 DDE 缺口自愈")
            return

        for day in days:
            with session_scope() as session:
                attempted = session.scalar(
                    select(func.count())
                    .select_from(CollectLog)
                    .where(
                        CollectLog.trade_date == day,
                        CollectLog.task == HIT_DDE_HEAL_TASK,
                    )
                )
            if attempted:
                continue
            if not tail_partial(day):
                continue
            if level >= QuotaLevel.PAUSE_HIT_DDE:
                logger.info("命中 DDE 缺口自愈跳过（%s）：%s", day, level_label(level))
                continue
            try:
                codes = top_hit_codes(day, self.settings.dde_hit_top_n)
                trade_days = recent_trade_days(self.settings.dde_hit_days, until=day)
                if not codes or not trade_days:
                    continue
                start, end = trade_days[0], trade_days[-1]
                need = int(len(trade_days) * FILL_RATIO)
                have = dde_coverage(codes, start, end)
                gaps = [code for code in codes if have.get(code, 0) < need]
                if not gaps:
                    _record_log(day, HIT_DDE_HEAL_TASK, "skipped", 0, "复核无缺口，无需自愈")
                    continue
                retry = gaps[:HIT_DDE_HEAL_MAX_CODES]
                result = backfill_top_hits(
                    day,
                    days=self.settings.dde_hit_days,
                    limit=self.settings.dde_hit_top_n,
                    only_codes=retry,
                )
            except Exception as exc:  # noqa: BLE001 - 自愈失败不该拖垮收盘后这一趟
                logger.exception("%s：命中 DDE 缺口自愈失败", day)
                _record_log(
                    day,
                    HIT_DDE_HEAL_TASK,
                    "failed",
                    0,
                    f"自愈失败：{type(exc).__name__}: {exc}"[:200],
                )
                continue
            status = "partial" if result.get("failed") else "ok"
            detail = "、".join(
                f"{code}({have.get(code, 0)}/{len(trade_days)})" for code in retry
            )
            _record_log(
                day,
                HIT_DDE_HEAL_TASK,
                status,
                int(result.get("written") or 0),
                f"命中 DDE 缺口自愈：待补 {len(gaps)} 只，本轮重试 {len(retry)} 只（{detail}）"
                f"→ 写 {result.get('written', 0)} 行 / {result.get('calls', 0)} 次调用，"
                f"失败 {result.get('failed', 0)}"[:300],
            )
            logger.info(
                "%s：命中 DDE 缺口自愈 %s，写入 %s 行",
                day,
                status,
                result.get("written", 0),
            )

    def _heal_hit_kline_gaps(self, today: date) -> None:
        """补最近几个「尾部 partial」交易日里命中前 N 只的日线缺口（限额、幂等）。

        与 `_heal_hit_dde_gaps` 同套路：只在晚间链/启动补采回看最近几个交易日，
        只处理 `daily_tail` 仍是 partial 的日子；每个交易日最多尝试一次
        （写 `hit_kline_heal` 日志作为标记），已补齐的票在 `backfill_top_kline`
        里按「最后一根 < 最近交易日」判据自动跳过，不会重复请求。
        """
        from app.jobs.scan_patterns import backfill_top_kline

        try:
            days = _recent_trade_days(today, CATCHUP_LOOKBACK_TRADING_DAYS)
        except Exception:  # noqa: BLE001 - 自愈失败不能拖垮收盘后这一趟
            logger.exception("读取近期交易日失败，跳过命中日线缺口自愈")
            return
        for day in days:
            with session_scope() as session:
                attempted = session.scalar(
                    select(func.count())
                    .select_from(CollectLog)
                    .where(
                        CollectLog.trade_date == day,
                        CollectLog.task == HIT_KLINE_HEAL_TASK,
                    )
                )
            if attempted or not tail_partial(day):
                continue
            try:
                result = backfill_top_kline(
                    day,
                    limit=self.settings.kline_hit_top_n,
                    settings=self.settings,
                )
            except Exception as exc:  # noqa: BLE001 - 自愈失败不该拖垮收盘后这一趟
                logger.exception("%s：命中日线缺口自愈失败", day)
                _record_log(
                    day,
                    HIT_KLINE_HEAL_TASK,
                    "failed",
                    0,
                    f"自愈失败：{type(exc).__name__}: {exc}"[:200],
                )
                continue
            failed = int(result.get("failed") or 0)
            codes = [str(code) for code in (result.get("failed_codes") or [])]
            code_text = "、".join(codes[:5])
            if len(codes) > 5:
                code_text += f" 等 {len(codes)} 只"
            status = "partial" if failed else "ok"
            _record_log(
                day,
                HIT_KLINE_HEAL_TASK,
                status,
                int(result.get("synced") or 0),
                (
                    f"命中日线缺口自愈：需补 {result.get('pending', 0)} 只 → "
                    f"补 {result.get('synced', 0)} 只，失败 {failed} 只"
                    + (f"：{code_text}" if code_text else "")
                )[:300],
            )
            logger.info(
                "%s：命中日线缺口自愈 %s（补 %s / 失败 %s）",
                day,
                status,
                result.get("synced", 0),
                failed,
            )

    def _collect_board_flow(self, trade_date: date) -> None:
        """板块资金流：开盘啦成分股 × 逐股净流入（见 `collect_board_flow` 模块）。

        零 iFinD 配额，但要 2~3 分钟、且**依赖 `_scan_dde` 的结果** —— 依赖不在时
        它自己会跳过并记日志（不写一堆 0）。失败只记日志，不影响别的步骤。
        """
        from app.jobs.collect_board_flow import aggregate

        try:
            result = aggregate(trade_date, self.settings)
        except Exception:  # noqa: BLE001 - 板块资金流是增强，不该影响调度
            logger.exception("板块资金流聚合失败")
            self._tail_failures.append("collect_board_flow")
            return
        logger.info(
            "板块资金流 %s：%s 个板块 → 写 %s 行（名单 %s，逐股覆盖 %s 只，用时 %ss）",
            trade_date,
            result.get("boards"),
            result.get("written"),
            result.get("member_date"),
            result.get("stocks"),
            result.get("cost_seconds"),
        )
        # 熔断中断 = 当天资金流残缺，让尾部链路记 partial（否则会被当成跑完了）
        if result.get("status") != "ok":
            self._tail_failures.append("collect_board_flow")

    def _maybe_remind_calibration(self, trade_date: date) -> None:
        """每隔 `CALIBRATION_INTERVAL_DAYS` 天提醒一次配额对账。

        用「距上次提醒过了多少天」判断，而**不用 APScheduler 的间隔触发器**：
        后者的计时器在内存里，服务一重启就从头计时 —— 而这个服务每次部署都会重启，
        那样永远等不到 15 天。
        """
        from app.jobs.push_brief import (
            CALIBRATION_INTERVAL_DAYS,
            last_calibration_reminder,
            push_calibration_reminder,
        )

        if not self.settings.feishu_push_enabled:
            return
        try:
            last = last_calibration_reminder()
        except Exception:  # noqa: BLE001 - 守卫查询失败不能拖垮尾部（如 database is locked）
            logger.exception("读取上次对账提醒日期失败，跳过本次提醒")
            return
        if last is not None and (trade_date - last).days < CALIBRATION_INTERVAL_DAYS:
            return
        try:
            result = push_calibration_reminder(trade_date, self.settings)
        except Exception:  # noqa: BLE001 - 推送失败绝不能影响调度
            logger.exception("推送 %s 对账提醒失败", trade_date)
            return
        logger.info(
            "对账提醒 %s：%s %s",
            trade_date,
            result.get("status"),
            result.get("reason") or "",
        )

    def _catch_up(self) -> None:
        """启动补采：本机不常开，错过采集时刻后开机也要补上。

        放后台线程跑，否则会阻塞服务启动好几秒。
        """
        # 当天那几趟先起；回看补采要**等它们跑完**再开始（见方法末尾）。
        today_threads: list[threading.Thread] = []
        now = now_cn()
        if (now.hour, now.minute) < (
            self.settings.collect_hour,
            self.settings.collect_minute,
        ):
            # 还没到今天该采集的时刻：没有「当天」的补采，但历史缺口照样要回看
            self._start_backfill(today_threads)
            return

        logger.info("已过采集时刻，后台检查是否需要补采")
        thread = threading.Thread(
            target=self._run_daily,
            kwargs={"reason": "启动补采"},
            name="collect-catchup",
            daemon=True,
        )
        thread.start()
        today_threads.append(thread)

        # 收盘后那一趟也补：服务一直开着时调度器会自己触发，但「17:30 之后才起来」
        # （部署、重启）就会错过 —— 那天的龙虎榜就再没人去采了（这正是要修的那个坑）。
        # 上面那个早返回不用担心：`now < 15:05` 时必然也 `< 17:30`。
        if (now.hour, now.minute) >= (
            self.settings.late_collect_hour,
            self.settings.late_collect_minute,
        ):
            late = threading.Thread(
                target=self._run_late,
                # 启动补采走 `skip_done=True`：每次部署/重启都会走到这里，已经采到的
                # 步骤不能再花一遍配额（线上 10-21 重启 28 次 = 整链跑 20 多轮）。
                kwargs={"reason": "启动补采（收盘后）", "skip_done": True},
                name="collect-catchup-late",
                daemon=True,
            )
            late.start()
            today_threads.append(late)

        # 成分股预取也补：22:00 那次常常正好撞上部署/重启（本机更是常年关机）。
        # **重复触发不贵**：`collect_all_members(only_missing=True)` 会把已在库的板块
        # 全部跳过，真跑完过的一轮只会打一条「都已在库」的日志。
        if (now.hour, now.minute) >= (
            self.settings.members_collect_hour,
            self.settings.members_collect_minute,
        ):
            members = threading.Thread(
                target=self._run_members,
                kwargs={"reason": "启动补采（成分股）"},
                name="collect-catchup-members",
                daemon=True,
            )
            members.start()
            today_threads.append(members)

        self._start_backfill(today_threads)

    def _start_backfill(self, wait_for: list[threading.Thread]) -> None:
        """启动「回看历史缺口」的线程，排在当天那几趟**之后**（2026-10-22 复查 P2）。

        为什么不能并行：`_catch_up_backfill` 一跑就是十几分钟、全程占着采集锁
        （每天几十次 iFinD 调用），而当天那几趟拿不到锁的代价更重 ——
        `_run_daily` 重试约 12 分钟就放弃（当天只能当天取的指标缺一天），
        `_run_late` / `_run_members` 更是**直接跳过**、不重试。
        今天的数据永远比历史缺口要紧，所以让它 join 完当天那几趟再开始。
        """
        threading.Thread(
            target=self._catch_up_backfill,
            kwargs={"wait_for": list(wait_for)},
            name="collect-catchup-backfill",
            daemon=True,
        ).start()


_scheduler: DailyScheduler | None = None


def start_scheduler() -> DailyScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = DailyScheduler()
    _scheduler.start()
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown()
        _scheduler = None


def get_scheduler() -> DailyScheduler | None:
    return _scheduler
