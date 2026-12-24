"""板块采集（开盘红口径）。

与旧版最大的区别：**只有一个来源、没有优先级之争**。

开盘红的板块排行接口一次给全某个口径当天的所有板块（精选 270 / 行业 104），
传哪天就是哪天 —— 所以「当日采集」与「历史回补」是同一条代码路径，不存在旧版
「当日用 iFinD 兜底、次日由板块指数订正」那套机制，`sector_daily.source` 因此
恒为 `kph`，当年那套 `_writable` 覆盖优先级也一并删掉了。

⚠️ 只有 5 个字段是真值（代码 / 名称 / **强度值** / 涨跌幅 / 成交额）。净流入、涨跌家数、
领涨股、成分股数一律为 None，页面显示 `—` —— 理由见 `sources/kaipanhong.py`
顶部与 `models.SectorDaily` 的说明，一句话是「反解不出来就不填」。
"""

import logging
from datetime import date, timedelta

from sqlalchemy import delete, func, or_, select, update

from app.config import Settings, get_settings
from app.db import session_scope, upsert, upsert_many
from app.models import SOURCE_KPH, SectorBasic, SectorDaily, SectorMember, TradeCalendar
from app.sources.kaipanhong import TAXONOMIES, KaipanhongSource

logger = logging.getLogger(__name__)

# 回补时每采完多少个交易日打一行进度。一天两个口径要翻十几次页，
# 250 天就是 3500 多次请求，没有进度日志看着像卡死。
PROGRESS_EVERY = 20

# 成分股预取用的探测档：连着这么多个板块都失败、且一行都没写，就当「当天名单还没
# 发布」（`errcode=1020`）整轮放弃 —— 否则会为一天白打约 370 次请求。
PROBE_BOARDS = 3

# 「龙一~龙五」取几只。开盘红成分股接口返回的**原始顺序**前 5 只就是它 App 里的龙一~龙五
# （实测与短线侠板块轮动页逐位一致，见 `_write_leaders`）。
LEADER_COUNT = 5

# 成分股预取逐板块循环的熔断阈值：连着这么多个板块都失败就中断本轮（见
# `collect_all_members`）。它比 PROBE_BOARDS 宽松 —— PROBE_BOARDS 判的是「当天名单
# 还没发布」（一行都没写就放弃），这里判的是「已经写了一些、然后源整体挂了」。
MAX_CONSECUTIVE_FAILURES = 20

# 一次取数拿到的板块数不得少于「已知板块数」的这个比例，否则**整天都不写**。
#
# 这是防「静默截断」的闸门。开盘红历史接口的 `Count` 只报当页条数（50/50/…/20），
# 不能当总数用；万一哪天翻页逻辑出问题、或者接口改了分页语义，拿到的可能正好
# 是 50 个板块 —— 行数看着正常、日期也对、不报错，但另外 220 个板块就这么没了。
# 而本模块又是「先删后插」（见 collect_day），一次残缺的取数会把好数据删掉，
# 所以这道闸门是必需的：宁可整天不写并告警。
MIN_BOARD_RATIO = 0.8

# 回补默认的回看自然日数（约 252 个交易日），与现有板块历史的深度对齐
DEFAULT_BACKFILL_DAYS = 380


class SectorCollector:
    """板块采集器。"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.kph = KaipanhongSource(self.settings)

    # ------------------------------------------------------------ 板块清单

    def refresh_sector_list(self, trade_date: date) -> dict[str, int]:
        """把某天的板块清单固化到 `sector_basic`。

        板块增删很慢，所以不进每日采集，只在首次装库、或怀疑板块清单变了时手动跑。
        返回每个口径的板块数。
        """
        counts: dict[str, int] = {}
        for taxonomy in TAXONOMIES:
            boards = self.kph.board_ranking(trade_date, taxonomy)
            rows = [
                {
                    "code": board["sector_code"],
                    "name": board["name"],
                    "taxonomy": taxonomy,
                }
                for board in boards
                if board["sector_code"] and board["name"]
            ]
            with session_scope() as session:
                upsert(session, SectorBasic, rows)
            counts[taxonomy] = len(rows)
            logger.info("板块清单 %s：%d 个", taxonomy, len(rows))
        return counts

    def known_counts(self) -> dict[str, int]:
        """`sector_basic` 里各口径已知的板块数，用作完整性闸门的基准。"""
        with session_scope() as session:
            return {
                taxonomy: count
                for taxonomy, count in session.execute(
                    select(SectorBasic.taxonomy, func.count()).group_by(SectorBasic.taxonomy)
                ).all()
            }

    # ------------------------------------------------------------ 每日行情

    def _kept_external(self, trade_date: date, taxonomy: str) -> dict[str, dict]:
        """即将被整天替换删掉的那些行里，**别人写的**列。

        这些都是「别的代码 path 往同一张表补的列」，而本采集器的写入策略是整天替换
        （先 DELETE 再 INSERT）—— 不捞出来就会被删掉，且**当天不会有谁再算一遍**。

        - `net_inflow` / `member_count`：`jobs/collect_board_flow.py` 算的
        - `leader_name` / `leader_pct_chg`：「龙一~龙五」，`collect_members` 顺手写的
          （板块行情 15:05 先落库、成分股要等开盘红发布，所以采集器必须把它带回去，
          否则 15:05 之后任何一次重跑都会把龙头抹掉）

        实测 2026-09-23：手动重采一次板块行情，227 个板块的净流入当场全没了，
        资金流面板变成空白。

        ⚠️ `member_count` 是「宽泛板块」的过滤判据（见 `models.SectorDaily`）。
        2026-09-27 之前这里**只捞 `net_inflow`**，于是手动重采会把 `member_count`
        写成 None、宽泛板块过滤器失效 —— 面板不会空，但会把成分股过多的板块
        一起算进资金流，比空面板更难发现。
        """
        with session_scope() as session:
            rows = session.execute(
                select(
                    SectorDaily.sector_code,
                    SectorDaily.net_inflow,
                    SectorDaily.member_count,
                    SectorDaily.leader_name,
                    SectorDaily.leader_pct_chg,
                ).where(
                    SectorDaily.trade_date == trade_date,
                    SectorDaily.taxonomy == taxonomy,
                    or_(
                        SectorDaily.net_inflow.is_not(None),
                        SectorDaily.member_count.is_not(None),
                        SectorDaily.leader_name.is_not(None),
                    ),
                )
            ).all()
        return {
            str(code): {
                "net_inflow": net,
                "member_count": members,
                "leader_name": leader,
                "leader_pct_chg": leader_pct,
            }
            for code, net, members, leader, leader_pct in rows
        }

    def collect_day(self, trade_date: date, known: dict[str, int] | None = None) -> int:
        """采集某个交易日的两个口径，返回写入行数。

        写入策略是**整天替换**而不是逐行 upsert：一个交易日的板块清单是一次完整
        快照，先删能保证「上次采到、这次没采到」的板块不会留下幽灵行（比如某个
        概念被开盘红下线了）。代价是必须通过下面的完整性闸门。
        """
        baseline = known if known is not None else self.known_counts()
        if not any(baseline.values()):
            # 完整性闸门的基准就是 `sector_basic` 里的板块数：它空着时 expected=0，
            # 下面的截断判断整段失效 —— 「翻页被截断」的残缺快照会被当成完整快照
            # 写进去（2026-10-22 体检）。先试着自己刷新一次；还是空就报错，不静默放过。
            logger.warning("板块清单（sector_basic）为空，先按 %s 刷新一次", trade_date)
            baseline = self.refresh_sector_list(trade_date)
        if not any(baseline.values()):
            raise RuntimeError(
                "板块清单（sector_basic）为空，完整性闸门没有基准，拒绝写入可能残缺的板块快照"
            )
        written = 0
        truncated: list[str] = []
        for taxonomy in TAXONOMIES:
            boards = self.kph.board_ranking(trade_date, taxonomy)
            expected = baseline.get(taxonomy, 0)
            if expected and len(boards) < expected * MIN_BOARD_RATIO:
                logger.error(
                    "开盘红 %s %s 只取到 %d 个板块（已知 %d 个），疑似翻页被截断，"
                    "整天跳过不写 —— 免得把完整快照换成残缺的",
                    taxonomy,
                    trade_date,
                    len(boards),
                    expected,
                )
                truncated.append(f"{taxonomy}({len(boards)}/{expected})")
                continue
            if not boards:
                logger.warning("开盘红 %s %s 取到 0 个板块，跳过", taxonomy, trade_date)
                truncated.append(f"{taxonomy}(0)")
                continue

            # 别人写的列要先捞出来（整天替换会连它一起删掉，见 `_kept_external`）。
            # **每一行都要带上这两个键**，哪怕值是 None：`upsert_many` 要求一批里
            # 各行的列完全一致（多行 VALUES 不支持各行列不同）
            kept = self._kept_external(trade_date, taxonomy)
            rows = []
            for board in boards:
                external = kept.get(str(board["sector_code"]), {})
                rows.append(
                    {
                        "trade_date": trade_date,
                        "sector_code": board["sector_code"],
                        "name": board["name"],
                        "taxonomy": taxonomy,
                        "source": SOURCE_KPH,
                        "strength": board["strength"],
                        "pct_chg": board["pct_chg"],
                        "amount": board["amount"],
                        # 下面这几列开盘红没有可反解的对应列，如实留空；
                        # `net_inflow` / `member_count` / `leader_*` 是例外 —— 那几列
                        # 不是这里产的，由 `_kept_external` 原样带回（见它的说明）
                        "volume": None,
                        "net_inflow": external.get("net_inflow"),
                        "up_count": None,
                        "down_count": None,
                        "member_count": external.get("member_count"),
                        # 「龙一~龙五」与它的涨幅：`collect_members` 写的（见 `_kept_external`），
                        # 这里原样带回去，否则整天替换会把刚写的龙头抹掉
                        "leader_name": external.get("leader_name"),
                        "leader_pct_chg": external.get("leader_pct_chg"),
                    }
                )
            with session_scope() as session:
                session.execute(
                    delete(SectorDaily).where(
                        SectorDaily.trade_date == trade_date,
                        SectorDaily.taxonomy == taxonomy,
                    )
                )
                written += upsert_many(session, SectorDaily, rows)
        if truncated:
            # 完整性闸门触发 → 这天的板块不完整，**抛错**让调用方（`_step`）记 failed
            # 而不是 ok，好重试（2026-10-10 修）。已写入的另一些口径不回滚（各自事务
            # 已提交）——「缺一个口径」比「整天空着」好，但不能记成 ok 让人以为采全了。
            raise RuntimeError(
                f"{trade_date} 板块取数不完整（疑翻页截断）：{'、'.join(truncated)}"
            )
        return written

    # ------------------------------------------------------------ 历史回补

    def collect_range(
        self,
        end: date,
        *,
        start: date | None = None,
        days: int = DEFAULT_BACKFILL_DAYS,
    ) -> dict:
        """回补一段区间的每个交易日。

        成本与区间**成正比**（每天两个口径各翻几页），与旧版同花顺「每个板块一次
        调用、与区间无关」完全不同 —— 所以这里默认只回看 380 个自然日（约 252 个
        交易日），不会一口气啃两年。
        """
        since = start or (end - timedelta(days=days))
        with session_scope() as session:
            day_list = list(
                session.scalars(
                    select(TradeCalendar.trade_date)
                    .where(
                        TradeCalendar.trade_date >= since,
                        TradeCalendar.trade_date <= end,
                    )
                    .order_by(TradeCalendar.trade_date)
                )
            )
        if not day_list:
            logger.warning(
                "交易日历里 %s ~ %s 没有任何交易日，回补无从下手（先采一次日历）",
                since,
                end,
            )
            return {"days": 0, "written": 0}

        known = self.known_counts()
        if not any(known.values()):
            logger.info("板块清单为空，先按 %s 刷新一次", end)
            known = self.refresh_sector_list(end)

        written = 0
        skipped = 0
        for index, day in enumerate(day_list, 1):
            # 单天不完整（完整性闸门触发）不该中断整轮回补 —— 逐天兜住，
            # 该天记「跳过」，其余交易日照常补（2026-10-10 修）
            try:
                written += self.collect_day(day, known)
            except Exception as exc:  # noqa: BLE001 - 单天失败不拖垮整轮回补
                skipped += 1
                logger.warning("板块回补 %s 跳过：%s", day, exc)
            if index % PROGRESS_EVERY == 0:
                logger.info("板块回补进度 %d/%d（最新 %s）", index, len(day_list), day)
        logger.info(
            "板块回补完成：%d 个交易日，%d 行（跳过 %d 天）", len(day_list), written, skipped
        )
        return {"days": len(day_list), "written": written, "skipped": skipped}

    # ------------------------------------------------------------ 成分股

    def collect_members(
        self,
        trade_date: date,
        sector_code: str,
        *,
        stats: dict | None = None,
    ) -> int:
        """抓某板块在某日的成分股，落 `sector_member`。

        ⚠️ 当日的成分股要等盘后更新（实测同一天 21:20 取不到、21:55 才有），
        所以「今天」打开板块时可能拿到 0 行 —— 这不是故障，调用方要如实告诉用户，
        不能显示成「该板块没有成分股」。

        `stats` 透传给 `board_members`（2026-10-28 复查）：填 `reported/unique/short`，
        让批量预取与资金流能把「名单残缺」记进返回值与日志，而不是静默少算。
        """
        members = self.kph.board_members(sector_code, trade_date, stats=stats)
        if not members:
            return 0
        rows = [
            {
                "trade_date": trade_date,
                "sector_code": sector_code,
                "code": member["code"],
                "name": member["name"],
                "close": member["price"],
                "pct_chg": member["pct_chg"],
                "amount": member["amount"],
                "turnover": member["turnover"],
            }
            for member in members
            if member["code"]
        ]
        with session_scope() as session:
            # 整天替换该板块的成分股而不是只 upsert：收盘前抓的名单可能是残缺的
            # （2026-12-24 发现开盘红分页被截成 10 行/页），只 upsert 会把上一轮的
            # 残缺行与已调出名单的旧行留在库里，下游按名单求和就会偏大/偏小。
            session.execute(
                delete(SectorMember).where(
                    SectorMember.trade_date == trade_date,
                    SectorMember.sector_code == sector_code,
                )
            )
            written = upsert_many(session, SectorMember, rows)
        self._write_leaders(trade_date, sector_code, members)
        return written

    def _write_leaders(self, trade_date: date, sector_code: str, members: list[dict]) -> None:
        """顺手把该板块的「龙一~龙五」补进 `sector_daily.leader_name` / `leader_pct_chg`。

        **依据**：开盘红成分股接口返回的**原始顺序**前 5 只就是它 App 里的龙一~龙五 ——
        2026-10-08 用短线侠的板块轮动页逐位核对过（那页的「领涨」行就是开盘红这份数据）：

            09-30 锂电池：接口前 5 = 时代万恒/紫竹高科/传艺科技/上海洗霸/新亚制程
                          短线侠     = 时代万恒/紫竹高科/传艺科技/上海洗霸/新亚制程  ✓
            09-29 锂电池：接口前 5 = 时代万恒/尚水智能/利元亨/信宇人/上海洗霸
                          短线侠     = 时代万恒/尚水智能/利元亨/信宇人/上海洗霸        ✓

        ⚠️ **不能按涨跌幅排**：那不是龙头序 —— 09-29 锂电池涨幅第一是武汉蓝电（+29.98%），
        它并不在龙一~龙五里。所以这里只取接口顺序，不排序。

        ⚠️ 只 UPDATE 已存在的行（板块行情 15:05 就落库了）：`sector_daily` 的主键含
        `(trade_date, sector_code)`，若这天的行还没建（比如回补历史日期），写不进去也不该
        插一行残缺的 —— 那种情况留给 `collect_day`。
        """
        top = [item["name"] for item in members[:LEADER_COUNT] if item.get("name")]
        if not top:
            return
        with session_scope() as session:
            session.execute(
                update(SectorDaily)
                .where(
                    SectorDaily.trade_date == trade_date,
                    SectorDaily.sector_code == sector_code,
                )
                .values(
                    leader_name="、".join(top),
                    leader_pct_chg=members[0].get("pct_chg"),
                )
            )

    # ------------------------------------------------------------ 当天成分股预取

    def collect_all_members(self, trade_date: date, *, only_missing: bool = True) -> dict:
        """把某天**所有板块**的成分股一次性拉下来（`scheduler._run_members`，22:00 那一趟）。

        为什么要有这一趟：成分股本来是「打开板块时现取」（`api/sector._board_members`），
        而开盘红要到**晚上**才发布当天名单（实测 21:20 还是 `errcode=1020`、21:55 才有），
        于是白天点开任何板块都是「0 只 + 一句说明」；等它发布之后，又变成每打开一个板块
        现取一次、各等几秒。固定预取一遍，之后都是读库。

        成本：每个板块 1 次请求（上千只成分股的大板块 2 次），精选 + 行业共约 370 个板块
        —— 全部走开盘红（**免费、不占 iFinD 配额**），受它的限速约束（`kph_rate_limit`
        实测 3 次/秒，一轮约两分多钟）。

        `only_missing`（默认开）：库里已有该日成分股的板块直接跳过。22:00 那次是从零
        开始、基本都要取；它的真正作用是让**重复触发**变得便宜。

        ⚠️ 当天名单**还没发布**时（`errcode=1020`）**不硬撞**：连着 `PROBE_BOARDS` 个
        板块都失败且一行都没写，就当「今天还没发布」整轮放弃并告警 —— 免得为一天
        白打 370 次请求。返回的 `aborted=True` 就是这种情况。
        """
        with session_scope() as session:
            codes = list(session.scalars(select(SectorBasic.code).order_by(SectorBasic.code)))
            have: set[str] = set()
            if only_missing:
                have = set(
                    session.scalars(
                        select(SectorMember.sector_code)
                        .where(SectorMember.trade_date == trade_date)
                        .distinct()
                    )
                )
        if not codes:
            logger.warning(
                "板块清单（sector_basic）是空的，成分股预取无从下手 —— 先跑一次"
                "`SectorCollector.refresh_sector_list`"
            )
            return {"trade_date": trade_date.isoformat(), "boards": 0, "written": 0, "failed": 0}

        todo = [code for code in codes if code not in have]
        if not todo:
            logger.info("成分股预取 %s：%d 个板块都已在库，无需重取", trade_date, len(codes))
            return {
                "trade_date": trade_date.isoformat(),
                "boards": 0,
                "written": 0,
                "failed": 0,
            }

        written = 0
        failed = 0
        consecutive = 0
        #: 名单「对不上账」的板块（接口说 N 只、实际只取到 M 只）。这不是失败 ——
        #: 残缺名单仍比没有好，但必须让上层看见（2026-10-28 复查）。
        partial = 0
        partial_examples: list[str] = []
        for index, code in enumerate(todo, 1):
            stats: dict = {}
            try:
                written += self.collect_members(trade_date, code, stats=stats)
                consecutive = 0
                if stats.get("short"):
                    partial += 1
                    if len(partial_examples) < 3:
                        partial_examples.append(
                            f"{code} {stats.get('unique')}/{stats.get('reported')}"
                        )
            except Exception as exc:  # noqa: BLE001 - 单个板块不该拖垮整轮
                failed += 1
                consecutive += 1
                if failed >= PROBE_BOARDS and written == 0:
                    logger.warning(
                        "开盘红 %s 的成分股连着 %d 个板块都取不到（%s），当天名单应该还"
                        "没发布，本轮放弃（待取 %d 个板块）",
                        trade_date,
                        failed,
                        exc,
                        len(todo),
                    )
                    return {
                        "trade_date": trade_date.isoformat(),
                        "boards": len(todo),
                        "written": 0,
                        "failed": failed,
                        "aborted": True,
                    }
                if consecutive >= MAX_CONSECUTIVE_FAILURES:
                    # 已经写了一些、然后源整体挂了：连续这么多都取不到就中断本轮，
                    # 别把剩下几百次请求白耗掉（也要及时让出采集锁）
                    logger.warning(
                        "开盘红 %s 的成分股连续 %d 个板块取不到，中断本轮"
                        "（已写 %d 行 / 待取 %d 个板块）",
                        trade_date,
                        consecutive,
                        written,
                        len(todo) - index,
                    )
                    break
            if index % PROGRESS_EVERY == 0:
                logger.info("成分股预取进度 %d/%d（已写 %d 行）", index, len(todo), written)
        logger.info(
            "成分股预取完成：%s 共 %d 个板块，写入 %d 行，失败 %d 个",
            trade_date,
            len(todo),
            written,
            failed,
        )
        if partial:
            logger.warning(
                "成分股预取 %s：%d 个板块的名单对不上账（接口总数 > 实际取到），"
                "板块成交额/净流入会略偏小。例：%s",
                trade_date,
                partial,
                "；".join(partial_examples),
            )
        return {
            "trade_date": trade_date.isoformat(),
            "boards": len(todo),
            "written": written,
            "failed": failed,
            # 名单残缺的板块数：`_run_members` 会把它写进 collect_log 的 message，
            # 「数据管理」页因此能看到「今天有几个板块的名单是不全的」
            "partial": partial,
        }
