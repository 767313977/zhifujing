"""akshare 数据源：补齐 iFinD 的能力缺口。

负责：涨停池 / 跌停池 / 炸板池 / 龙虎榜 / 交易日历 / 全市场活跃度。

关于集群选择：
- 只使用 push2ex.eastmoney.com 集群（涨停池、跌停池、炸板池、龙虎榜）。
  push2*.eastmoney.com 集群会因请求频率触发本机 IP 临时频控
  （实测连接级失败、等待 75s 未恢复），本站不复用。
- 市场活跃度走乐咕乐股，与东财无关。
"""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import Future, TimeoutError as FuturesTimeoutError
from datetime import date

import akshare as ak
import numpy as np
import pandas as pd

from app.config import Settings, get_settings
from app.external_guard import ensure_external_fetch
from app.sources.base import TokenBucket, retry_call

logger = logging.getLogger(__name__)

# 本地「限时包装」超时后，那个守护线程还挂在 socket 上、收不回来 —— 常驻进程里
# 这种线程会按天累积（每次采集都可能有 1～2 个）。没法强杀，只能**计数告警**：
# 出现即 warning，累计到阈值再 error（提示该重启），否则这事永远没人看得见。
_ABANDONED_LOCK = threading.Lock()
_abandoned_calls = 0
#: 累计到这个数量就升级成 error（一次告警不是一个 bug，而是一整天的泄漏）
_ABANDONED_ALERT_AT = 50

#: 同时「在跑」的调用上限（含已超时但线程还挂着的）。到顶就熔断、不再新开线程 ——
#: akshare 每次调用都是一个守护线程，挂住的线程收不回来，只能限制它不再增加。
#: 8 是「一条采集链同时最多几条外网请求」的余量：正常并发远低于它，触发即说明有连接堆着。
_MAX_INFLIGHT = 8
_inflight = 0
#: 熔断提示只打一次（重试会放大成刷屏），计数回落后复位
_breaker_reported = False


def _ymd(value: date) -> str:
    return value.strftime("%Y%m%d")


def _clean(value: object) -> object:
    """归一单元格：NaN/NaT → None，numpy 标量 → Python 原生类型。

    numpy 标量（np.int64 等）不是 Python 类型的子类，直接交给 SQLAlchemy
    可能报错；NaN 直接入库会变成字符串 'nan'。
    """
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.str_):
        return str(value)
    return value


def _records(df: pd.DataFrame) -> list[dict]:
    """DataFrame → list[dict]。"""
    if df is None or df.empty:
        return []
    return [
        {key: _clean(value) for key, value in row.items()}
        for row in df.to_dict(orient="records")
    ]


def _is_lhb_no_data(exc: Exception) -> bool:
    """东财「还没发布」时 akshare 抛的那一种 TypeError。

    `data_json["result"]` 是 null → `None["pages"]` 抛
    `TypeError: 'NoneType' object is not subscriptable`。只有这一种是「没有数据」，
    **其余 TypeError 一律当 bug 上抛**（2026-10-28 体检）：原先调用处
    `except TypeError: return []` 把「列改名后在某处解包失败」之类的真实故障也吞成
    空表，于是那天机构席位静默为零、采集日志还是 ok。
    """
    return isinstance(exc, TypeError) and "subscriptable" in str(exc)


def _except_lhb_not_published(exc: Exception) -> bool:
    """龙虎榜调用的重试判定：东财「还没发布」的那一种 TypeError 不重试。

    没发布时 akshare 内部取 `data_json["result"]["pages"]`，而东财给的 `result`
    是 null → `None[...]` 抛 `TypeError: 'NoneType' object is not subscriptable`。
    这是**确定性**的：同一时刻重试 3 次（白等 2+4 秒）结果不会变，发布时间没到
    就是没到。其余异常（断连 / 超时等）照旧重试，宁可慢也别漏采。
    """
    return not _is_lhb_no_data(exc)


def _call_bounded(fn: Callable[[], pd.DataFrame], description: str, timeout: float) -> pd.DataFrame:
    """在**守护线程**里执行 `fn`，最多等 `timeout` 秒。

    akshare 内部大量直接 `requests.get/post` 且**不带 timeout**，而它又跑在全局采集锁
    里 —— 半开连接会让它一直等，把锁占死（之后每一趟采集都 `CollectionBusy`，只能
    重启）。这里给它加一层限时：超时抛 `TimeoutError`，让上层照常记 failed、把锁让出来。

    用普通守护线程（不是线程池）：超时后那个线程可能还挂在 socket 上，守护线程不会
    拖住进程退出；用线程池的话，挂住的 worker 还会占着池子、让后续调用排队。

    ## 熔断（2026-11-01 审计 P3）

    `Future` 超时**取消不了**底层请求：线程会一直挂在 socket 上，常驻进程里按天累积。
    这里再补一道闸：同时「在跑的调用」最多 `_MAX_INFLIGHT` 个，到顶就**不再新开线程**、
    直接抛 `TimeoutError`（上层照旧记 failed 并让出采集锁）。等挂住的调用自己结束、
    计数回落，闸门自动恢复 —— 不需要人工干预，也不会无限开线程把进程拖死。
    """
    ensure_external_fetch(f"akshare {description}")
    global _inflight
    with _ABANDONED_LOCK:
        if _inflight >= _MAX_INFLIGHT:
            _report_breaker(description)
            raise TimeoutError(
                f"{description} 未执行：已有 {_inflight} 个 akshare 调用挂死"
                f"（上限 {_MAX_INFLIGHT}），本次熔断"
            )
        _inflight += 1

    future: Future = Future()

    def _run() -> None:
        try:
            future.set_result(fn())
        except BaseException as exc:  # noqa: BLE001 - 原样交给调用方
            future.set_exception(exc)
        finally:
            _release_inflight()

    try:
        threading.Thread(target=_run, name="akshare-call", daemon=True).start()
    except BaseException:
        _release_inflight()
        raise
    try:
        return future.result(timeout=timeout)
    except FuturesTimeoutError as exc:
        _note_abandoned(description)
        raise TimeoutError(
            f"{description} 超时（{timeout}s，akshare 内部无超时）"
        ) from exc


def _release_inflight() -> None:
    """一个调用结束（正常 / 异常 / 超时后终于返回）时释放名额。"""
    global _inflight, _breaker_reported
    with _ABANDONED_LOCK:
        _inflight = max(_inflight - 1, 0)
        if _inflight < _MAX_INFLIGHT:
            _breaker_reported = False


def _report_breaker(description: str) -> None:
    """熔断态只吼一次：每次拒绝都打 error 会被重试放大成刷屏。"""
    global _breaker_reported
    if _breaker_reported:
        return
    _breaker_reported = True
    logger.error(
        "akshare 熔断：%d 个调用仍挂死（上限 %d），在它们结束前不再新开请求（最近一次：%s）",
        _inflight,
        _MAX_INFLIGHT,
        description,
    )


def _note_abandoned(description: str) -> None:
    """记一次「超时后挂住的线程」，累计过多升级为 error。"""
    global _abandoned_calls
    with _ABANDONED_LOCK:
        _abandoned_calls += 1
        count = _abandoned_calls
    if count >= _ABANDONED_ALERT_AT:
        logger.error(
            "akshare 已被放弃的挂死线程累计 %d 个（最近一次：%s），建议在低峰期重启进程",
            count,
            description,
        )
    else:
        logger.warning(
            "akshare 调用超时并放弃一个线程（累计 %d 个，%s）", count, description
        )


def abandoned_calls() -> int:
    """当前进程累计放弃的挂死线程数（测试与运维探针用）。"""
    with _ABANDONED_LOCK:
        return _abandoned_calls


def inflight_calls() -> int:
    """当前仍在跑（含已超时但线程没退出）的调用数；达到 `_MAX_INFLIGHT` 即熔断。"""
    with _ABANDONED_LOCK:
        return _inflight


class AkshareSource:
    """iFinD 缺口的数据源。线程安全（限速器有锁保护）。"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._bucket = TokenBucket(self.settings.akshare_rate_limit)

    def _call(
        self,
        fn: Callable[[], pd.DataFrame],
        description: str,
        *,
        retry_on: Callable[[Exception], bool] | None = None,
    ) -> pd.DataFrame:
        def _do() -> pd.DataFrame:
            self._bucket.acquire()
            return _call_bounded(fn, description, self.settings.http_timeout)

        return retry_call(
            _do,
            retries=self.settings.http_retries,
            backoff=self.settings.http_backoff,
            description=description,
            retry_on=retry_on,
        )

    # ------------------------------------------------------------------ 日历

    def trade_calendar(self) -> list[date]:
        """交易日历。

        注意：返回的日历包含**未来日期**（如 2026-12-31），
        取"最新交易日"时必须先过滤掉大于今天的部分。
        """
        df = self._call(ak.tool_trade_date_hist_sina, "akshare 交易日历")
        return [pd.Timestamp(value).date() for value in df["trade_date"]]

    # ------------------------------------------------------------ 涨停板三池

    def limit_up_pool(self, trade_date: date) -> list[dict]:
        """涨停池。含封板资金、首次/最后封板时间、炸板次数、连板数、所属行业。"""
        df = self._call(
            lambda: ak.stock_zt_pool_em(date=_ymd(trade_date)),
            f"akshare 涨停池 {trade_date}",
        )
        return _records(df)

    def limit_down_pool(self, trade_date: date) -> list[dict]:
        """跌停池。字段与涨停池不同：封单资金、连续跌停、开板次数，无首次封板时间。"""
        df = self._call(
            lambda: ak.stock_zt_pool_dtgc_em(date=_ymd(trade_date)),
            f"akshare 跌停池 {trade_date}",
        )
        return _records(df)

    def broken_pool(self, trade_date: date) -> list[dict]:
        """炸板池。含涨停价、涨速、振幅，无连板数与最后封板时间。"""
        df = self._call(
            lambda: ak.stock_zt_pool_zbgc_em(date=_ymd(trade_date)),
            f"akshare 炸板池 {trade_date}",
        )
        return _records(df)

    # ------------------------------------------------------------------ 龙虎榜

    def lhb(self, trade_date: date) -> list[dict]:
        """龙虎榜。同一股票可能因多条上榜原因重复出现。

        ⚠️ **当天还没发布时它返回空、而且是抛 TypeError 而不是空表**：
        akshare 的 `stock_lhb_detail_em` 内部直接取 `data_json["result"]["pages"]`，
        而东财在没有数据时返回的 `result` 是 **null** → `None[...]` 就是
        `TypeError: 'NoneType' object is not subscriptable`。
        （2026-09-28 实测：15:55 取当天就是这个错，16:35 再取就有数据了。）

        所以这里把这一种情况当成「来源暂无数据」而不是失败 ——
        采集时刻 2026-09-28 起改到 15:05，而龙虎榜要等收盘后一段时间才发布，
        **每天都会走到这个分支**；当成 failed 会让「数据管理」页每天多一条红字，
        真出故障时反而看不出来。

        只吞 TypeError，其它异常（网络、解析）照旧往上抛。
        这一种 TypeError 已通过 `retry_on` 排除在重试之外（2026-10-11 修）：
        以前要先白等 2+4 秒重试 3 次才落到这里，每天一次毫无意义。
        """
        ymd = _ymd(trade_date)
        try:
            df = self._call(
                lambda: ak.stock_lhb_detail_em(start_date=ymd, end_date=ymd),
                f"akshare 龙虎榜 {trade_date}",
                retry_on=_except_lhb_not_published,
            )
        except TypeError as exc:
            if not _is_lhb_no_data(exc):
                raise  # 不是那个签名，就不当「暂无数据」处理
            logger.info("龙虎榜 %s 来源暂无数据（东财还没发布），跳过", trade_date)
            return []
        return _records(df)

    def lhb_range(self, start: date, end: date) -> list[dict]:
        """龙虎榜按日期区间批量取。

        该接口走 datacenter-web.eastmoney.com（与涨停池的 push2ex 不是同一集群），
        且原生支持区间查询，回补时一次取多天比逐日调用省大量请求。
        每行自带「上榜日」，调用方按它分组即可。
        """
        df = self._call(
            lambda: ak.stock_lhb_detail_em(start_date=_ymd(start), end_date=_ymd(end)),
            f"akshare 龙虎榜 {start}~{end}",
        )
        return _records(df)

    def lhb_seat_detail(self, trade_date: date, code: str, side: str) -> list[dict]:
        """个股龙虎榜详情：某只票某日的**买入 / 卖出前五营业部**。

        `side` 取 `buy` / `sell`，对应东财参数 `flag` 的「买入 / 卖出」。
        返回列：序号 / 交易营业部名称 / 买入金额 / 买入金额-占总成交比例 /
        卖出金额 / 卖出金额-占总成交比例 / 净额 / 类型。

        空结果与 `lhb()` 同一种 TypeError（东财 `result` 为 null），按「当天还没有 /
        这只票没上过榜」返回空表，不重试、不当失败。
        """
        flag = "买入" if side == "buy" else "卖出"
        try:
            df = self._call(
                lambda: ak.stock_lhb_stock_detail_em(
                    symbol=code, date=_ymd(trade_date), flag=flag
                ),
                f"akshare 龙虎榜席位 {code} {trade_date} {flag}",
                retry_on=_except_lhb_not_published,
            )
        except TypeError as exc:
            if not _is_lhb_no_data(exc):
                raise
            logger.info("龙虎榜席位 %s %s %s 无数据", code, trade_date, flag)
            return []
        return _records(df)

    def lhb_institutions_range(self, start: date, end: date) -> list[dict]:
        """龙虎榜机构买卖每日统计。**只有区间版**：单日就是 `start == end`。

        与 `lhb()` 的区别：那个是**全部**席位的汇总（游资、散户都算在内），
        这个只算机构；数据源也不同（这个是 datacenter 的统计口径）。

        接口原生支持区间、由 akshare 自己翻页 —— 实测**整年一次调用**
        返回 12,481 行 / 252 个日期、约 22 秒，逐日调用要 250 次，
        所以补历史和不补的价格差不多。每行自带 `上榜日期`，写库按它分日期。

        **无数据返回空表而不是报错**：东财对空结果返回 `result: null`，
        akshare 却直接取 `data_json["result"]["pages"]`，于是抛 TypeError
        （`'NoneType' object is not subscriptable`）。非交易日、以及交易日但
        无机构上榜，都会走到这条路径 —— 那是「没有」，不是取数失败，
        不该让整段补采中断。
        这一种 TypeError 同样不重试（与 `lhb()` 共用 `_except_lhb_not_published`）。
        """
        try:
            df = self._call(
                lambda: ak.stock_lhb_jgmmtj_em(
                    start_date=_ymd(start), end_date=_ymd(end)
                ),
                f"akshare 龙虎榜机构统计 {start}~{end}",
                retry_on=_except_lhb_not_published,
            )
        except TypeError as exc:
            # 只吞「result 是 null」那一种；其它 TypeError 是代码/字段问题，
            # 吞掉会让当天机构席位静默为 0（2026-10-28 体检）
            if not _is_lhb_no_data(exc):
                raise
            logger.info("龙虎榜机构统计 %s~%s 无数据: %s", start, end, exc)
            return []
        return _records(df)

    # -------------------------------------------------------------- 资金面

    def etf_list_ths(self) -> list[dict]:
        """同花顺 ETF 列表：代码 / 名称 / 最新交易日。**不占 iFinD 配额**。

        只当「代码清单 + 数据日期」用：实测 1725 行、一次请求就能列全市场，
        而 iFinD 的基金工具一次最多问几十只，列不全。但这份列表是**净值口径**
        （只有单位净值/累计净值/增长率，**没有份额、也没有成交额**），
        所以份额与行情要另找 iFinD —— 见 `collect_funds.collect_etf`。

        日期字段「最新-交易日」是该来源自己的写法（通常为上一交易日）。
        """
        df = self._call(ak.fund_etf_spot_ths, "同花顺 ETF 列表")
        return _records(df)

    # -------------------------------------------------------------- 财务摘要

    def financial_abstract_ths(self, code: str) -> list[dict]:
        """同花顺「财务摘要（按报告期）」—— 杀猪盘体检的信号 6 用。

        返回列：`报告期 / 净利润 / 净利润同比增长率 / 营业总收入 /
        营业总收入同比增长率 / 净资产收益率 / 销售毛利率 / 资产负债率`。
        金额带「823.20亿」「249.75万」这类后缀，统一交给 `markdown_table.to_float`
        换算成元；同比与比率是百分数（`-4.53%` → `-4.53`）。

        **单只一次请求、免费**，所以只在个股体检时按需调用（见 `services/financials`），
        不做全市场批量。
        """
        df = self._call(
            lambda: ak.stock_financial_abstract_ths(symbol=code, indicator="按报告期"),
            f"同花顺财务摘要 {code}",
        )
        return _records(df)

    # -------------------------------------------------------------- 人气 / 互动

    def hot_rank(self, code: str) -> dict | None:
        """东财个股人气榜（**仅热度参考**，不是「有人在引流」的证据）。

        除最新排名外，还补两项能解释「热度在往哪走」的读数：

        - `stock_hot_rank_detail_realtime_em`：当日 10 分钟级排名序列 →
          `today_change`（正 = 排名上升）、`today_best`（当日最好名次）
        - `stock_hot_keyword_em`：热门关键词与热度（如「ST股 719、算力概念 109」）

        后两项失败时只少几个字段，**不影响最新排名**。整体 10 分钟缓存由调用方控制。
        """
        if code.startswith("6"):
            prefix = "SH"
        elif code.startswith("92") or code.startswith(("4", "8")):
            prefix = "BJ"
        elif code.startswith("9"):
            prefix = "SH"  # 沪 B 股 900xxx（人气榜多半查不到，交给失败分支）
        else:
            prefix = "SZ"
        symbol = f"{prefix}{code}"

        df = self._call(
            lambda: ak.stock_hot_rank_latest_em(symbol=symbol),
            f"东财人气榜 {code}",
        )
        if df is None or df.empty:
            return None
        values = {str(row["item"]): row["value"] for _, row in df.iterrows()}
        try:
            result = {
                "rank": int(float(values["rank"])),
                "total": int(float(values["marketAllCount"])),
                "change": int(float(values["rankChange"])),
                "his_change": int(float(values["hisRankChange"])),
                "calc_time": str(values.get("calcTime") or ""),
                "today_change": None,
                "today_best": None,
                "today_points": 0,
                "keywords": [],
            }
        except (KeyError, ValueError):
            return None

        try:
            series = self._call(
                lambda: ak.stock_hot_rank_detail_realtime_em(symbol=symbol),
                f"人气榜分时 {code}",
            )
            if series is not None and not series.empty:
                ranks = [int(float(value)) for value in series["排名"].tolist()]
                if ranks:
                    # 名次数字越小越热：first - last 为正 = 今天排名在上升
                    result["today_change"] = ranks[0] - ranks[-1]
                    result["today_best"] = min(ranks)
                    result["today_points"] = len(ranks)
        except Exception:  # noqa: BLE001 - 辅助读数失败不影响主排名
            logger.info("%s 的人气榜分时取数失败", code, exc_info=True)

        try:
            frame = self._call(
                lambda: ak.stock_hot_keyword_em(symbol=symbol),
                f"人气榜关键词 {code}",
            )
            rows = _records(frame)
            rows.sort(key=lambda row: float(row.get("热度") or 0), reverse=True)
            result["keywords"] = [
                {"name": str(row.get("概念名称") or ""), "heat": float(row.get("热度") or 0)}
                for row in rows[:2]
                if row.get("概念名称")
            ]
        except Exception:  # noqa: BLE001 - 辅助读数失败不影响主排名
            logger.info("%s 的人气榜关键词取数失败", code, exc_info=True)
        return result

    def interactive_qa(self, code: str) -> list[dict]:
        """深市/北交所的**互动易问答**（问题 + 回答 + 时间）。

        ⚠️ 上证e互动（`stock_sns_sseinfo`）2026-10-18 实测对 600519 / 601398 / 603119
        **全部返回空表**（接口页面结构已变），所以沪市直接返回空列表，不做无谓请求。
        互动易只给深市/北交所 —— 沪市的「澄清」仍只能靠东财个股新闻。
        """
        if code.startswith("6"):
            return []
        df = self._call(
            lambda: ak.stock_irm_cninfo(symbol=code), f"互动易问答 {code}"
        )
        return _records(df)

    # -------------------------------------------------------------- 市场宽度

    def market_activity(self) -> dict:
        """全市场涨跌家数与涨跌停统计。

        iFinD 的涨跌家数只对上证指数有效（深证A指/国证A指/中证全指均返回 null），
        故用此接口补齐。返回形如：
            {"上涨": 2503.0, "下跌": 2558.0, "平盘": 148.0, "停牌": 12.0,
             "涨停": 50.0, "跌停": 2.0, "活跃度": "47.94%", "统计日期": datetime}
        """
        df = self._call(ak.stock_market_activity_legu, "akshare 市场活跃度")
        activity: dict = {}
        for row in _records(df):
            key = str(row.get("item") or "").strip()
            if key:
                activity[key] = row.get("value")
        return activity

    # ------------------------------------------------------------ 可转债快照

    def cb_spot(self) -> list[dict]:
        """沪深可转债**实时行情**（新浪）。字段：symbol/code/name/trade/changepercent/
        buy/sell/settlement/open/high/low/volume/amount。

        ⚠️ 它是「行情」不是「历史」：只能当日用。返回里含北交所定向转债（`bj` 前缀、
        价格恒为 0），调用方按 `trade > 0` 剔除。
        """
        df = self._call(ak.bond_zh_hs_cov_spot, "akshare 可转债行情")
        return _records(df)

    def cb_basic(self) -> list[dict]:
        """全部可转债的**条款与估值**一览（东财）。含正股代码 / 转股价 / 转股价值 /
        转股溢价率 / 发行规模 / 信用评级 / 上市日。

        行数约 1000，其中**未上市**（`上市时间` 为空）的占大头 —— 那是待发 / 已发行
        未上市的债，调用方只取有上市日的。
        """
        df = self._call(ak.bond_zh_cov, "akshare 可转债一览")
        return _records(df)

    def cb_redeem(self) -> list[dict]:
        """可转债**强赎与剩余规模**（集思录）。含强赎状态 / 剩余规模 / 到期日 /
        最后交易日 / 强赎触发价 / 强赎天计数。

        免费接口只给 300 多行，没在这张表里的转债是「没有强赎条款记录」，不是数据出错 ——
        调用方按「剩余规模未知」处理，别拿发行规模顶替（见 `models.CbDaily`）。
        """
        df = self._call(ak.bond_cb_redeem_jsl, "akshare 可转债强赎")
        return _records(df)

    def cb_terms(self, bond_code: str) -> dict:
        """单只转债的**条款详情**（东财 `bond_zh_cov_info` 的「基本信息」）。

        ⚠️ **一券一次调用**，全市场要 400 多次，所以只在首次见到这只券时补一次
        （见 `jobs/collect_cb._fill_terms`，每天最多补 `TERMS_PER_RUN` 只）。
        返回里有用的列（实测 2026-10-30）：

        - `INTEREST_RATE_EXPLAIN`：逐年票息的原文，YTM 解析用；
        - `EXECUTE_PRICE_SH`：到期赎回价（含最后一期利息，上银转债 112）；
        - `EXPIRE_DATE` / `TRANSFER_START_DATE`：到期日 / 转股起始日；
        - `REDEEM_TRIG_PRICE` / `RESALE_TRIG_PRICE`：触发价（`"-"` = 没有该条款）。

        取不到就返回空 dict，调用方跳过 —— 条款是增强数据，不该拖垮采集。
        """
        try:
            df = self._call(
                lambda: ak.bond_zh_cov_info(symbol=bond_code, indicator="基本信息"),
                f"akshare 可转债条款 {bond_code}",
            )
        except Exception:  # noqa: BLE001 - 单券条款失败只影响这只券的 YTM
            logger.warning("可转债条款取数失败：%s", bond_code, exc_info=True)
            return {}
        rows = _records(df)
        return rows[0] if rows else {}
