"""涨停股的题材归属采集（「题材 × 涨停」联动的基础）。

来源是开盘红的**涨停天梯**（`GetZhangTingTianTi`）：它逐只给出涨停股所属的
精选板块代码与名称，**一次调用拿全当日所有涨停股**，实时与历史都通。这比原先
问 iFinD「这些股票属于哪些同花顺概念」好得多 —— 那边一天要 5 次调用，还会偶发
整批空返回（见本文件旧版的注释）。

**为什么不用涨停池自带的行业字段**：那是东财申万口径、且被截断成 4 个字，
与本站板块只有 60/113 能对上（见设计文档 8.10）。按名字硬拼会大面积漏，
更糟的是会把「名字没对上」当成「这个板块没有涨停股」—— 零与未知混淆。

⚠️ 本表**只覆盖涨停股**。非涨停个股的板块归属开盘红没有可用接口（见 8.32.4），
所以个股页的题材展示也读本表 —— 对没涨停过的票是空的，如实留空而不是编一个。
落库的是**板块名称**（不是代码）：`services/themes.py` 与板块涨停家数都按名称
与 `sector_daily.name` 对齐。
"""

import logging
from datetime import date

from sqlalchemy import delete, func, select

from app.config import Settings, get_settings
from app.db import session_scope, upsert_many
from app.models import LimitPool, StockConcept
from app.sources.kaipanhong import KaipanhongSource

logger = logging.getLogger(__name__)


class ThemeCollector:
    """涨停股题材采集器。"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.kph = KaipanhongSource(self.settings)

    def collect(self, trade_date: date) -> int:
        """拉取当日涨停股的板块归属。

        按日整段替换而不是增量 upsert：板块归属是会变的（同一只票今天归芯片、
        下个月可能归算力），只补不删会留下已经过时的旧行，而本表是「某日快照」语义。

        ⚠️ **0 行不能记成功**（2026-10-22 体检）：A 股每个交易日都有涨停，开盘红
        天梯空返回只可能是「接口变了 / 反爬 / 该日没数据」。原来这里直接
        `return 0`，`_step` 记 `ok rows=0`，而 `_catch_up_late` 的补采判据只认 ok
        （`LATE_TASKS`）—— 那天题材归属就永久缺。所以先用站内涨停池对账：
        有票还 0 行就抛错（`_step` 记 failed，当天会重试）。
        """
        ladder = self.kph.limit_up_ladder(trade_date)
        # 对账放在「0 行早退」之前 —— 放在后面的话，真正需要它的那一次永远执行不到。
        with session_scope() as session:
            pool_count = (
                session.scalar(
                    select(func.count())
                    .select_from(LimitPool)
                    .where(
                        LimitPool.trade_date == trade_date, LimitPool.pool_type == "up"
                    )
                )
                or 0
            )
        if not ladder:
            if pool_count:
                raise RuntimeError(
                    f"{trade_date} 涨停天梯 0 行，但站内涨停池有 {pool_count} 只 —— "
                    "开盘红没返回（接口变了 / 反爬 / 该日无数据），不能记成「没有题材」"
                )
            # 站内涨停池也是 0：非交易日或真的一天没有涨停，空才是正常 ——
            # 但**不能记 ok**（2026-11-01 审计 P3-3）：也可能是上一步涨停池失败，
            # 记 ok 会让 `_catch_up_late` 的 themes 判据以为已完成。记 partial：
            # 页面看得见，且不挡完成判据（同 P1-1 的机构席位）。
            self._step_status = "partial"
            self._step_note = "涨停天梯 0 行且站内涨停池 0 只（可能涨停池未采到），晚间/次日再试"
            logger.warning("%s 涨停天梯 0 行（涨停池 0 只，按 partial 处理）", trade_date)
            return 0

        # ⚠️ **必须是当天的天梯**（2026-09-30 加）：问「今天」走的是实时域名，而开盘红
        # 当天要晚些才更新，15:05 问回来的其实是**上一交易日**的那批 —— payload 自带
        # 日期会明说（`ladder_date`），行数也正常、不报错。按当天落库就会把昨天的板块
        # 安到今天的票上：实测 09-30 落库的 56 行里只有 12 只当天真涨停，
        # **首板 40 只全都没有板块**（用户看到的就是这个）。
        # 宁可整天不写并**报失败**（`_step` 会记成 failed，设置页一眼能看到），
        # 也不写一批日期不对的归属 —— 采集已挪到 17:30 那一趟，正常不会再撞上。
        data_date = ladder[0].get("ladder_date")
        if data_date is not None and data_date != trade_date:
            raise RuntimeError(
                f"开盘红涨停天梯 {trade_date} 返回的是 {data_date} 的数据"
                f"（当天还没更新），本次不落库"
            )

        # 与站内涨停池对账。两者来源不同（一个开盘红、一个东财），差几只很正常
        # （ST / 新股 / 北交所的处理口径不同），但差太多说明有一边出问题了。
        if pool_count and abs(len(ladder) - pool_count) > max(5, pool_count * 0.15):
            logger.warning(
                "%s 涨停家数对不上：开盘红天梯 %d 家 vs 站内涨停池 %d 家，"
                "两边都要看一眼",
                trade_date,
                len(ladder),
                pool_count,
            )

        rows = [
            {
                "trade_date": trade_date,
                "code": item["code"],
                "concept": item["board_name"],
            }
            for item in ladder
            if item["board_name"]
        ]
        if len(rows) < len(ladder):
            logger.warning(
                "%d 只涨停股没有板块名称，已跳过", len(ladder) - len(rows)
            )

        with session_scope() as session:
            session.execute(
                delete(StockConcept).where(StockConcept.trade_date == trade_date)
            )
            # 走公共 upsert_many（同批主键重复会先合并）：来源若把同一只票吐了
            # 两行，直接 session.merge 会在 autoflush=False 下撞 (trade_date, code)
            # 主键（与 2026-12-16 DDE 同类）。
            written = upsert_many(session, StockConcept, rows)
        logger.info(
            "%s 涨停题材落库 %d 行（天梯 %d 只）", trade_date, written, len(ladder)
        )
        return written
