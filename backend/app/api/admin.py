"""数据管理接口。**整个 `/api/admin` 都是管理员专属**（见下面 router 的 dependencies）。"""

import logging
import secrets
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_research_writable
from app.db import get_research_db, get_user_db
from app.jobs.collect_daily import CollectionBusy, DailyCollector, collect_guard
from app.jobs.scheduler import get_scheduler
from app.models import (
    AppUser,
    CollectLog,
    IndexDaily,
    InviteCode,
    Lhb,
    LimitPool,
    MarketSentiment,
    SectorDaily,
    StockConcept,
    StockDaily,
)
from app.schemas import (
    AdminStatus,
    CollectLogOut,
    DisabledIn,
    IfindQuota,
    InviteIn,
    InviteOut,
    MemberOut,
    ResetPasswordIn,
    SchedulerStatus,
    TableCoverage,
)
from app.services import auth
from app.services.auth import require_admin
from app.services.trend_engine import api_cache_runtime as api_cache
from app.services.usage import quota_status
from app.sources.ifind import IfindError
from app.timeutil import now_cn, today_cn

logger = logging.getLogger(__name__)

# ⚠️ `dependencies=[Depends(require_admin)]` 挂在**路由级**，而不是逐个接口挂：
# 这里每一条都能触发采集（烧 iFinD 配额），漏挂一条就是一个洞，
# 而且将来往这个文件加接口的人很容易忘了 —— 挂在 router 上就忘不掉。
router = APIRouter(
    prefix="/api/admin", tags=["数据管理"], dependencies=[Depends(require_admin)]
)


# 邀请码用的字母表：**去掉了 0 O 1 l I** 这些手抄/口述时容易认错的。
# 邀请码是要发给人、可能被念出来的东西，可读性比多几个比特重要。
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
# 8 位 ≈ 32^8 ≈ 1.1e12 种，配合登录/注册限流足够；再短就开始担心被猜
_CODE_LENGTH = 8
# 一次最多生成几个：上限写在 `InviteIn.count`（le=20）—— 超出直接 422，
# 这里不再静默截断（2026-11-04）


def _build_collector() -> DailyCollector:
    try:
        return DailyCollector()
    except IfindError as exc:
        # 密钥缺失属于配置问题，给 400 而不是 500
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _coverage(session: Session, model, label: str) -> TableCoverage:
    """按「不同交易日数」统计覆盖，而不是行数 —— 指数表一天有 5 行。"""
    return TableCoverage(
        label=label,
        days=session.scalar(
            select(func.count(func.distinct(model.trade_date)))
        ) or 0,
        latest=session.scalar(select(func.max(model.trade_date))),
    )


# 「各表覆盖」缓存（2026-10-22 体检）：这里 7 张表各一次 COUNT(DISTINCT trade_date)
# + MAX(trade_date)，个股日线是百万行级别，实测一次要几百毫秒 —— 而这个页面每次打开
# 都会请求。这些数字一天最多变一次，缓存 10 分钟足够；`data_days` 与最新日期仍实时查
# （都走索引，很便宜）。
_COVERAGE_TTL = timedelta(minutes=10)
#: M6.7.6 B6：缓存键走 HistoricalApiCacheIdentity（current snapshot，无历史维度）。
_COVERAGE_KEY = api_cache.display_cache_key(
    "admin.coverage_all", {"tables": "index,limit,lhb,sector,concept,stock,sentiment"}
)
_coverage_cache: tuple[datetime, dict] | None = None


def _coverage_all(session: Session) -> list[TableCoverage]:
    global _coverage_cache
    now = datetime.now()
    if _coverage_cache is not None and now - _coverage_cache[0] < _COVERAGE_TTL:
        valid, cached = api_cache.unwrap_cache_value(
            _coverage_cache[1],
            key=_COVERAGE_KEY,
            query_mode=api_cache.CURRENT_SNAPSHOT_ONLY,
        )
        if valid:
            return cached
    rows = [
        _coverage(session, IndexDaily, "指数日线"),
        _coverage(session, LimitPool, "涨停三池"),
        _coverage(session, Lhb, "龙虎榜"),
        _coverage(session, SectorDaily, "板块行情"),
        _coverage(session, StockConcept, "涨停题材"),
        _coverage(session, StockDaily, "个股日线"),
        _coverage(session, MarketSentiment, "情绪指标"),
    ]
    _coverage_cache = (
        now,
        api_cache.wrap_cache_value(
            _COVERAGE_KEY, rows, query_mode=api_cache.CURRENT_SNAPSHOT_ONLY
        ),
    )
    return rows


def _invalidate_coverage_cache() -> None:
    """清「各表覆盖」缓存。

    为什么要有它：覆盖数字缓存 10 分钟，而**手动回补 / 近端补数 / 形态扫描**都会
    当场写库 —— 不清的话管理员刚跑完回补打开页面，看到的还是旧数字，会把「回补
    成功」误判成「没生效」。定时采集不在这里清（没有请求上下文），由 TTL 兜底，
    最多晚 10 分钟。
    """
    global _coverage_cache
    _coverage_cache = None


@router.get("/status", response_model=AdminStatus)
def status(session: Session = Depends(get_research_db)) -> AdminStatus:
    """采集状态：各表覆盖、定时任务、最近采集日志（全部读 Research DB）。"""
    logs = list(
        session.scalars(select(CollectLog).order_by(CollectLog.id.desc()).limit(30))
    )
    scheduler = get_scheduler()
    scheduler_status = (
        scheduler.status()
        if scheduler is not None
        else {
            # 调度器不存在（理论上不可达，纯防御）：字段必须与
            # `schemas.SchedulerStatus` 一一对应，缺一个 model_validate 就 500
            "enabled": False,
            "running": False,
            "collect_time": "",
            # 收盘后那两趟 / 成分股两趟的时刻与下次运行时间，没有调度器时无从谈起
            "late_collect_time": "",
            "late_retry_time": "",
            "members_collect_time": "",
            "members_retry_time": "",
            "catchup_on_start": False,
            "next_run_time": None,
            "late_next_run_time": None,
            "last_run": None,
            "last_result": None,
        }
    )
    return AdminStatus(
        latest_sentiment_date=session.scalar(select(func.max(MarketSentiment.trade_date))),
        latest_limit_pool_date=session.scalar(select(func.max(LimitPool.trade_date))),
        latest_lhb_date=session.scalar(select(func.max(Lhb.trade_date))),
        latest_index_date=session.scalar(select(func.max(IndexDaily.trade_date))),
        data_days=session.scalar(select(func.count()).select_from(MarketSentiment)) or 0,
        coverage=_coverage_all(session),
        scheduler=SchedulerStatus.model_validate(scheduler_status),
        recent_logs=[CollectLogOut.model_validate(log) for log in logs],
        ifind_quota=IfindQuota.model_validate(quota_status()),
    )


# 这里原来有个 `POST /api/admin/collect`（手动跑一次完整采集）。**2026-09-28 删掉了**，
# 用户要求「删掉手动采集按钮，禁止手动采集」。
#
# 起因：当天有个自动化代理在测顶栏时误点了首页工具栏上的「采集」，于是白跑一轮
# （约 50 次 iFinD 调用）—— 采集是这一站唯一「点一下就花钱」的操作，而它本来就不需要
# 手动跑（每天收盘后自动跑 + 错过时刻的启动补采）。
#
# ⚠️ 真需要强制重采时的替代办法（都不需要这个接口）：
#   1. 重启服务 —— `start()` 里的「启动补采」会在当天数据缺失或有失败步骤时补跑
#      （`sudo systemctl restart fupan`）
#   2. 要补历史某几天：`POST /api/admin/backfill`（那个还在，它是「补数」不是「采集」）
# 判断依据见 `collect_daily.has_collected`：情绪表有当天数据，且 `run()` 每一步
# 当天**都有日志行**（缺席说明那次采集被中途打断）**且**没有 failed 步骤。


@router.post("/kline/recent")
def kline_recent(
    days: int = Query(60, ge=20, le=120, description="补最近多少个交易日"),
    trade_date: date | None = Query(None, alias="date"),
    _writable: None = Depends(require_research_writable),
) -> dict:
    """补齐最近 N 个交易日的全市场日线（辉宾/形态需要连续近端 K 线）。

    S6.2：研究库写入型管理接口，灰度形态下直接 503。
    """
    from app.jobs.collect_kline import KlineCollector

    try:
        with collect_guard("近端日线"):
            result = KlineCollector().collect_recent(trade_date, days=days)
    except CollectionBusy as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except IfindError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _invalidate_coverage_cache()
    return result


@router.post("/patterns/scan")
def patterns_scan(
    trade_date: date | None = Query(None, alias="date"),
    _writable: None = Depends(require_research_writable),
) -> dict:
    """手动跑一遍形态扫描（含辉宾「明天盯 / 明天预案」）。

    S6.2：研究库写入型管理接口，灰度形态下直接 503。
    """
    from app.jobs.scan_patterns import scan

    try:
        with collect_guard("形态扫描"):
            result = scan(trade_date)
    except CollectionBusy as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except IfindError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _invalidate_coverage_cache()
    return result


@router.post("/backfill")
def backfill(
    start: date = Query(..., description="起始日期"),
    end: date | None = Query(None, description="结束日期，缺省取最近交易日"),
    _writable: None = Depends(require_research_writable),
) -> dict:
    """历史回补：指数行情 + 涨停三池 + 龙虎榜 + 情绪指标。

    指数走 iFinD 日频接口按日期回补；三池受数据源窗口限制只能覆盖最近
    15 个交易日，更早的日期对应指标记 null。详见设计文档 4.1。
    S6.2：研究库写入型管理接口，灰度形态下直接 503。
    """
    # 一次最多回补 60 天：回补是逐日调 iFinD 的计费接口，参数手误写成
    # `start=2000-01-01` 会一口气烧掉整月配额，而且全程占着采集锁
    if end is not None and end < start:
        raise HTTPException(status_code=400, detail="结束日期不能早于起始日期")
    if (end or today_cn()) - start > timedelta(days=60):
        raise HTTPException(
            status_code=400, detail="一次最多回补 60 天，请分段执行"
        )
    try:
        with collect_guard("手动回补"):
            result = _build_collector().backfill(start, end)
    except CollectionBusy as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    # 回补写了历史数据 → 覆盖数字当场过期（见 `_invalidate_coverage_cache`）
    _invalidate_coverage_cache()

    days = result["days"]
    steps = [result["index_history"], result["lhb_history"]]
    for day in days:
        steps.extend(value for value in day.values() if isinstance(value, dict))
    failed = [step for step in steps if step.get("status") != "ok"]

    return {
        "days": len(days),
        "index_history": result["index_history"],
        "lhb_history": result["lhb_history"],
        "total_steps": len(steps),
        "failed_steps": len(failed),
        "failures": [
            {"trade_date": day["trade_date"], "task": name, **step}
            for day in days
            for name, step in day.items()
            if isinstance(step, dict) and step.get("status") != "ok"
        ],
        "detail": days,
    }


# ------------------------------------------------------------ 会员与邀请码
#
# 见设计文档 §8.69。这几条也在 `/api/admin/*` 下，所以自动受上面的 require_admin 保护。


def _new_invite_code(session: Session) -> str:
    """生成一个没被占用的邀请码。

    **不用 uuid**：那串 32 个十六进制字符既没法口头念给人、也不好手抄。
    这里用去掉了易混字母的 32 个字符表，随机 8 位。
    """
    for _ in range(20):
        code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))
        if session.get(InviteCode, code) is None:
            return code
    # 撞 20 次同一批已存在的码：不是运气问题就是哪里坏了，别静默继续
    raise HTTPException(status_code=500, detail="生成邀请码失败，请重试")


def _invite_out(row: InviteCode, names: dict[int, str]) -> InviteOut:
    return InviteOut(
        code=row.code,
        note=row.note,
        created_at=row.created_at,
        used_by=row.used_by,
        # 列表里直接显示「被谁用了」，省得自己拿 id 去对
        used_by_name=names.get(row.used_by) if row.used_by else None,
        used_at=row.used_at,
        disabled_at=row.disabled_at,
    )


@router.get("/invites", response_model=list[InviteOut])
def list_invites(session: Session = Depends(get_user_db)) -> list[InviteOut]:
    """所有邀请码，新的在前。"""
    rows = list(
        session.scalars(select(InviteCode).order_by(InviteCode.created_at.desc()))
    )
    names = {user.id: user.username for user in session.scalars(select(AppUser))}
    return [_invite_out(row, names) for row in rows]


@router.post("/invites", response_model=list[InviteOut])
def create_invites(
    payload: InviteIn, session: Session = Depends(get_user_db)
) -> list[InviteOut]:
    """生成邀请码。`count` 可以一次多生成几个（最多 20）。"""
    count = payload.count
    rows = []
    for _ in range(count):
        row = InviteCode(code=_new_invite_code(session), note=payload.note)
        session.add(row)
        rows.append(row)
    session.commit()
    for row in rows:
        session.refresh(row)
    names: dict[int, str] = {}
    return [_invite_out(row, names) for row in rows]


@router.delete("/invites/{code}")
def delete_invite(code: str, session: Session = Depends(get_user_db)) -> dict:
    """删掉一个**没用过**的邀请码。

    ⚠️ 用过的拒绝删除：删了就断了「这个账号是拿哪个码进来的」这条记录，
    而那正是发一次性码的意义（见 models.InviteCode 的说明）。想阻止它继续被用，
    停用账号即可 —— 反正它已经绑定了，用不了第二次。
    """
    row = session.get(InviteCode, code.strip().upper())
    if row is None:
        raise HTTPException(status_code=404, detail="没有这个邀请码")
    if row.used_by is not None:
        raise HTTPException(
            status_code=400,
            detail="这个邀请码已经被用过了，删掉会失去「谁用哪个码进来」的记录",
        )
    session.delete(row)
    session.commit()
    return {"ok": True}


@router.get("/users", response_model=list[MemberOut])
def list_users(session: Session = Depends(get_user_db)) -> list[MemberOut]:
    """所有会员。`invite_code` 是他注册时用的那个码（可追来源）。"""
    users = list(session.scalars(select(AppUser).order_by(AppUser.created_at)))
    invites = {
        row.used_by: row.code
        for row in session.scalars(select(InviteCode))
        if row.used_by
    }
    return [
        MemberOut(
            id=user.id,
            username=user.username,
            is_admin=user.is_admin,
            created_at=user.created_at,
            last_seen_at=user.last_seen_at,
            disabled_at=user.disabled_at,
            invite_code=invites.get(user.id),
        )
        for user in users
    ]


@router.post("/users/{user_id}/reset-password")
def reset_password(
    user_id: int,
    payload: ResetPasswordIn,
    me: AppUser = Depends(require_admin),
    session: Session = Depends(get_user_db),
) -> dict:
    """管理员替会员重置密码，并**踢掉他所有会话**。

    先小规模不做自助找回：忘了密码来找你重置，比引入邮箱验证那一整套便宜得多。
    改完必须踢会话 —— 密码重置通常就发生在「怀疑账号被别人用了」的时候。
    """
    auth.validate_password(payload.new_password)
    row = session.get(AppUser, user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="没有这个账号")
    row.password_hash = auth.hash_password(payload.new_password)
    session.commit()
    kicked = auth.delete_user_sessions(session, user_id)
    logger.info("管理员 %s 重置了 %s 的密码，踢掉 %d 个会话", me.username, row.username, kicked)
    return {"ok": True, "kicked_sessions": kicked}


@router.post("/users/{user_id}/disabled")
def set_disabled(
    user_id: int,
    payload: DisabledIn,
    me: AppUser = Depends(require_admin),
    session: Session = Depends(get_user_db),
) -> dict:
    """停用 / 恢复会员。停用即踢掉他所有会话。"""
    # 不拦的话可以一键把自己锁在门外 —— 而这时唯一能救你的账号就是你自己
    if user_id == me.id:
        raise HTTPException(status_code=400, detail="不能停用自己")
    row = session.get(AppUser, user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="没有这个账号")
    # 统一用北京时间（2026-11-04 复查）：服务器 TZ 不一定是 +08
    row.disabled_at = now_cn() if payload.disabled else None
    session.commit()
    kicked = auth.delete_user_sessions(session, user_id) if payload.disabled else 0
    logger.info(
        "%s 把 %s %s（踢掉 %d 个会话）",
        me.username,
        row.username,
        "停用了" if payload.disabled else "恢复了",
        kicked,
    )
    return {"ok": True, "kicked_sessions": kicked}
