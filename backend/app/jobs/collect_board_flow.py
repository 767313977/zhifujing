"""板块资金流：用**开盘啦的板块成分股** × 我们自己算的**逐股主力净流入**求和。

## 为什么自己算

开盘啦的板块行里**有**像净流入的列（`[6][7][8][12]`），但当年实测过：拿成分股
逐只求和各列都比不上、口径不明（见 `sources/kaipanhong.py` 顶部那段列说明）。
「取一个连自己都解释不了的数」比「自己算一个能解释的」差得多，所以：

    板块净流入 = Σ(该板块成分股的当日主力净流入)

成分股名单来自开盘啦（`board_members`），逐股净流入来自 `stock_dde.net_inflow`
（= 个股页那一栏「主力净流入额」，2026-09-23 实测同源，见 8.53）。

⚠️ **这是本项目自己定义的口径**，与开盘啦 App 里它的板块资金流**不保证相等**
（那是它自研口径）。页面上照这个写文案，别写成「开盘啦的资金流」。

## 成本与前置

- **零 iFinD 配额**：走开盘啦成分股接口，精选 270 + 行业 104 = 374 个板块，
  3/s 限速下约 2~3 分钟 —— 所以它在采集链的最末尾。
- **依赖 `stock_dde`**：那一步被配额让路跳过的话，这里就没有逐股净流入可加。
  所以下面有 `MIN_COVERAGE` 那道守卫：**宁可不写，也不写一堆 0**。
- 成分股明细**不落库**（374 个板块几万行/天，纯属浪费），只落聚合结果；
  页面上「点开看成分股」仍走原来那套按需抓取。

## 当日成分股可能还没更新

开盘啦的成分股**当日要等盘后某个时刻**才更新（实测 21:20 还没有、21:55 有了，
不是固定时刻，见 `board_members` 的说明）。收盘后那轮采集（2026-09-28 起 15:05）
大概率拿到的还是**上一交易日**的名单 —— 成分股变动很慢、差一天影响有限，所以这里
**自动整轮退回上一交易日**并记日志，而不是让 374 个板块各失败一次（日志刷屏、还白等几分钟）。
"""

import logging
import time
from datetime import date

from sqlalchemy import select

from app.config import Settings, get_settings
from app.db import session_scope, upsert_fill
from app.models import CollectLog, SectorDaily, SectorMember, StockDde
from app.sources.kaipanhong import KaipanhongSource
from app.services.trading_days import previous_trade_day

logger = logging.getLogger(__name__)

# 采集日志里的任务名
BOARD_FLOW_TASK = "board_flow"

# 逐股净流入的覆盖度下限（只数）。低于它就认定 `stock_dde` 那一步没跑成 ——
# 全市场正常是 5000+ 只，卡 1000 只留足余量
MIN_COVERAGE = 1000

# 逐板块循环的熔断阈值：连着这么多个板块都取不到就**中断本轮**（见 `aggregate`）。
# 板块成分股要逐个板块请求、一轮约 370 次；开盘啦整体不可用时没必要把请求全耗完，
# 早停早让出采集锁。
MAX_CONSECUTIVE_FAILURES = 10


def _flow_map(day: date) -> dict[str, float]:
    """当日逐股主力净流入（元）。

    **只取有值的**：缺数据的票不能当 0 参与求和 —— 那会把板块净流入算小，
    而且看不出来（同 `sentiment` 里「不拿 0 顶替缺失」的取舍）。
    """
    with session_scope() as session:
        rows = session.execute(
            select(StockDde.code, StockDde.net_inflow).where(
                StockDde.trade_date == day, StockDde.net_inflow.is_not(None)
            )
        ).all()
    return {str(code): float(value) for code, value in rows}


def _stored_members(day: date) -> dict[str, list[str]]:
    """从 `sector_member` 读某日已落库的板块成分股（22:00 预取 / 历史回填的结果）。

    优先读库而不是每轮再打几百次开盘红：① 22:00 预取与回填的名单已完整落库，
    重取等于白花请求；② 开盘红成分股每页上限收到 50 行后，374 个板块逐板重取
    要翻上千次页，15:05 那趟会被显著拖慢；③ 库里是完整名单（带对账），比现场
    抓取更不容易缺行。
    """
    with session_scope() as session:
        rows = session.execute(
            select(SectorMember.sector_code, SectorMember.code).where(
                SectorMember.trade_date == day
            )
        ).all()
    members: dict[str, list[str]] = {}
    for sector_code, code in rows:
        members.setdefault(str(sector_code), []).append(str(code))
    return members


def _boards(day: date) -> list[tuple[str, str]]:
    """当天有行情的板块（代码, 名称），精选与行业一起。"""
    with session_scope() as session:
        rows = session.execute(
            select(SectorDaily.sector_code, SectorDaily.name).where(
                SectorDaily.trade_date == day
            )
        ).all()
    return [(str(code), str(name or code)) for code, name in rows]


def _record(day: date, status: str, rows: int, message: str, cost: float | None = None) -> None:
    with session_scope() as session:
        session.add(
            CollectLog(
                trade_date=day,
                task=BOARD_FLOW_TASK,
                status=status,
                rows=rows,
                message=message,
                cost_seconds=cost,
            )
        )


def aggregate(day: date, settings: Settings | None = None) -> dict:
    """算一遍当天的板块净流入，写进 `sector_daily.net_inflow`（只写这一列）。"""
    settings = settings or get_settings()
    started = time.monotonic()

    flows = _flow_map(day)
    if len(flows) < MIN_COVERAGE:
        message = f"只有 {len(flows)} 只票有净流入（< {MIN_COVERAGE}），先看 DDE 那一步"
        logger.warning("板块资金流跳过 %s：%s", day, message)
        _record(day, "skipped", 0, message)
        return {"status": "skipped", "reason": message, "stocks": len(flows)}

    boards = _boards(day)
    if not boards:
        raise RuntimeError(f"{day} 没有板块行情，先跑 collect_sectors")

    source = KaipanhongSource(settings)
    calls = 0

    # 名单来源：优先读 `sector_member` 里已落库的（22:00 预取 / 回填），
    # 当天还没有就退回上一交易日的已存名单；两边都没有再走开盘红现场抓取。
    # 候选日里选**覆盖板块数最多**的那天（旧数据可能只有部分板块入库，别拿残缺日
    # 顶掉完整日）；并列时优先当天。
    fallback_day = previous_trade_day(day)
    stored_by_day = {
        candidate: _stored_members(candidate)
        for candidate in (day, fallback_day)
        if candidate is not None
    }
    member_day = day
    stored = stored_by_day.get(day, {})
    for candidate, candidate_members in stored_by_day.items():
        if len(candidate_members) > len(stored):
            member_day = candidate
            stored = candidate_members

    if not stored:
        # 库里没有任何已存名单：先探一个板块，当日的取不到就是接口还没更新（见模块说明），
        # 整轮退回上一交易日。
        stored = {}
        probe_code = boards[0][0]
        try:
            calls += 1
            source.board_members(probe_code, day)
        except RuntimeError:
            if fallback_day is None:
                raise RuntimeError(
                    f"{day} 的板块成分股取不到，日历里也没有上一交易日"
                ) from None
            member_day = fallback_day
            stored = stored_by_day.get(fallback_day, {})
            logger.warning(
                "开盘啦 %s 的板块成分股还没更新，整轮改用 %s 的名单（成分变动很慢，差一天可接受）",
                day,
                member_day,
            )
    elif member_day != day:
        logger.warning(
            "板块成分股 %s 还没入库，整轮改用 %s 的已存名单（成分变动很慢，差一天可接受）",
            day,
            member_day,
        )

    rows: list[dict] = []
    failed = 0
    empty = 0
    unmatched: list[str] = []
    consecutive = 0
    aborted = False
    #: 名单「对不上账」的板块数（接口说 N 只、实际取到 M 只）。净流入会因此略偏小，
    #: 但不该丢弃整个板块 —— 记数并在末尾告警（2026-10-28 复查）。
    partial_members = 0
    for index, (code, name) in enumerate(boards, 1):
        cached = stored.get(code)
        if cached:
            # 直接用已落库的完整名单（见 `_stored_members`）
            codes = [code_item.strip() for code_item in cached if code_item]
        else:
            calls += 1
            stats: dict = {}
            try:
                members = source.board_members(code, member_day, stats=stats)
                consecutive = 0
            except Exception as exc:  # noqa: BLE001 - 单个板块取不到不该让整轮失败
                failed += 1
                consecutive += 1
                logger.debug("板块 %s %s 成分股取不到：%s", code, name, exc)
                if consecutive >= MAX_CONSECUTIVE_FAILURES:
                    # 连着这么多板块都取不到，多半是开盘啦整体不可用 —— 中断本轮，
                    # 别把剩下几百次请求白耗掉（也要及时让出采集锁）
                    logger.warning(
                        "板块成分股连续 %d 个取不到（%s），中断本轮（已处理 %d/%d）",
                        consecutive,
                        exc,
                        index,
                        len(boards),
                    )
                    aborted = True
                    break
                continue

            if stats.get("short"):
                partial_members += 1
            codes = [str(item["code"]).strip() for item in members if item.get("code")]
        if not codes:
            empty += 1
            continue
        hit = [flow for flow in (flows.get(c) for c in codes) if flow is not None]
        if not hit:
            # 成分股一只都不在净流入表里：名单与行情对不上，记下来别静默
            unmatched.append(f"{code} {name}")
            continue
        rows.append(
            {
                "trade_date": day,
                "sector_code": code,
                "net_inflow": sum(hit),
                # 成分股数**顺手存下来**：这一步本来就要拉全部板块的成分名单（每天 360 多次
                # 请求），不存等于白拉。它是「宽泛板块」的判据 —— 页面靠它剔掉成分股特别多的
                # 板块（见 `api/sector.py` 的 `_too_broad`），也顺带让 tooltip 能显示「成分 N 只」。
                # ⚠️ 它来自 `member_day`（可能是上一交易日，见模块说明），当天名单没更新时
                # 会差一天 —— 板块成员变动很慢，差一天不影响「宽泛 / 精准」的判断
                "member_count": len(codes),
            }
        )

    with session_scope() as session:
        written = upsert_fill(session, SectorDaily, rows)

    cost = round(time.monotonic() - started, 2)
    logger.info(
        "板块资金流完成 %s：%d 个板块 → 写 %d 行（名单用 %s / 空成分 %d / 取不到 %d / "
        "对不上 %d / 逐股覆盖 %d 只 / %d 次请求），用时 %ss",
        day,
        len(boards),
        written,
        member_day,
        empty,
        failed,
        len(unmatched),
        len(flows),
        calls,
        cost,
    )
    if unmatched:
        logger.warning("有 %d 个板块的成分股与净流入表完全对不上：%s", len(unmatched), unmatched[:5])
    if partial_members:
        logger.warning(
            "有 %d 个板块的成分股名单对不上账（接口总数 > 实际取到），这些板块的净流入会略偏小",
            partial_members,
        )
    # 被熔断中断时剩余板块根本没试过；个别板块取不到也是实缺。两种情况都不应记 ok
    #（原来只有 aborted 记 partial，零星失败会被日志掩盖）。
    status = "partial" if (aborted or failed) else "ok"
    _record(
        day,
        status,
        written,
        f"{len(boards)} 个板块 / 名单 {member_day} / 逐股覆盖 {len(flows)} 只"
        + (f" / 取不到 {failed} 个" if failed else "")
        + (f" / 连续失败中断，已处理 {calls} 次" if aborted else ""),
        cost,
    )
    return {
        "status": status,
        "trade_date": day.isoformat(),
        "member_date": member_day.isoformat(),
        "boards": len(boards),
        "written": written,
        "empty": empty,
        "failed": failed,
        "unmatched": len(unmatched),
        "stocks": len(flows),
        "calls": calls,
        "cost_seconds": cost,
    }
