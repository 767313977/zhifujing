"""个股 DDE / 主力净流入的**按需抓取**（iFinD 口径）。

不是定时任务：某只票的个股页打开、而库里没有最近交易日的数据时才拉一次，
之后读库 —— 与板块成分股（`collect_sectors.SectorCollector.collect_members`）
同一套路数。表的口径与两条坑写在 `models.StockDde` 的 docstring 里。

为什么只能靠 iFinD：
- akshare 的 `stock_fund_flow_*` 是**同花顺公开页**的资金流（个股 / 概念 / 行业 /
  大单追踪），只有「即时 / 3日 / 5日 / 10日」四个窗口、**不给历史**，口径也不是 DDE；
- 东财那个集群本站不碰（实测会触发本机 IP 频控，见设计文档 1.7）。

所以每次现取都花 1 次 iFinD 配额 —— 别在这个入口上做全市场循环。

**回补历史走 `scripts/backfill_dde.py`**（2026-09-26 加）：那条路用 `collect_stock_dde_range`
按日期区间取（探针确认能取到任意历史），按 ≤90 个日历天分段、带配额闸门、可续跑。
本模块的 `collect_stock_dde`（「近N个交易日」）仍然只服务个股页的按需抓取。

**每个交易日还要补「命中前 N 只」**（2026-09-26 加，用户要求）：形态扫描出结果后，
把这天命中列表里评分最高的 N 只（默认 50）的 DDE 补到最近 `dde_hit_days`（默认 60）个
交易日 —— 这几只才是当天真正要看的票，成本 N 次调用/交易日。入口是 `backfill_top_hits`，
由 `jobs/scheduler` 排在 DDE 全市场扫描之后调用。
"""

import logging
from datetime import date, time, timedelta

from sqlalchemy import func, select

from app.db import session_scope, upsert_fill
from app.models import PatternHit, StockDde, TradeCalendar
from app.services.patterns import PATTERNS
from app.sources.ifind import get_shared_client, normalize_code
from app.sources.markdown_table import pick_float, pick_text
from app.timeutil import now_cn, today_cn

logger = logging.getLogger(__name__)

# 一次取多少个交易日：60 ≈ 一个季度，够看趋势；要更长由调用方传 days
DEFAULT_DAYS = 60

# 注册表里当前存在的形态 key。取前 N 只时必须带上这道过滤：被删形态的历史命中
# 还留在 `pattern_hit` 里，不过滤就可能选出一只「只因已删形态命中」的票，
# 白花一次 DDE 调用，而且与 `/api/patterns/hits` 选出的那 50 只对不上
_PATTERN_KEYS = tuple(pattern.key for pattern in PATTERNS)

# 收盘守卫（原 `collect_flows.CLOSE_READY` 的同一套做法，那个模块已于 2026-10-17 删除）：
# **早于这个时刻取「当天」，拿到的是盘中瞬时快照，不是收盘终值** —— 标成当天的数就是
# 编数据（那是给复盘用的，不要求实时）。所以盘中抓回来的「今天」那一行直接丢掉不落库。
CLOSE_READY = time(15, 5)

# 来源单次回答的**行数上限**（与配额无关，是接口自己的输出上限）：实测请求「近 120 个
# 交易日」和「近 250 个交易日」都只回 **100 行**，并在回答里另起一句提示。两种提示文案
# 都认（新版「以下为部分数据」、旧版「数据过大」）。命中就说明这次只拿到了最近一段。
_TRUNCATED_HINTS = ("以下为部分数据", "数据过大")

# ---- 按区间回补（`scripts/backfill_dde.py` 与每日的「命中前 N 只」共用）----

# 一段最多多少**日历天**。上限是来源的 100 行（按日历天算），留 10 行余量
SEGMENT_DAYS = 90

# 切到多小就不再切了（再小也拿不到数据的话，就是这只票那段本来没有）
MIN_SEGMENT_DAYS = 20

# 「这只票这段已经补够了」的判据：窗口内 90% 的交易日有数据
# （放 10% 是因为偶尔一两天来源自己就没有那一行）
FILL_RATIO = 0.9


def _query(code: str, days: int) -> str:
    """自然语言取数语句。

    ⚠️ 指标名要写**来源自己的叫法**（`5日DDE`）。实测写成「DDX」时它不会报错，
    而是悄悄退回「主力资金流向」那一列 —— 表看起来正常、但没有 DDE，属于最难
    发现的那类错，所以这里写死来源的指标名。
    """
    return f"{code} 近{days}个交易日 的 主力净流入额 与 5日DDE"


def range_query(code: str, start: date, end: date) -> str:
    """按**日期区间**问同一个指标。

    2026-09-26 探针确认这条路能取历史（`600519 2025年4月1日至2025年6月30日` → 91 行、
    日期正好落在区间内），所以 100 个交易日以前的数据是补得回来的 ——
    「只能逐日累积」那句话只适用于 `scan_dde` 的全市场扫描那条路（它永远返回最新）。

    ⚠️ 单次回答的上限是 **100 行，按日历天算**（不是交易日），超了**不报错**而是
    「以下为部分数据」+ 抽样/截断（实测 303 个日历天 → 回 100 行、跨满整个窗口）。
    所以调用方必须把区间切到 100 个日历天以内，并检查返回里的截断提示。
    """
    return f"{code} {start:%Y年%m月%d日}至{end:%Y年%m月%d日} 的 主力净流入额 与 5日DDE"


def _row_date(text: str | None) -> date | None:
    """iFinD 的日期列是 `20260922` 这种 8 位数字。"""
    if not text or len(text) != 8 or not text.isdigit():
        return None
    try:
        return date(int(text[:4]), int(text[4:6]), int(text[6:]))
    except ValueError:
        # 8 位数字也可能是非法日期（`20260231`）：不接住的话一行脏数据会中断整轮补齐
        logger.warning("忽略非法日期：%s", text)
        return None


def _parse(symbol: str, rows: list[dict]) -> list[dict]:
    """把来源的 markdown 表行转成落库行（日期解析不了的行丢掉）。"""
    parsed: list[dict] = []
    for row in rows:
        trade_date = _row_date(pick_text(row, "日期"))
        if trade_date is None:
            continue
        parsed.append(
            {
                "trade_date": trade_date,
                "code": symbol,
                # 空单元格（周末那两行）会解析成 None，原样存 —— 不填 0，
                # 「没有数据」和「净流入为零」是两件事
                "net_inflow": pick_float(row, "主力净流入"),
                "dde": pick_float(row, "DDE"),
            }
        )
    return parsed


def _truncated(answer: str) -> bool:
    """回答里有没有「只给了部分数据」的提示（见 `_TRUNCATED_HINTS`）。"""
    return any(hint in answer for hint in _TRUNCATED_HINTS)


def _merge_duplicate_dates(parsed: list[dict]) -> list[dict]:
    """同一交易日出现多行时合并成一行（后出现的非空字段覆盖前面的）。

    2026-12-16 实测：iFinD 对 300880 的 `12-15~12-16` 区间返回了两条 `2026-12-16`，
    一条只有主力净流入、一条只有 5日DDE。`_store` 按日期查出「库里没有」后把两行
    一起交给 `upsert_fill`，`session.get` 看不到同批待插入的行，于是两条都走 INSERT，
    撞 `(trade_date, code)` 主键 —— 整只票回补失败、尾部链记 partial、20:00 触发告警。

    按日期先合并再查缺补漏，既修掉重复主键，也保住两行各自带的列。
    """
    merged: dict[date, dict] = {}
    order: list[date] = []
    for item in parsed:
        trade_date = item["trade_date"]
        if trade_date not in merged:
            merged[trade_date] = dict(item)
            order.append(trade_date)
            continue
        target = merged[trade_date]
        for name, value in item.items():
            if value is not None:
                target[name] = value
    return [merged[trade_date] for trade_date in order]


def _store(
    symbol: str, parsed: list[dict], *, truncated: bool, note: str, fill_only: bool = False
) -> int:
    """过滤（非交易日 / 今天未收盘）后落库，返回写入行数。

    `fill_only=True` 时**只写库里还没有的日期**（回补用）：已有值来自全市场扫描那条路，
    是精确值（实测 000001 2026-09-24 的 5日DDE 是 322197361.17），而按区间取回的历史行
    来源**会取整**（同一天给 322200000.0）—— 拿取整值把精确值盖掉是净损失。
    """
    if not parsed:
        logger.warning("iFinD 没返回 %s 的 DDE 行（%s）", symbol, note)
        return 0
    parsed = _merge_duplicate_dates(parsed)

    # 两轮过滤，理由不同：
    # ① **非交易日**：来源会把周末也列出来（净流入为空、DDE 延续前一交易日的值），
    #    不过滤就会落进「周六也有资金流入」这种假数据；
    # ② **今天还没收盘**：盘中拿到的是瞬时快照，见 `CLOSE_READY`。
    #    ⚠️ 时刻必须按**北京时间**取（2026-10-22 体检）：原来是 `datetime.now()`，
    #    即进程本地墙钟；云端 systemd 钉了 TZ 所以现在没事，但容器 / 手工脚本里
    #    「现在几点」与 `today_cn()` 的日期不是同一把尺子 —— 盘中的瞬时值会被当成
    #    收盘终值落库（且 `upsert_fill` 不会自动纠正），或反过来把终值丢掉。
    start = min(item["trade_date"] for item in parsed)
    end = max(item["trade_date"] for item in parsed)
    today = today_cn()
    before_close = now_cn().time() < CLOSE_READY
    with session_scope() as session:
        trade_days = set(
            session.scalars(
                select(TradeCalendar.trade_date).where(
                    TradeCalendar.trade_date >= start,
                    TradeCalendar.trade_date <= end,
                )
            )
        )
        fresh = [item for item in parsed if item["trade_date"] in trade_days]
        settled = [
            item
            for item in fresh
            if not (item["trade_date"] == today and before_close)
        ]
        if fill_only:
            have = set(
                session.scalars(
                    select(StockDde.trade_date).where(
                        StockDde.code == symbol,
                        StockDde.trade_date >= start,
                        StockDde.trade_date <= end,
                    )
                )
            )
            settled = [item for item in settled if item["trade_date"] not in have]
        # upsert_fill 而不是 upsert：来源偶发给空值，而空值不该把已经采到的数抹掉
        written = upsert_fill(session, StockDde, settled)

    logger.info(
        "个股 %s 的 DDE（%s）：取回 %d 行 → 去掉 %d 行非交易日、%s，写入 %d 行%s",
        symbol,
        note,
        len(parsed),
        len(parsed) - len(fresh),
        "今天还没收盘（丢掉盘中快照）" if before_close else "无需丢弃今日行",
        written,
        "（来源截断/抽样）" if truncated else "",
    )
    return written


def collect_stock_dde(code: str, days: int = DEFAULT_DAYS) -> tuple[int, bool]:
    """抓最近 `days` 个交易日并落库。返回（写入行数, 是否被来源截断）。"""
    symbol = normalize_code(code)
    # 复用同一个 client：逐只/逐段的循环里每次 new 一个会重复握手、且限速各算各的
    answer, rows = get_shared_client().stock_performance(_query(symbol, days))

    # 被截断时必须说出去：只拿到最近 100 行，画出来的窗口比用户要的短
    truncated = _truncated(answer)
    if truncated:
        logger.warning(
            "个股 %s 的 DDE 被来源截断：请求 %d 个交易日，只回了 %d 行",
            symbol,
            days,
            len(rows),
        )
    return (
        _store(symbol, _parse(symbol, rows), truncated=truncated, note=f"近{days}个交易日"),
        truncated,
    )


def collect_stock_dde_range(
    code: str, start: date, end: date, *, fill_only: bool = True
) -> tuple[int, bool]:
    """抓**指定日期区间**并落库（回补历史用）。返回（写入行数, 是否被来源截断）。

    `fill_only` 默认 True：**只补库里没有的日期**，不覆盖已有值（理由见 `_store`）。

    ⚠️ 区间必须 ≤100 个日历天，否则来源会给「部分数据」—— 调用方要检查第二个返回值，
    被截断时把区间切半重来（`collect_stock_dde_window` 就是这么做的）。
    """
    symbol = normalize_code(code)
    answer, rows = get_shared_client().stock_performance(range_query(symbol, start, end))
    truncated = _truncated(answer)
    return (
        _store(
            symbol,
            _parse(symbol, rows),
            truncated=truncated,
            note=f"{start}~{end}",
            fill_only=fill_only,
        ),
        truncated,
    )


# ------------------------------------------------------------------ 按区间回补


def recent_trade_days(days: int, *, until: date | None = None) -> list[date]:
    """最近 `days` 个交易日，升序。"""
    with session_scope() as session:
        rows = list(
            session.scalars(
                select(TradeCalendar.trade_date)
                .where(TradeCalendar.trade_date <= (until or today_cn()))
                .order_by(TradeCalendar.trade_date.desc())
                .limit(days)
            )
        )
    return sorted(rows)


def dde_coverage(codes: list[str], start: date, end: date) -> dict[str, int]:
    """这些票在 `[start, end]` 里各有多少行 DDE（不在结果里的就是 0 行）。"""
    if not codes:
        return {}
    with session_scope() as session:
        rows = session.execute(
            select(StockDde.code, func.count())
            .where(
                StockDde.trade_date >= start,
                StockDde.trade_date <= end,
                StockDde.code.in_(list(codes)),
            )
            .group_by(StockDde.code)
        ).all()
    return {code: count for code, count in rows}


def dde_segments(
    start: date, end: date, size: int = SEGMENT_DAYS
) -> list[tuple[date, date]]:
    """把 `[start, end]` 切成若干段（每段 ≤ `size` 个日历天），升序。"""
    out: list[tuple[date, date]] = []
    cursor = start
    while cursor <= end:
        stop = min(cursor + timedelta(days=size - 1), end)
        out.append((cursor, stop))
        cursor = stop + timedelta(days=1)
    return out


def collect_stock_dde_window(
    code: str,
    start: date,
    end: date,
    *,
    fill_only: bool = True,
    segment_days: int = SEGMENT_DAYS,
) -> tuple[int, int]:
    """按日期区间把一只票的 DDE 补上（自动分段）。返回（写入行数, 调用次数）。

    某段被来源截断（「以下为部分数据」）就把这一段切半重来 —— 抽样出来的行
    **中间有洞**，切半后两边重取，洞会被补齐。

    ⚠️ 那一版抽样行**已经落库了**（`collect_stock_dde_range` 是先写、再返回截断
    标记），所以这里补的是「洞」而不是「被写脏的数据」：抽样行本身是真实日值，
    `fill_only` 只写库里没有的日期，不必也不该覆盖它们。
    """
    written = calls = 0
    queue = dde_segments(start, end, segment_days)
    while queue:
        seg_start, seg_end = queue.pop(0)
        calls += 1
        rows, truncated = collect_stock_dde_range(
            code, seg_start, seg_end, fill_only=fill_only
        )
        written += rows
        span = (seg_end - seg_start).days + 1
        if truncated and span > MIN_SEGMENT_DAYS:
            mid = seg_start + timedelta(days=span // 2)
            logger.warning(
                "%s 的 %s~%s 被截断（%d 天），切成两段重来", code, seg_start, seg_end, span
            )
            queue.insert(0, (mid + timedelta(days=1), seg_end))
            queue.insert(0, (seg_start, mid))
    return written, calls


# -------------------------------------------------------- 每日：命中前 N 只补齐


def top_hit_codes(day: date, limit: int) -> list[str]:
    """某日形态命中里**按股票归并取最高分**、按分数降序的前 `limit` 只。

    与 `/api/patterns/hits` 同一口径（一只票命中多个形态只算它最高的那个分）——
    口径不一致的话，页面说的「评分最高的 50 只」与这里补的 50 只会对不上。
    实测 2026-09-24：两边选出的**集合完全相同**（各 50 只）。

    ⚠️ **并列分数的票之间顺序是任意的**（两边的 `ORDER BY score DESC` 都不保证 tie-break），
    所以别拿「第 47 位是谁」去对；成本只与只数有关，与顺序无关。
    """
    with session_scope() as session:
        rows = session.execute(
            select(PatternHit.code)
            .where(PatternHit.trade_date == day, PatternHit.pattern.in_(_PATTERN_KEYS))
            .group_by(PatternHit.code)
            .order_by(func.max(PatternHit.score).desc())
            .limit(limit)
        ).all()
    return [code for (code,) in rows]


def backfill_top_hits(
    day: date,
    *,
    days: int = DEFAULT_DAYS,
    limit: int = 50,
    only_codes: list[str] | None = None,
) -> dict:
    """把 `day` 命中列表里评分最高的 `limit` 只票的 DDE 补到最近 `days` 个交易日。

    为什么要有这一步：DDE 一栏要的是**这几只**的历史，而 `scan_dde` 的全市场扫描
    每天只写当天一行。成本 = `limit` 次调用/交易日（50 只 ≈ 1100 次/月，约占一个
    周期额度的 16%），由调度器按 `Settings.dde_hit_top_n` 传进来。

    已经补够的**不发请求**（先看 `dde_coverage`）—— 否则尾部链路在部署日重启几次
    就白花 `limit`×次。

    `only_codes` 给「缺口自愈」用：只检查传入的这几只（仍然会按覆盖率过滤已补够的），
    不再重新取当天命中前 N 只。

    ⚠️ **提前中止也算失败**（2026-10-10 明确）：下面失败率过高时会 `break` 放弃本轮，
    它只体现在返回的 `failed` 上 —— 调度器（`scheduler._backfill_hit_dde`）现在把
    「`failed > 0`」当成这一步失败登记进尾部记录，所以提前中止不再静默（否则那几十只
    票永远补不回来也没人知道）。返回值里的 `failed_codes` / `failed_details` 供
    数据管理页定位到具体是哪只票、什么错误（原来只有 `failed` 计数）。
    """
    if only_codes is not None:
        codes: list[str] = []
        for code in only_codes:
            normalized = normalize_code(code)
            if normalized and normalized not in codes:
                codes.append(normalized)
    else:
        codes = top_hit_codes(day, limit)
    base_result = {
        "codes": len(codes),
        "pending": 0,
        "written": 0,
        "calls": 0,
        "failed": 0,
        "failed_codes": [],
        "failed_details": [],
    }
    if not codes:
        return base_result

    trade_days = recent_trade_days(days, until=day)
    if not trade_days:
        return base_result

    start, end = trade_days[0], trade_days[-1]
    need = int(len(trade_days) * FILL_RATIO)
    have = dde_coverage(codes, start, end)
    pending = [code for code in codes if have.get(code, 0) < need]

    written = calls = failed = 0
    failures: list[str] = []
    failure_details: list[str] = []
    for done, code in enumerate(pending, start=1):
        try:
            rows, used = collect_stock_dde_window(code, start, end)
        except Exception as exc:  # noqa: BLE001 - 单只票失败不该带走其余的
            failed += 1
            failures.append(code)
            if len(failure_details) < 3:
                reason = " ".join(str(exc).split())
                if len(reason) > 120:
                    reason = reason[:120] + "…"
                failure_details.append(
                    f"{code}（{type(exc).__name__}: {reason}）"
                    if reason
                    else f"{code}（{type(exc).__name__}）"
                )
            logger.warning("命中 %s 的 DDE 补齐失败：%s", code, exc)
            # 连着失败说明源或配额出问题了，别再耗完 50 次
            if failed >= 5 and failed * 2 >= done:
                logger.warning("命中 DDE 补齐提前停止：%d/%d 失败", failed, done)
                break
            continue
        written += rows
        calls += used

    return {
        "codes": len(codes),
        "pending": len(pending),
        "written": written,
        "calls": calls,
        "failed": failed,
        "failed_codes": failures,
        "failed_details": failure_details,
        "window": f"{start}~{end}",
    }


