"""期权隐含波动率采集（上交所官方期权风险指标，**零 iFinD 配额**）。

两个品种：
- `QVIX50`  → 50ETF（510050）期权
- `QVIX300` → 300ETF（510300）期权

## 为什么换源（2026-12-24）

原来走 `akshare.index_option_50etf_qvix`（期权论坛 `1.optbbs.com` 的 k.csv），该文件
自 2026-11-18 起断更（Last-Modified 停在 11-19，之后每天只有空行）。换成**上交所官方
的期权风险指标接口**（`query.sse.com.cn` 的 `SSE_ZQPZ_YSP_GGQQZSXT_YSHQ_QQFXZB_DATE_L`，
公开、无鉴权、按日可取、历史回溯到 2015-02-09），站内用官方给出的每合约隐含波动率
**自己合成**一个 30 天恒定到期的平值隐含波动率：

1. 只取**标准月合约**（`CONTRACT_ID` 里 C/P 后面的 YYMM + 标志位，标志位为 `A` 的
   是除权调整合约，剔除）；
2. 每个到期月里选 **Delta 最接近 +0.5 的认购** 与 **-0.5 的认沽**，两者 IV 取均值作为
   该到期月的平值 IV（Delta 偏离 0.5 超过 `ATM_DELTA_TOL` 的月份丢弃，避免拿深度
   实/虚值合约的失真 IV）；
3. 在**跨 30 天的相邻两个到期月**之间按总方差线性插值，得到 30 天恒定到期 IV；
   只有一个到期月时按 √(30/剩余天数) 缩放（假设期限结构平坦）。

单位是**百分数**（17.95 表示隐含波动率 17.95%）。**与指数反向**：指数跌、波动率升。

## 与旧口径的差别（页面上要如实写）

旧 QVIX 是期权论坛的方差互换口径；新序列是**上交所风险指标合成的 30 天平值隐含
波动率**，两者方向一致、数值接近（抽样对比多数相差 1~2 个点，极端行情可能差更多），
且 2026-12-24 起全历史按新口径重算，避免同一条曲线前后两种定义混接。

⚠️ 上交所风险指标只覆盖上交所挂牌的期权，因此 300ETF 用的是 **510300**，不含深交所
159919 的期权。取数走 https（443），出站策略 E-SSE-01 已放行。
"""

import calendar
import logging
import re
import time
from collections import defaultdict
from datetime import date, timedelta

import requests
from sqlalchemy import delete, func, select

from app.db import session_scope, upsert_many
from app.external_guard import ensure_external_fetch
from app.models import MarketSentiment, TradeCalendar, VolatilityDaily
from app.timeutil import today_cn

logger = logging.getLogger(__name__)

# 代码 → (上交所标的代码, 中文名)
CONTRACTS: dict[str, tuple[str, str]] = {
    "QVIX50": ("510050", "50ETF波动率"),
    "QVIX300": ("510300", "300ETF波动率"),
}

SSE_URL = "https://query.sse.com.cn/commonQuery.do"
SSE_SQL_ID = "SSE_ZQPZ_YSP_GGQQZSXT_YSHQ_QQFXZB_DATE_L"
SSE_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

#: 每个日期最多重试次数（网络抖动 / 偶发 5xx）
FETCH_RETRIES = 2
#: 单次请求超时（连接, 读取）
FETCH_TIMEOUT = (10, 30)
#: 回填时两次请求之间歇一下（上交所接口很快，留足礼貌间隔）
BACKFILL_SLEEP = 0.08

#: 目标期限（自然日）：合成 30 天恒定到期 IV
TARGET_DAYS = 30.0
#: 平值合约的 Delta 容忍带：选出的认购/认沽 |Delta| 离 0.5 太远就丢弃该到期月
ATM_DELTA_TOL = 0.25

#: 历史上限（50ETF 期权上市日）
HISTORY_START = date(2015, 2, 9)

#: 日常刷新：每次重算最近几个交易日（源会回改最近几天；也容忍 1~2 天发布延迟）
RECENT_REFRESH_DAYS = 3
#: 自愈窗口：最近这么多交易日里缺的日期顺带补上（服务停机几天后能自愈）
HEAL_WINDOW_DAYS = 20

#: 最新数据落后最近交易日超过这么多交易日 → 判为「来源停更 / 解析失效」。
#: 2026-12-24 线上体检：旧源期权论坛日线从 2026-11-18 起断更，采集器却每天「成功」写回
#: 同一批旧数据、尾部一直 ok、面板静默停更 5 周。这道守卫对任何来源都保留。
STALE_TRADING_DAYS = 3


class QvixStaleError(RuntimeError):
    """来源还能返回数据，但最新日期明显落后于最近交易日（上游停更或解析失效）。"""


class QvixFetchError(RuntimeError):
    """上交所期权风险指标接口取数失败（网络 / 结构变化）。"""


_CONTRACT_RE = re.compile(
    r"^(?P<underlying>\d{6})(?P<kind>[CP])(?P<yy>\d{2})(?P<mm>\d{2})(?P<flag>[A-Za-z]?)(?P<strike>\d+)$"
)


def _to_float(raw: object) -> float | None:
    try:
        value = float(str(raw).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    if value != value:  # NaN
        return None
    return value


def _fetch_risk(day: date) -> list[dict]:
    """取上交所某日的期权风险指标原始行（含每合约的 Delta / 隐含波动率）。

    当天还没发布时返回空列表（不是错误）；网络失败 / 结构异常重试后抛 `QvixFetchError`。
    """
    ensure_external_fetch(f"上交所期权风险指标 {day}")
    params = {
        "isPagination": "false",
        "trade_date": day.strftime("%Y%m%d"),
        "sqlId": SSE_SQL_ID,
        "contractSymbol": "",
    }
    headers = {"User-Agent": SSE_UA, "Referer": "https://www.sse.com.cn/"}
    last_error = "未知错误"
    for attempt in range(FETCH_RETRIES + 1):
        try:
            response = requests.get(
                SSE_URL, params=params, headers=headers, timeout=FETCH_TIMEOUT
            )
            if response.status_code != 200:
                raise QvixFetchError(f"HTTP {response.status_code}")
            payload = response.json()
            if not isinstance(payload, dict):
                raise QvixFetchError("返回结构改变（不是对象）")
            rows = payload.get("result") or []
            if not isinstance(rows, list):
                raise QvixFetchError("返回结构改变（result 不是列表）")
            # 防「拿到的是别的日期」：非空行的 TRADE_DATE 必须等于请求日
            dates = {
                str(row.get("TRADE_DATE") or "").strip()[:10]
                for row in rows
                if isinstance(row, dict)
            }
            dates.discard("")
            if dates and dates != {day.isoformat()}:
                raise QvixFetchError(f"返回了其他日期的数据：{sorted(dates)[:3]}")
            return [row for row in rows if isinstance(row, dict)]
        except (requests.RequestException, ValueError, QvixFetchError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt < FETCH_RETRIES:
                time.sleep(1 + attempt)
    raise QvixFetchError(f"上交所期权风险指标 {day} 拉取失败：{last_error}")


def _fourth_wednesday(year: int, month: int) -> date:
    """到期日基准：到期月的第四个星期三（遇节假日顺延由调用方用交易日历修正）。"""
    wednesdays = [
        day
        for day in calendar.Calendar().itermonthdates(year, month)
        if day.month == month and day.weekday() == 2
    ]
    return wednesdays[3]


def _month_trade_days(trade_days: set[date]) -> dict[tuple[int, int], list[date]]:
    by_month: dict[tuple[int, int], list[date]] = defaultdict(list)
    for day in trade_days:
        by_month[(day.year, day.month)].append(day)
    for days in by_month.values():
        days.sort()
    return by_month


def _expiry(day: date, year: int, month: int, month_days: dict[tuple[int, int], list[date]]) -> date:
    """到期日：第四个星期三；若该日不是交易日（法定节假日），顺延到当月下一个交易日。"""
    base = _fourth_wednesday(year, month)
    candidates = month_days.get((year, month))
    if not candidates:
        return base
    after = [candidate for candidate in candidates if candidate >= base]
    return after[0] if after else base


def _atm_iv(points: list[tuple[float, float]]) -> float | None:
    """由「各到期月的平值 IV」合成 30 天恒定到期 IV（小数形式，如 0.148）。

    `points` 是 `(剩余天数, 平值IV)` 的列表（IV 为小数，0.18 表示 18%）。
    """
    if not points:
        return None
    near: tuple[float, float] | None = None
    nxt: tuple[float, float] | None = None
    for dte, iv in sorted(points, key=lambda entry: entry[0]):
        if dte <= TARGET_DAYS:
            near = (dte, iv)
        if dte >= TARGET_DAYS and nxt is None:
            nxt = (dte, iv)
    if near is not None and nxt is not None:
        d1, v1 = near
        d2, v2 = nxt
        if d1 == d2:
            iv = v1 if d1 == TARGET_DAYS else v1 * (TARGET_DAYS / d1) ** 0.5
        else:
            weight = (TARGET_DAYS - d1) / (d2 - d1)
            # 按总方差（IV² × 期限）线性插值
            variance = ((1 - weight) * v1 * v1 * d1 + weight * v2 * v2 * d2) / TARGET_DAYS
            iv = variance**0.5
    else:
        d1, v1 = nxt if nxt is not None else near  # type: ignore[misc]
        iv = v1 * (TARGET_DAYS / d1) ** 0.5
    return iv


def _day_values(
    day: date, rows: list[dict], month_days: dict[tuple[int, int], list[date]]
) -> dict[str, float]:
    """从某日的上交所期权风险指标算出各品种的 30 天平值 IV（百分数）。"""
    buckets: dict[str, dict[tuple[int, int], dict[str, list[tuple[float, float]]]]] = {
        underlying: defaultdict(lambda: {"C": [], "P": []})
        for underlying, _ in CONTRACTS.values()
    }
    for row in rows:
        match = _CONTRACT_RE.match(str(row.get("CONTRACT_ID") or "").strip())
        if match is None:
            continue
        underlying = match.group("underlying")
        if underlying not in buckets:
            continue
        flag = match.group("flag")
        if flag and flag != "M":
            # A = 除权调整合约，不参与平值 IV（行权价与标准合约不可比）
            continue
        iv = _to_float(row.get("IMPLC_VOLATLTY"))
        delta = _to_float(row.get("DELTA_VALUE"))
        if iv is None or delta is None or not (0 < iv < 5):
            continue
        expiry_key = (2000 + int(match.group("yy")), int(match.group("mm")))
        buckets[underlying][expiry_key][match.group("kind")].append((delta, iv))

    values: dict[str, float] = {}
    for code, (underlying, _) in CONTRACTS.items():
        points: list[tuple[float, float]] = []
        for (year, month), sides in buckets[underlying].items():
            calls = sides["C"]
            puts = sides["P"]
            if not calls or not puts:
                continue
            call = min(calls, key=lambda item: abs(item[0] - 0.5))
            put = min(puts, key=lambda item: abs(item[0] + 0.5))
            if abs(call[0] - 0.5) > ATM_DELTA_TOL or abs(put[0] + 0.5) > ATM_DELTA_TOL:
                continue
            expiry = _expiry(day, year, month, month_days)
            dte = (expiry - day).days
            if dte <= 0:
                continue
            points.append((float(dte), (call[1] + put[1]) / 2))
        iv = _atm_iv(points)
        if iv is None or not (0 < iv < 5):
            continue
        values[code] = round(iv * 100, 2)
    return values


def _day_rows(
    day: date, rows: list[dict], month_days: dict[tuple[int, int], list[date]]
) -> list[dict]:
    """某日 → 可写入 `volatility_daily` 的行（只有 close 是合成的，OHLC 同值）。"""
    values = _day_values(day, rows, month_days)
    out: list[dict] = []
    for code, (_, name) in CONTRACTS.items():
        value = values.get(code)
        if value is None:
            continue
        out.append(
            {
                "trade_date": day,
                "code": code,
                "name": name,
                "open": value,
                "high": value,
                "low": value,
                "close": value,
            }
        )
    return out


def _trade_days(start: date, end: date) -> list[date]:
    with session_scope() as session:
        return list(
            session.scalars(
                select(TradeCalendar.trade_date)
                .where(
                    TradeCalendar.trade_date >= start,
                    TradeCalendar.trade_date <= end,
                )
                .order_by(TradeCalendar.trade_date)
            )
        )


def _expected_day() -> date:
    """最近一个应有数据的交易日：收盘情绪日（`market_sentiment`）为锚，缺省退回日历。"""
    with session_scope() as session:
        latest = session.scalar(select(func.max(MarketSentiment.trade_date)))
        if latest is not None:
            return latest
        today = today_cn()
        fallback = session.scalar(
            select(func.max(TradeCalendar.trade_date)).where(
                TradeCalendar.trade_date <= today
            )
        )
    return fallback or today


def _stored_dates(start: date, end: date) -> set[date]:
    with session_scope() as session:
        return set(
            session.scalars(
                select(VolatilityDaily.trade_date).where(
                    VolatilityDaily.trade_date >= start,
                    VolatilityDaily.trade_date <= end,
                )
            )
        )


def _staleness_message(latest: date, expected: date, lag: int) -> str:
    return (
        f"来源数据停更：最新只到 {latest}，落后最近交易日 {expected} 共 {lag} 个交易日"
        "（上交所期权风险指标未产出可用数据）"
    )


def _calendar_for(days: list[date]) -> dict[tuple[int, int], list[date]]:
    """回填/刷新所需的交易日历（覆盖到期月，多取 220 天）。"""
    if not days:
        return {}
    start = min(days)
    end = min(max(days) + timedelta(days=220), date.max)
    return _month_trade_days(set(_trade_days(start, end)))


def refresh() -> int:
    """重算最近几个交易日（+ 自愈窗口内缺失日），返回写入行数。

    与旧源「一次给全历史」不同，上交所接口是**按日**取数，所以日常只取最近
    `RECENT_REFRESH_DAYS` 个交易日（外加最近 `HEAL_WINDOW_DAYS` 内缺的日期），
    完整历史由 `backfill()` 手动跑一次（见模块说明）。
    """
    expected = _expected_day()
    window = _trade_days(
        date.fromordinal(expected.toordinal() - 45), expected
    )[-HEAL_WINDOW_DAYS:]
    if not window:
        window = [expected]
    recent = set(window[-RECENT_REFRESH_DAYS:])
    stored = _stored_dates(min(window), max(window))
    targets = [day for day in window if day in recent or day not in stored]

    month_days = _calendar_for(window)
    failures: list[str] = []
    missing: list[date] = []
    rows: list[dict] = []
    for day in targets:
        try:
            raw = _fetch_risk(day)
        except Exception as exc:  # noqa: BLE001 - 单日失败不拖垮其它日期
            logger.warning("期权波动率 %s 取数失败：%s", day, exc)
            failures.append(day.isoformat())
            continue
        day_rows = _day_rows(day, raw, month_days)
        if not day_rows:
            missing.append(day)
            continue
        rows.extend(day_rows)

    if not rows:
        # 全部品种无可用数据必须显式报错（旧实现曾静默写 0 行还让尾部 ok）
        raise RuntimeError(
            f"期权隐含波动率全部日期无可用数据（{len(targets)} 个目标日，"
            f"取数失败 {len(failures)}：{'、'.join(failures[:3]) or '无'}，"
            f"无有效合约 {len(missing)}）"
        )

    latest_ok = max(row["trade_date"] for row in rows)
    if latest_ok < expected:
        lag = len(
            [
                day
                for day in _trade_days(min(latest_ok, expected), expected)
                if day > latest_ok
            ]
        )
        if lag > STALE_TRADING_DAYS:
            raise QvixStaleError(_staleness_message(latest_ok, expected, lag))

    with session_scope() as session:
        written = upsert_many(session, VolatilityDaily, rows)
    logger.info(
        "期权波动率写入 %d 行（%s 个目标日；最新 %s，应到 %s）",
        written,
        len(targets),
        latest_ok,
        expected,
    )
    if failures or missing:
        logger.warning(
            "期权波动率部分日期无数据：取数失败 %s；无有效合约 %s",
            failures[:5] or "无",
            [day.isoformat() for day in missing[:5]] or "无",
        )
    return written


def backfill(
    start: date = HISTORY_START,
    end: date | None = None,
    *,
    replace: bool = True,
) -> dict:
    """全量回填（手动跑）：按交易日重算 30 天平值 IV，默认整天替换两个品种。

    成本：每个交易日 1 次上交所请求（2015 至今约 2860 次，约 15~20 分钟）。正常采集链
    **不会**调用这里 —— 历史由部署后手动跑一次，之后 `refresh()` 只维护最近几天。
    """
    target_end = end or _expected_day()
    days = [day for day in _trade_days(start, target_end) if day >= HISTORY_START]
    if not days:
        raise RuntimeError(f"{start} ~ {target_end} 没有交易日，无法回填")
    month_days = _calendar_for(days)
    logger.info("期权波动率回填开始：%s ~ %s 共 %d 个交易日", days[0], days[-1], len(days))

    rows: list[dict] = []
    missing: list[str] = []
    failures: list[str] = []
    for index, day in enumerate(days, 1):
        try:
            raw = _fetch_risk(day)
        except Exception as exc:  # noqa: BLE001 - 单日失败跳过并留痕
            logger.warning("回填 %s 取数失败：%s", day, exc)
            failures.append(day.isoformat())
            continue
        day_rows = _day_rows(day, raw, month_days)
        if not day_rows:
            missing.append(day.isoformat())
        else:
            rows.extend(day_rows)
        if index % 100 == 0:
            logger.info("期权波动率回填进度 %d/%d（%s，累计 %d 行）", index, len(days), day, len(rows))
        if BACKFILL_SLEEP:
            time.sleep(BACKFILL_SLEEP)

    if not rows:
        raise RuntimeError("期权波动率回填未得到任何有效行")
    with session_scope() as session:
        if replace:
            session.execute(
                delete(VolatilityDaily).where(
                    VolatilityDaily.code.in_(tuple(CONTRACTS))
                )
            )
        written = upsert_many(session, VolatilityDaily, rows)
    result = {
        "days": len(days),
        "written": written,
        "first": rows[0]["trade_date"].isoformat(),
        "last": max(row["trade_date"] for row in rows).isoformat(),
        "missing": len(missing),
        "failed": len(failures),
    }
    logger.info(
        "期权波动率回填完成：%d 个交易日 → 写入 %d 行（%s ~ %s；无数据 %d 天，取数失败 %d 天）",
        len(days),
        written,
        result["first"],
        result["last"],
        len(missing),
        len(failures),
    )
    if missing:
        logger.warning("回填无有效合约的日期：%s", missing[:10])
    if failures:
        logger.warning("回填取数失败的日期：%s", failures[:10])
    return result


def latest_trade_date() -> date | None:
    with session_scope() as session:
        return session.scalar(select(func.max(VolatilityDaily.trade_date)))
