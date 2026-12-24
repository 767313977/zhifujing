"""ORM 模型。"""

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.timeutil import now_cn


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    """写入时间：**确定性的北京墙上时间**（naive，字段本身不带时区）。

    历史问题（S5 独立审查 P1-02）：原来直接用 `datetime.now()`，取的是**进程本地
    时区**的墙上时间。机器时区配错（容器 UTC、换机、精简镜像）就会把 8 小时偏移
    写进 `collect_log.created_at` / `sector_member.fetched_at`，而 PIT 判定要靠这些
    时间证明「15:00 前是否已知」，偏 8 小时会直接把盘后数据算成盘中已知。

    现在固定用 `timeutil.now_cn()`（+08:00）生成，再去掉 tzinfo 写进 naive 列：
    写法与旧数据一致（SQLite `DateTime` 仍是 naive），但生成过程不再依赖 OS 时区。
    历史上已写入的 naive 行是否可按 +08:00 解释，由
    `settings.research_naive_timestamps_trusted` 显式声明，不在这里默认假定。
    """
    return now_cn().replace(tzinfo=None)


# 「资金通道 / 国家队持股」这类**口径标签**：融资融券与沪深股通天然是全市场口径，
# 净额动辄几百亿 —— 实测 2026-09-22 融资融券 -424.3 亿、深股通 -280.3 亿，长期霸占
# 流出榜前三；国家大基金 / 证金持股这类持股标签同理，它们把榜单和「累计净流入」曲线
# 全带偏。**子串匹配**。
#
# 放在 models 而不是某个业务模块里，是因为查询侧与历史数据都要用：查询侧把它并进
# `api/sector.py:BOARD_EXCLUDE` 那一串（业绩 / 身份 / 地域类）里一起当黑名单用。
# 同花顺口径的采集器（原 `jobs/collect_flows.py`）已于 2026-10-17 删除，现在只剩
# 查询侧这一道 —— 但**必须留着**：它挡的是「开始过滤之前已经落库的老数据」，
# 否则那段日子的累计曲线里还会一直挂着融资融券与股通。
#
# 名字从 `FUND_FLOW_EXCLUDE` 改成这个（2026-09-23）：并进 BOARD_EXCLUDE 之后它不再是
# 「资金流榜专用」，叫原名会让人以为轮动矩阵那份名单与它无关。
#
# 与 `api/sector.py:BOARD_EXCLUDE` 里那串「业绩 / 身份 / 地域 / 事件」的分工：那些是
# **查询侧**才剔的（开始过滤之前落库的老数据也挡得住），这里是**采集写入前**就剔、
# 只收资金通道与国家队持股这四个。举牌 / 并购重组 / 股权转让 2026-09-23 起也在剔，
# 但归在 BOARD_EXCLUDE 那边（见它的说明）。
NON_THEME_EXCLUDE = (
    "融资融券",
    "股通",  # 沪股通 / 深股通 / 港股通
    "国家大基金",
    "证金持股",
)


class TradeCalendar(Base):
    """交易日历。iFinD 的历史行情会返回周末行，必须以此表过滤。"""

    __tablename__ = "trade_calendar"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)


class IndexDaily(Base):
    """指数日线 + 市场宽度。"""

    __tablename__ = "index_daily"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32))
    close: Mapped[float | None] = mapped_column(Float)
    pct_chg: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)
    up_count: Mapped[int | None] = mapped_column(Integer)
    down_count: Mapped[int | None] = mapped_column(Integer)
    limit_up_count: Mapped[int | None] = mapped_column(Integer)
    limit_down_count: Mapped[int | None] = mapped_column(Integer)


class StockBasic(Base):
    """个股基础信息 —— 名字，加上几个**慢变**的市值 / 股本 / 市盈率指标。

    ## 写入方（**三个**，各自只传自己那几列）

    1. `collect_daily.sync_stock`（自选股 / 单只补数据，也是形态扫描里 iFinD 兜底那条路）
       —— 只传 `{code, name}`
    2. `jobs/scan_dde.py` 的 `collect_market` —— 2026-09-23 新增：DDE 抓取本来就一次
       问全市场、响应里**本来就有「股票简称」**，只是没人取。顺手存下来，是因为
       `stock_daily` 只覆盖流动性池 + 池外涨停股，池外那一千来只在日线里查不到名字，
       DDE 推送与榜上就只剩代码（实测推出来每行都是「688084 688084」）
    3. **`jobs/collect_universe.py` 建池时**（2026-09-26 新增）—— 传
       `{code, name, total_mv, free_float_shares, pe_forecast, asof, industry}`，走的是建池
       那个选股接口（**加列不增加调用次数**）。覆盖全 A（约 5500 只），**不只池子里那 3000 只**

    三个写入方都只带自己那几列，而 `upsert`（merge）与 `upsert_many`（ON CONFLICT）
    **都只更新传入的那些列** —— 实测：只传 name 不会抹掉别的列，只传 industry 也不会
    把 name 抹掉。副作用有两个，用之前知道就行：

    - `updated_at` **不会被刷新**，它现在的含义是「这行的**首次插入**时间」，
      不是「最后一次写入时间」（没有读它的地方，所以只是个语义坑）
    - 名字里有值之后就不再区分来源：自选股手工写的名字会被下一次 DDE 抓取覆盖成
      iFinD 的简称 —— 这是想要的（官方简称更准），但别指望用户自定义的名字能留住

    ## 市值 / 换手 / 市盈率的口径（2026-09-26）

    下面几个值是**按数据日的快照**，`asof` 就是那一天 —— 从 iFinD 返回的列名
    `总市值[20260924]` 里解析出来的，不是猜的。⚠️ 而**建池七天才跑一次**，
    所以读取时**必须按股价缩放到最新交易日**（见 `api/stock.py:_market_fields`），
    直接显示会停在 asof 那天、最多差 7 天。

    - `total_mv`：总市值（元）→ 读取时按股价缩放
    - `free_float_shares`：自由流通股（**股**，不是手）。同花顺自己那套口径，
      另外两个字段都由它推（**这两个不用缩放**，股本慢变）：
      `实际换手率 = 成交量 / 自由流通股`、`自由流通市值 = 自由流通股 × 最新收盘价`
    - `pe_forecast`：**预测市盈率** —— 同花顺口径的「动态市盈率」，按分析师预测净利润算。
      iFinD 按年给三列（今年 / 明年 / 后年），`pick` 取插入序第一个 = 今年
      → 读取时按股价缩放（PE 与股价成正比）
    - `float_mv`：**仍然没有写入方**，留空
    - `industry`：**2026-09-29 起有写入方了**（建池那一路，7 天一次、覆盖全 A，见写入方 3）。
      ⚠️ 值是**同花顺行业的三级路径**（「房地产-房地产-住宅开发」这种 19 字以内），与
      `limit_pool.industry` 里东财段那种单级名称**不是一套分类**；也不是开盘红精选板块的
      口径 —— **别拿它去顶 `stock_concept`**（混口径比空着更糟，`api/stock.py:themes` 里
      那句话对这里同样成立）。7 天一次意味着**新上市的票最多晚 7 天**才有这一列。
    """

    __tablename__ = "stock_basic"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32))
    industry: Mapped[str | None] = mapped_column(String(128))
    total_mv: Mapped[float | None] = mapped_column(Float)
    float_mv: Mapped[float | None] = mapped_column(Float)
    free_float_shares: Mapped[float | None] = mapped_column(Float)
    pe_forecast: Mapped[float | None] = mapped_column(Float)
    asof: Mapped[date | None] = mapped_column(Date)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class StockFinancial(Base):
    """个股最新一期财务摘要（同花顺口径，按报告期）。

    只给「杀猪盘体检」的信号 6 用：**按需拉取 + 缓存**，不做全市场批量
    （见 `services/financials`）。来源是 akshare 的 `stock_financial_abstract_ths`
    —— 免费、单只一次请求，返回的列正好是营收 / 净利 / 同比 / ROE / 毛利率 / 负债率。

    单位：金额一律**元**（来源给「823.20亿」，用 `markdown_table.to_float` 换算）；
    同比 / ROE / 毛利率 / 负债率是**百分数**（`-4.53` 表示 -4.53%）。
    `report_period` 是报告期末（如 2026-06-30），不是抓取时间；读取时要判断它是否过期。
    """

    __tablename__ = "stock_financial"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    report_period: Mapped[date] = mapped_column(Date)
    revenue: Mapped[float | None] = mapped_column(Float)
    revenue_yoy: Mapped[float | None] = mapped_column(Float)
    net_profit: Mapped[float | None] = mapped_column(Float)
    net_profit_yoy: Mapped[float | None] = mapped_column(Float)
    # 扣非口径：剔除一次性损益后的经营利润（同一次请求里就有，不额外花调用）
    deducted_net_profit: Mapped[float | None] = mapped_column(Float)
    deducted_net_profit_yoy: Mapped[float | None] = mapped_column(Float)
    # 每股指标：EPS 与每股经营现金流（元/股）。后者 < EPS 或为负 = 利润含金量差
    eps: Mapped[float | None] = mapped_column(Float)
    ocf_per_share: Mapped[float | None] = mapped_column(Float)
    roe: Mapped[float | None] = mapped_column(Float)
    gross_margin: Mapped[float | None] = mapped_column(Float)
    debt_ratio: Mapped[float | None] = mapped_column(Float)
    # 抓取时间：缓存 7 天（财报是季度数据，取太勤没意义）
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class StockDaily(Base):
    """个股日线。

    只存**不复权价 + 真实涨跌幅**：形态引擎在内存里按 `pct_chg` 复利出前复权序列，
    库里不放第二份前复权价（两种口径的价格混在一张表里迟早有人拿错）。

    **不存量比**。量比是「当日成交量 / 过去 N 日均量」的派生值，N 取 5 还是 10
    是两个不同的数；形态引擎自己按 5 日算（`patterns._volume_ratio`）。
    存一份进库只会造成两种口径并存。
    """

    __tablename__ = "stock_daily"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32))
    open: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)
    low: Mapped[float | None] = mapped_column(Float)
    close: Mapped[float | None] = mapped_column(Float)
    pct_chg: Mapped[float | None] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)
    turnover: Mapped[float | None] = mapped_column(Float)


class StockDde(Base):
    """个股 DDE 与主力净流入（iFinD 口径，日频）。

    来源是 iFinD 的两个资金指标，**一次调用同时取回**：
    - `主力净流入额`（单位：元）
    - `5日DDE`（单位：元）—— 「5日」是来源自己的窗口口径，**不是「当日 DDE」**，
      显示时别改写成后者

    ⚠️ 两条实测出来的坑（2026-09-22，见设计文档 8.43）：

    1. **周末/非交易日也会返回行**：那两行的「主力净流入额」是空的，「5日DDE」直接
       延续前一交易日的值（实测连着三行一模一样）。落库前**必须按 `trade_calendar`
       过滤** —— 否则会写出「周六也有资金流入」这种假数据。
    2. **数值格式不统一**：同一列里既有 `3157.1616万` 这种带「万」的字符串，也有
       `-61226986.74` 这种纯数字，靠 `markdown_table.to_float` 统一换算成元。

    **按需抓取**：个股页打开时若库里没有最近交易日的数据就现取一次（与 `sector_member`
    同一套路数），之后读库 —— 页面不直连外部接口是本站的硬约束，这里是明列的例外之一
    （另一处是板块成分股；原来还有选股器，2026-09-25 整个删掉了，见设计文档 8.65）。
    """

    __tablename__ = "stock_dde"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    # 单位一律**元**（来源就是元），字段名不带单位但注释写死，免得以后按万元算错
    net_inflow: Mapped[float | None] = mapped_column(Float)
    dde: Mapped[float | None] = mapped_column(Float)


class LimitPool(Base):
    """涨停 / 跌停 / 炸板池。iFinD 无此数据，唯一来源是 akshare push2ex。"""

    __tablename__ = "limit_pool"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    # up=涨停 down=跌停 broken=炸板
    pool_type: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32))
    pct_chg: Mapped[float | None] = mapped_column(Float)
    price: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)
    float_mv: Mapped[float | None] = mapped_column(Float)
    total_mv: Mapped[float | None] = mapped_column(Float)
    turnover: Mapped[float | None] = mapped_column(Float)
    seal_amount: Mapped[float | None] = mapped_column(Float)
    first_seal_time: Mapped[str | None] = mapped_column(String(16))
    last_seal_time: Mapped[str | None] = mapped_column(String(16))
    open_times: Mapped[int | None] = mapped_column(Integer)
    consecutive: Mapped[int | None] = mapped_column(Integer)
    # ⚠️ **这一列混了两种分类体系**（2026-10-28 体检查明，docstring 口径更正）：
    #   · 2026-09 换源之后的行来自东财 push2ex 的「所属行业」，是**单级**行业名
    #     （半导体 / 家居用品 / 铁路公路）；
    #   · 更早的行由 iFinD 写入，是**同花顺三级路径**（「电子-半导体-集成电路」）。
    # 两种值都合法、都非空，只看一行分不出是哪一种；**不能跨日期按它分组 / 求和**
    # （同一天内一致，跨月就会混出两套名字）。要做全市场一致的行业分类请用
    # `stock_basic.industry`（同花顺三级路径，7 天一次覆盖全 A），
    # 要做短线板块归属请用 `stock_concept`（开盘啦精选板块，只覆盖涨停股）。
    industry: Mapped[str | None] = mapped_column(String(64))


# sector_daily.source 的取值。见 jobs/collect_sectors.py 的模块说明。
#
# 旧版有 ths_index / ths_summary / ifind 三个来源与一套「谁能覆盖谁」的优先级；
# 换开盘红之后**只剩一个来源**：它的板块排行接口一次给全某个口径当日的所有板块，
# 当日与历史是同一条代码路径，不存在兜底与次日订正，优先级机制也就没有意义了。
SOURCE_KPH = "kph"


class SectorDaily(Base):
    """板块日度行情。

    采用**开盘红**分类口径（`kph_selected` 精选 270 个 / `kph_industry` 行业 104 个）。
    开盘红是开盘啦团队的新版 App，它的「精选板块」是自有分类，命名贴近短线
    （芯片 / 算力 / AI应用 / 机器人概念 / 次新股），见设计文档 8.32。

    ⚠️ 开盘红的板块行只反解出**代码 / 名称 / 涨跌幅 / 成交额**四列，其余列要么
    换个口径就不是同一个含义、要么没有验证手段（详见 `sources/kaipanhong.py`
    顶部说明）。所以 `up_count` / `down_count` 仍是**恒为 None**，页面显示 `—` ——
    宁可空着，也不填一个猜的数。

    ⚠️ 但其中**几列的写入方不是采集器**，用它之前要知道（它们是「别的代码 path 往
    同一张表补的列」，而本表的每日采集是整天替换 —— 采集器必须把它们原样带回去，
    见 `jobs/collect_sectors._kept_external`）：

    - `net_inflow`：`jobs/collect_board_flow.py` 算的（板块成分股 × 逐股主力净流入）
    - `member_count`：同一个 job 顺手存的（它本来就要拉全部板块的成分名单，
      不存等于白拉）。**它是「宽泛板块」的判据** —— 资金流三个视图按
      `Settings.board_flow_max_members` 把成员过多的板块剔掉
    - `leader_name` / `leader_pct_chg`：**「龙一~龙五」**，`collect_members` 顺手写的
      （2026-10-08 加）。依据是开盘红成分股接口返回的**原始顺序**前 5 只 —— 与短线侠
      板块轮动页的「领涨」行逐位一致，机制与实测见 `collect_sectors._write_leaders`
    """

    __tablename__ = "sector_daily"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    sector_code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(64))
    # kph_selected / kph_industry
    #
    # ⚠️ 注意开盘红的**行业**代码（881121 半导体）与同花顺行业代码是同一套，而本表
    # 主键是 (trade_date, sector_code)、**不含 taxonomy**。当年并存会互相覆盖，
    # 所以切换时旧口径的行必须整体清掉（见设计文档 8.32.3）。
    taxonomy: Mapped[str | None] = mapped_column(String(16))
    # 目前恒为 kph
    source: Mapped[str | None] = mapped_column(String(16))
    # 开盘啦的**强度值**（合成指标，上万即强势）：它才是开盘啦 App 板块榜的排序依据。
    # 两个口径都有，但**量纲不可跨口径比**（精选极值上万、行业一千出头），
    # 所以板块轮动页按强度排时要跟口径一起看。见 sources/kaipanhong.py 的列说明。
    strength: Mapped[float | None] = mapped_column(Float)
    pct_chg: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float)
    net_inflow: Mapped[float | None] = mapped_column(Float)
    up_count: Mapped[int | None] = mapped_column(Integer)
    down_count: Mapped[int | None] = mapped_column(Integer)
    member_count: Mapped[int | None] = mapped_column(Integer)
    # 领涨股。**开盘红口径**：`collect_members` 把成分股接口的前 5 只（龙一~龙五）
    # 用「、」连成一个字符串写进来，`leader_pct_chg` 是龙一的当日涨幅。
    # ⚠️ 声明 128 是给「五个名字 + 分隔符」留位（实测最长约 30 字）。SQLite **不强制**
    # VARCHAR 长度、而本项目的库只自动新增列、不改型，所以老库里标的是 VARCHAR(32) 也存得下。
    leader_name: Mapped[str | None] = mapped_column(String(128))
    leader_pct_chg: Mapped[float | None] = mapped_column(Float)


class SectorBasic(Base):
    """板块基础信息（名称与代码）。

    开盘红的板块排行榜本身就把代码与名称一起给了，所以本表只是把「某个交易日采集到
    的板块清单」固化下来 —— 板块增删很慢，不必每天刷。
    """

    __tablename__ = "sector_basic"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    # kph_selected / kph_industry
    taxonomy: Mapped[str] = mapped_column(String(16))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SectorMember(Base):
    """板块成分股快照。**打开板块时现取 + 收盘后 22:00 预取一遍**，不是逐日回补。

    开盘红有专门的成分股接口（`ZhiShuStockList_W8`），**当日要等盘后更新**（实测同
    一天 21:20 取不到、21:55 就有了，不是固定时刻），换来了两个好处：一次 1000 行、
    翻页到底没有行数上限，且带连板与主力净额等标签。原先用 iFinD 选股接口时每次
    只给 100 行，上千只成分股的大板块会被静默截断。

    两条写入路径：① 打开板块时现取（`api/sector._board_members`）；② 22:00 的
    `SectorCollector.collect_all_members` 把当天**所有**板块一次预取（2026-10-08 加）——
    有了它，白天那个「还没发布 → 0 只」的窗口过去之后，点开任何板块都是读库、秒开。
    """

    __tablename__ = "sector_member"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    sector_code: Mapped[str] = mapped_column(String(32), primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32))
    close: Mapped[float | None] = mapped_column(Float)
    pct_chg: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)
    turnover: Mapped[float | None] = mapped_column(Float)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    __table_args__ = (
        # 个股页「所属题材」按 code 反过来查它属于哪些板块（`api/stock.themes`）。
        # 主键以 trade_date 开头，按 code 查用不上 —— 实测要扫当天全部 ~6.7 万行
        # （6ms/次）；加上这个索引后走 code 等值区间（2026-10-21）。
        Index("ix_sector_member_code_date", "code", "trade_date"),
    )


class StockEventCache(Base):
    """个股公告 / 研报 / 解禁的按需缓存（打开个股页或体检时现取、写这里）。

    为什么要落库而不是只放进程内字典：杀猪盘体检也要读同一批数据，而它在
    每次打开个股页时都会跑 —— 不共享缓存的话，同一条公告在几秒内会被拉两次。
    落库还能跨重启保留：公告 6 小时、研报/解禁 24 小时内不重复请求上游。
    """

    __tablename__ = "stock_event_cache"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    #: notices / reports / unlock
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    #: 归一后的行（`sources.em_events` 的 dataclass 转 dict），保持上游顺序
    payload: Mapped[list] = mapped_column(JSON, default=list)


class StockConcept(Base):
    """个股所属的开盘红**精选板块**（只针对当日涨停股）。

    这是「题材 × 涨停」联动的桥：涨停池的行业字段是申万口径且截断 4 字，与本站
    板块对不上，所以改成直接按「个股 → 板块」落库。

    来源是开盘红的**涨停天梯**（`GetZhangTingTianTi`），它逐只给出涨停股所属的
    精选板块代码与名称，实时与历史都通。这也是本表只能覆盖涨停股的原因 ——
    非涨停个股没有可用的归属接口（见设计文档 8.32.4）。

    ⚠️ 2026-10-21 起，个股页的「所属题材」**不再只靠这张表**：它优先读
    `sector_member`（全市场的板块成分股快照），本表只作退路，见
    `api/stock.themes`。别看到这张表里有记录就以为那就是该股当前的板块归属。
    """

    __tablename__ = "stock_concept"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    concept: Mapped[str] = mapped_column(String(64), primary_key=True)


class LimitReason(Base):
    """涨停原因（**同花顺**口径）。

    来源是同花顺数据中心的涨停池接口（`sources/ths_limit_up.py`），逐只给
    「房地产+城市更新+北京国资」这种串。**与开盘红无关**：开盘红的免费接口里没有
    这个字段（`ZhuShuList` 是按板块聚合的成员表），App 里那个「涨停原因」是付费功能。

    只覆盖涨停股，按 `(trade_date, code)` 与 `limit_pool`（东财口径）对齐。两边家数
    会差几只（ST / 新股 / 北交所的处理不同），对不上的票在页面上留空 —— 不拿别的东西顶。
    """

    __tablename__ = "limit_reason"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    # 原样存：「水暖阀门+医疗器械+资产出售+业绩扭亏」。**不拆**成多个字段 ——
    # 里面混着行业、事件、地域，拆开就再也拼不回接口给的那串了
    reason: Mapped[str] = mapped_column(String(128))


class Lhb(Base):
    """龙虎榜。iFinD 无此数据，唯一来源是 akshare push2ex。"""

    __tablename__ = "lhb"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    reason: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32))
    close: Mapped[float | None] = mapped_column(Float)
    pct_chg: Mapped[float | None] = mapped_column(Float)
    net_buy: Mapped[float | None] = mapped_column(Float)
    buy_amount: Mapped[float | None] = mapped_column(Float)
    sell_amount: Mapped[float | None] = mapped_column(Float)
    interpretation: Mapped[str | None] = mapped_column(Text)


class LhbSeat(Base):
    """龙虎榜个股**买卖前五席位**（东财「个股龙虎榜详情」）。

    与 `Lhb` 的分工：那张表是**个股汇总**（净买额 / 买入额 / 卖出额），这张是
    **席位明细** —— 哪家营业部买了多少、卖了多少。同一只票同一天有买入前五与卖出
    前五两组，用 `side` 区分；`rank` 是东财返回的序号（1~5）。

    ⚠️ 采集成本：逐股逐日调用（一只票买 / 卖各 1 次），源限速 1 次/秒，所以只放在
    晚间那趟（`run_late`），不进 15:05 主链；历史用 `scripts/backfill_lhb_seats.py` 补。

    2026-12-08 更正：`LhbInstitution` 的注释里曾写「逐股营业部明细做不了（接口已
    下线）」—— 实测东财 `stock_lhb_stock_detail_em` 仍可用（akshare 1.18.96），
    这里就是那份明细。
    """

    __tablename__ = "lhb_seat"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    # buy / sell：买入前五 / 卖出前五
    side: Mapped[str] = mapped_column(String(4), primary_key=True)
    rank: Mapped[int] = mapped_column(Integer, primary_key=True)
    # 股票名冗余存一份：席位反查（按营业部名倒查个股）时不必再 join `lhb`
    name: Mapped[str | None] = mapped_column(String(32))
    seat_name: Mapped[str] = mapped_column(String(128))
    buy_amount: Mapped[float | None] = mapped_column(Float)
    sell_amount: Mapped[float | None] = mapped_column(Float)
    net_amount: Mapped[float | None] = mapped_column(Float)
    # 占总成交比例：东财给的是小数（0.503585 = 50.36%）
    buy_ratio: Mapped[float | None] = mapped_column(Float)
    sell_ratio: Mapped[float | None] = mapped_column(Float)


class MarketSentiment(Base):
    """市场情绪物化快照。情绪曲线要快速读 60 天，实时计算太慢。"""

    __tablename__ = "market_sentiment"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    limit_up_count: Mapped[int | None] = mapped_column(Integer)
    limit_down_count: Mapped[int | None] = mapped_column(Integer)
    broken_count: Mapped[int | None] = mapped_column(Integer)
    seal_rate: Mapped[float | None] = mapped_column(Float)
    broken_rate: Mapped[float | None] = mapped_column(Float)
    max_consecutive: Mapped[int | None] = mapped_column(Integer)
    up_count: Mapped[int | None] = mapped_column(Integer)
    down_count: Mapped[int | None] = mapped_column(Integer)
    # 涨跌超 5% 的家数（全市场口径，走 iFinD 选股的 matched）。
    # 与涨跌家数一样**只有当日值** —— 历史回补时留空，不是 0
    up5_count: Mapped[int | None] = mapped_column(Integer)
    down5_count: Mapped[int | None] = mapped_column(Integer)
    total_amount: Mapped[float | None] = mapped_column(Float)
    # 昨日涨停股今日均涨幅：打板赚钱效应
    yesterday_limit_today_avg: Mapped[float | None] = mapped_column(Float)


class FearGreedDaily(Base):
    """A 股恐惧贪婪指数的六项**原始指标**（0-100 读数在读取时现算）。

    只存原始值、不存分数：分数是「滚动分位」的派生值（见
    `services/fear_greed.percentile_score`），窗口或分档口径改了只要重算，
    不必重新回补数据；也就不存在「原始值与分数两套口径不一致」的风险。

    ⚠️ 宽度这一项**不是**取 `market_sentiment.up_count` —— 那个字段只有当日值、
    历史回补时留空（见它的注释），拿它做不了任何需要历史的分位。这里是从
    `stock_daily.pct_chg` 按日反算的，口径是「库里有全市场日线的那批票」，
    与乐咕乐股的全市宽度同源可比、绝对值可能略有出入，页面上如实说明。
    """

    __tablename__ = "fear_greed_daily"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    # 上证指数近 20 个交易日日对数收益率的标准差，年化后换成百分数（越大越恐慌）
    volatility: Mapped[float | None] = mapped_column(Float)
    # 上证指数 RSI(14)，Wilder 平滑
    rsi14: Mapped[float | None] = mapped_column(Float)
    # 两市成交额 / 前 20 个交易日均值（相对量能）
    turnover_ratio: Mapped[float | None] = mapped_column(Float)
    # 沪深两市融资余额 + 融券余额 合计的 20 日变化率（%）
    margin_chg: Mapped[float | None] = mapped_column(Float)
    # `margin_chg` 用的两融合计值**来自哪一天**：两融 T+1 才齐，最新一天缺数时
    # 沿用上一个齐全日（最多 3 个交易日，见 `jobs/collect_fear_greed._carry_forward`）。
    # 等于 `trade_date` 或空表示当天值；早于它表示这一项是沿用的旧值 —— 前端据此
    # 在数值旁标「沿用 10-29」，否则 15:05 之后读者会把前一天的数当成当天的。
    margin_date: Mapped[date | None] = mapped_column(Date)
    # 上涨家数 /（上涨 + 下跌）× 100，%
    breadth: Mapped[float | None] = mapped_column(Float)
    # (涨停 - 跌停) / (涨停 + 跌停) × 100，%
    limit_strength: Mapped[float | None] = mapped_column(Float)


class BreadthDaily(Base):
    """市场宽度温度计的原始日度值（**全市场个股日线反算**，读取侧不做二次加工）。

    两组维度：
    - `above_ma*`：当日收盘价站上 N 日均线的个股占比（%）。**不满 N 根 K 线的票
      不进该档分母**（新股上市第 5 天就算「站上 250 日线」是假信号），所以三档
      分母各自不同；历史还不够长的阶段 `above_ma250` 整列为 NULL。
    - `high* / low*`：创 N 日收盘新高 / 新低的家数（close 等于含当日窗口的极值
      即记为「创」）。新高新低差看指数新高有没有广度支撑。

    口径与 `FearGreedDaily.breadth` 同源（都是 `stock_daily` 里当天有行情的全市场
    批次），但恐贪那个只取「当日上涨占比」一个截面，这里要用到每只票过去一年的
    K 线，计算在采集 job 里用窗口函数完成（见 `jobs/collect_breadth.py`）。
    """

    __tablename__ = "breadth_daily"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    # 站上 MA20 / MA60 / MA250（年线）的个股占比，百分数；历史不足时为 NULL
    above_ma20: Mapped[float | None] = mapped_column(Float)
    above_ma60: Mapped[float | None] = mapped_column(Float)
    above_ma250: Mapped[float | None] = mapped_column(Float)
    # 创 60 / 250 个交易日收盘新高、新低的家数
    high60: Mapped[int | None] = mapped_column(Integer)
    low60: Mapped[int | None] = mapped_column(Integer)
    high250: Mapped[int | None] = mapped_column(Integer)
    low250: Mapped[int | None] = mapped_column(Integer)
    # 当日参与统计的有效票数（有收盘价且 K 线数 ≥ 20），说明占比的分母量级
    universe_count: Mapped[int | None] = mapped_column(Integer)


class VolatilityDaily(Base):
    """期权隐含波动率日线：期权市场给出的隐含波动率，A 股的「恐慌指数」。

    来源（2026-12-24 换源）：**上交所官方期权风险指标**（`query.sse.com.cn` 的
    `SSE_ZQPZ_YSP_GGQQZSXT_YSHQ_QQFXZB_DATE_L`，按日取、历史回溯到 2015-02-09），
    站内按「30 天恒定到期平值隐含波动率」合成（方法与口径见 `jobs/collect_qvix.py`）。
    旧源期权论坛 `1.optbbs.com` 的日线自 2026-11-18 起断更，已弃用。

    50ETF 对应 510050 期权（2015-02-09 起），300ETF 对应 510300 期权（2019-12-23 起）；
    历史已按新口径全量重算。`open/high/low` 与 `close` 同值（合成序列只有收盘值）。

    单位是**百分数**（17.95 表示隐含波动率 17.95%）。**与指数反向** —— 指数跌、波动率升。
    """

    __tablename__ = "volatility_daily"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)  # QVIX50 / QVIX300
    name: Mapped[str | None] = mapped_column(String(32))
    # 接口本来就给 OHLC，原样存下来（面板当前只用 close，但丢掉不可逆）
    open: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)
    low: Mapped[float | None] = mapped_column(Float)
    close: Mapped[float | None] = mapped_column(Float)


class FuturesBasisDaily(Base):
    """期指年化基差的原始日度值（akshare 采集，读取侧不做二次加工）。

    一行 = 一个交易日 × 一个期指品种（IF 沪深300 / IH 上证50 / IC 中证500 /
    IM 中证1000）。期货价是主力连续合约收盘价，现货价是对应指数收盘价。

    - `basis_pct` = (期货 − 现货) / 现货 × 100（%）。**负值 = 贴水**，
      贴水越深说明对冲需求越旺（中性策略的空头成本）
    - `annual_pct` = basis_pct × 365 / 距交割日天数（%）。交割日取交割月
      第三个周五；主力连续近似当月合约，距交割不足 8 天按下月合约算
      （跟上主力按成交量提前约 7 天换月的节奏，口径写进
      `jobs/collect_futures_basis.py` 与面板说明），原始基差不受换月口径影响
    """

    __tablename__ = "futures_basis_daily"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    # IF / IH / IC / IM
    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    # 现货指数名：沪深300 / 上证50 / 中证500 / 中证1000
    name: Mapped[str | None] = mapped_column(String(32))
    future_close: Mapped[float | None] = mapped_column(Float)
    spot_close: Mapped[float | None] = mapped_column(Float)
    basis_pct: Mapped[float | None] = mapped_column(Float)
    annual_pct: Mapped[float | None] = mapped_column(Float)
    days_to_expiry: Mapped[int | None] = mapped_column(Integer)


class ErpDaily(Base):
    """ERP 股债性价比的原始日度值（沪深300 盈利收益率 − 10Y 国债收益率）。

    - `pe_ttm`：沪深300 滚动市盈率（iFinD EDB，单位：倍）
    - `bond_yield`：中国 10 年期国债收益率（akshare，单位：%）
    - `erp` = 100 / PE − 10Y（百分点）。**ERP 越高 = 股票相对债券越便宜**；
      历史分位（滚动 250 交易日）在读取时现算，复用恐贪的
      `services/fear_greed.percentile_score`，所以改窗口不用回补数据
    """

    __tablename__ = "erp_daily"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    # 000300.SH / 沪深300（目前是固定一行口径，留着以防以后加中证 500 等）
    index_code: Mapped[str | None] = mapped_column(String(16))
    index_name: Mapped[str | None] = mapped_column(String(32))
    pe_ttm: Mapped[float | None] = mapped_column(Float)
    bond_yield: Mapped[float | None] = mapped_column(Float)
    erp: Mapped[float | None] = mapped_column(Float)


class IndexValuation(Base):
    """核心指数的估值采样点（PE-TTM / PB），用来算「近 10 年分位」。

    来源：蛋卷指数估值（danjuanfunds）的公开接口 —— 返回的是**周频**序列
    （实测 2016-10-24 起共 516 个点，正好覆盖近 10 年）。为什么不取日频：
    公开源里只有中证官网给日频，但它一次只回最近 20 个交易日，攒不出十年。

    ⚠️ **没有 PS**：公开源没有指数级 10 年 PS 历史（2026-10-23 实测），
    这一列刻意不加 —— 宁可缺，不做假数据。个股的 PE/PB 分位是另一套（按需取），
    别拿这张表去顶。

    ⚠️ 采样频率是**周**，所以 `trade_date` 是「采样日」而不是「每个交易日」；
    同名指数的分位窗口里点数约 500 个，不是 2500 个。
    """

    __tablename__ = "index_valuation"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    #: 站内统一指数代码（000300.SH / 399006.SZ …），与 `index_daily` 同口径
    index_code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32))
    #: 滚动市盈率（倍），来源直接给的就是 TTM 口径
    pe_ttm: Mapped[float | None] = mapped_column(Float)
    #: 市净率（倍）
    pb: Mapped[float | None] = mapped_column(Float)
    #: 数据来源标识（目前只有 danjuan），排查口径问题时用
    source: Mapped[str | None] = mapped_column(String(16))


class RpsDaily(Base):
    """相对强度 RPS：近 50 / 120 / 250 个交易日涨幅的**全市场百分位**（0-100）。

    为什么要有它：形态是「是 / 否」，选股还需要一个**横截面排序** —— 同样命中
    「均线多头」，涨得比全市场 95% 的票强和只有 60% 强，是两回事。

    为什么 2026-10-24 加了 50 日：「双高」（RPS50 ≥ 90 且 RPS120 ≥ 85）是回测里
    唯一站得住的用法，而它必须有 50 日这一档；只留 120/250 时排在最前面的是
    「过去一年涨得最多」的票，很多已经掉头（RPS250 99、120 日 −27% 的那种）。

    - `ret50` / `ret120` / `ret250`：用 `stock_daily.pct_chg` **复利**出来的区间涨幅（%），
      不是收盘价比值 —— 库里存的是不复权价，直接比会被除权除息带偏
    - `rps50` / `rps120` / `rps250`：该涨幅在全市场（当天有数据的票）里的**中位秩**百分位
    - 窗口按**交易日**截取，窗口内缺几天时按实际可用的天数算，但至少要有 90% 的天数，
      否则这一档记 None（不拿半截窗口冒充 250 日涨幅）

    只保留每天一行（全市场约 5000 行/天），由 `jobs/scan_rps` 收盘后重算当天。
    """

    __tablename__ = "rps_daily"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    #: 20 日窗口（B0 新增，2026-11-08）：趋势/低位启动策略用短周期相对强度。
    #: 与 50/120/250 **同一套口径**（pct_chg 复利、交易日截窗、90% 覆盖、中位秩），
    #: 只是窗口不同；新增字段不改旧字段含义。
    ret20: Mapped[float | None] = mapped_column(Float)
    ret50: Mapped[float | None] = mapped_column(Float)
    #: 60 日窗口（B0 新增）：中短线趋势的中间档。
    ret60: Mapped[float | None] = mapped_column(Float)
    ret120: Mapped[float | None] = mapped_column(Float)
    ret250: Mapped[float | None] = mapped_column(Float)
    rps20: Mapped[float | None] = mapped_column(Float)
    rps50: Mapped[float | None] = mapped_column(Float)
    rps60: Mapped[float | None] = mapped_column(Float)
    rps120: Mapped[float | None] = mapped_column(Float)
    rps250: Mapped[float | None] = mapped_column(Float)


# ---- 会员与登录态（2026-09-28，设计见设计文档 §8.69）----
#
# 这三张表是「邀请码注册 + 登录」的全部存储。刻意**不引入任何第三方鉴权库**：
# 密码哈希用标准库的 `hashlib.scrypt`、令牌用 `secrets.token_urlsafe`，
# 于是云端部署不必装新包（`requirements.txt` 一行都不用改）。
#
# ⚠️ `db.py` 的自动迁移只做「给老表加可空列」，**管不了改主键**。而下面
# `watchlist` / `review_note` 从单列主键变成了复合主键 —— 那两张表的改造靠
# `scripts/multiuser_migrate.py` 手工做一次（建新表 → 搬数据 → 删旧表 → 改名）。


class AppUser(Base):
    """会员账号（含管理员）。"""

    __tablename__ = "app_user"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(32), unique=True)
    # 一整串 `scrypt$n$r$p$盐$摘要`（见 services/auth.py 的 hash_password）。
    # **不存明文、不可逆**；盐和参数都在同一串里，将来调参数也不会与老值对不上
    password_hash: Mapped[str] = mapped_column(String(256))
    # 只有管理员能碰 /api/admin/*（那几个接口会触发采集、烧 iFinD 配额）
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # 「**最近访问**」—— 任何带会话的请求都会（按 1 小时节流）刷新它，不是「最近登录」。
    #
    # ⚠️ 为什么非改不可：会话是**滑动续期 30 天**的（`auth.resolve_session`），会员只要
    # 一直在用就**永远不用重新登录** —— 只记「登录那一刻」的话，这一列会一直停在注册那天
    # （2026-10-09 用户就是看到三位会员全停在 09-28 才发现的）。
    #
    # ⚠️ 列名沿用了历史上的 `last_login_at`：库里已经有这一列，而项目没上 Alembic、
    # `db._add_missing_columns` **只加列不改名**（见 db.py 的说明）。改名要手工上线上库，
    # 不值得 —— 所以属性叫 `last_seen_at`、物理列还叫 `last_login_at`，读原表时别被名字骗了。
    last_seen_at: Mapped[datetime | None] = mapped_column("last_login_at", DateTime)
    # 停用而不是删号：删号会让「谁用哪个邀请码进来的」断链。
    # **非空即停用**（与 invite_code.disabled_at 同一套约定）
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime)


class InviteCode(Base):
    """一次性邀请码。注册成功即消费掉。"""

    __tablename__ = "invite_code"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    # 这个码打算给谁（自己看得懂就行，纯备注）
    note: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # 一次性 = `used_by` 非空即作废。
    # ⚠️ 刻意不做「回收后重用」：码一旦与某个账号绑定，重用它就等于抹掉
    # 「这个账号是拿哪个码进来的」这条记录，而那正是发一次性码的意义所在
    used_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    used_at: Mapped[datetime | None] = mapped_column(DateTime)
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime)


class UserSession(Base):
    """登录会话。**存令牌的哈希，不存原文。**"""

    __tablename__ = "user_session"

    # sha256(令牌) 的十六进制。cookie 里放原文、这里只放摘要 ——
    # 库被看到（备份、快照、误提交）也不能直接拿去冒充登录
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # 滑动过期：每次带有效 cookie 访问就往后推（见 services/auth.py）
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    user_agent: Mapped[str | None] = mapped_column(String(200))


class Watchlist(Base):
    """自选股。**按用户隔离**（2026-09-28 起，见设计文档 §8.69）。"""

    __tablename__ = "watchlist"

    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"), primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32))
    tags: Mapped[list | None] = mapped_column(JSON)
    note: Mapped[str | None] = mapped_column(Text)
    added_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ReviewNote(Base):
    """每日复盘笔记。**按用户隔离**（2026-09-28 起）。"""

    __tablename__ = "review_note"

    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    market_view: Mapped[str | None] = mapped_column(Text)
    next_plan: Mapped[str | None] = mapped_column(Text)
    # --- 结构化笔记（FEAT-JOURNAL-STRUCT，2026-10-31）---
    #: 今日主线（自由标签，去重后存）
    mainlines: Mapped[list | None] = mapped_column(JSON)
    #: 做错 / 做得好的标签（前端给固定候选，也允许自由输入）
    mistake_tags: Mapped[list | None] = mapped_column(JSON)
    good_tags: Mapped[list | None] = mapped_column(JSON)
    #: 明日观察点（自由文本）
    watch_points: Mapped[str | None] = mapped_column(Text)
    #: 关联的明日计划 id（可空）
    plan_ids: Mapped[list | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now
    )


class UserRiskPref(Base):
    """用户风控偏好（FEAT-RISK-GUARD，2026-10-31）。**只做提醒，不阻止操作**。

    默认值刻意保守：单票 30%、单题材 50%、连板高度 ≥6 或恐贪 ≥80 视为过热。
    `strict_mode` 目前只影响前端提示强度（默认仍只提示）。
    """

    __tablename__ = "user_risk_pref"

    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"), primary_key=True)
    max_position_pct: Mapped[float | None] = mapped_column(Float)
    max_theme_pct: Mapped[float | None] = mapped_column(Float)
    heat_consecutive: Mapped[int] = mapped_column(Integer, default=6)
    heat_temperature: Mapped[int] = mapped_column(Integer, default=80)
    strict_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now
    )


class TradeJournal(Base):
    """交易日志：**一笔完整的买卖回合**（2026-10-18 清单 #1）。

    为什么一行是一整笔而不是逐笔成交：复盘要回答的是「这笔交易做得怎么样」，
    而分批买卖会把同一笔拆成多行、统计时又得自己合并。先按回合记；将来真要做
    分批加减仓，再加一张 `trade_fill` 子表，不要改这张表的语义。

    收益 / 最大回撤 / 持有天数 / 止损是否触发都**不落库**：它们由 `stock_daily`
    现算（见 `services/trade_journal.py`），改了算法不用回补历史。
    """

    __tablename__ = "trade_journal"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    code: Mapped[str] = mapped_column(String(16))
    name: Mapped[str | None] = mapped_column(String(32))
    entry_date: Mapped[date] = mapped_column(Date)
    entry_price: Mapped[float] = mapped_column(Float)
    #: 买入股数（可选）。买入金额 = 买入价 × 股数，**现算不落库**（改价不用回补）
    shares: Mapped[int | None] = mapped_column(Integer)
    exit_date: Mapped[date | None] = mapped_column(Date)
    exit_price: Mapped[float | None] = mapped_column(Float)
    #: 仓位：占自己总资金的比例（0-100）。只用于展示，不参与收益计算
    position_pct: Mapped[float | None] = mapped_column(Float)
    #: 理由来源：pattern / wudao / theme / other
    reason_type: Mapped[str] = mapped_column(String(16), default="other")
    #: 形态 key / 悟道池 key / 题材名；other 时留空、用 reason_text
    reason_key: Mapped[str | None] = mapped_column(String(64))
    reason_text: Mapped[str | None] = mapped_column(Text)
    #: 计划止损位（元）。没设就是 None，止损相关指标也返回 None
    plan_stop: Mapped[float | None] = mapped_column(Float)
    #: 来自哪条计划（`trade_plan.id`，可空）。计划页「记一笔」写在这里，
    #: 计划侧据此算执行率与计划价 vs 实际价（FEAT-PLAN-LOOP）。
    plan_id: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    __table_args__ = (
        Index("ix_trade_journal_user_entry", "user_id", "entry_date"),
        # 一条计划**最多**对应一笔交易日志（2026-11-08 审计 P1-01/P1-02）。
        # 以前只有普通索引：`from-plan` 连点两次就会插两笔，`execute` 并发也会各插一笔。
        # SQLite 里 NULL 互不相等，所以手工持仓（`plan_id` 为空）不会互相冲突。
        # 老库由 `db._add_missing_indexes` 自动补建 —— 上线前已核对线上库没有重复
        # （带 plan_id 的日志 0 行），否则建索引会失败。
        Index("ux_trade_journal_user_plan", "user_id", "plan_id", unique=True),
    )


class TradeT(Base):
    """挂在一笔底仓（`TradeJournal`）下面的一次做 T（2026-10-21 做 T 记录需求）。

    正 T = 先买后卖（用的是**昨日及以前**的底仓，当天买的那部分不能卖）；
    倒 T = 先卖后买。第二腿没做（正 T 没卖出 / 倒 T 没接回）时那一腿留空，
    计算时用底仓的期末价顶上，并标记为「未完成」（见 `services.trade_journal._t_metrics`）。

    为什么记比例不记股数：交易日志一直按百分比记（`position_pct`），从没记过股数，
    这里保持同一口径。代价是算不了「最低 5 元」佣金（见 `config.FEE_BUY`）。
    """

    __tablename__ = "trade_t"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    #: 删除底仓时级联删掉（`db.py` 已开 PRAGMA foreign_keys=ON）
    trade_id: Mapped[int] = mapped_column(
        ForeignKey("trade_journal.id", ondelete="CASCADE")
    )
    #: 第一腿日期
    trade_date: Mapped[date] = mapped_column(Date)
    #: 第二腿日期。默认与 `trade_date` 相同；不同就是隔日 T。没做第二腿时为 None
    leg2_date: Mapped[date | None] = mapped_column(Date)
    #: "long" = 正T（先买后卖）/ "short" = 倒T（先卖后买）
    direction: Mapped[str] = mapped_column(String(8))
    buy_price: Mapped[float | None] = mapped_column(Float)
    sell_price: Mapped[float | None] = mapped_column(Float)
    #: 这次 T 的数量占底仓的比例（0-100）。1/3 仓就填 33
    ratio_pct: Mapped[float] = mapped_column(Float)
    #: oversold（日线做T超跌）/ intraday_high（分时冲高）/ theme_fade（题材退潮）/ other
    trigger: Mapped[str] = mapped_column(String(16), default="other")
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    __table_args__ = (Index("ix_trade_t_trade", "trade_id", "trade_date"),)


class TradePlan(Base):
    """次日计划：**过 `buy_price` 买、破 `stop_price` 放弃**（2026-10-18 清单 #2）。

    一行 = 一个用户对一只票在某一个交易日的计划。结果（是否触发 / 触发后走势）
    不落库，用当日与之后的日线现算（见 `services/trade_plan.py`）。
    """

    __tablename__ = "trade_plan"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    code: Mapped[str] = mapped_column(String(16))
    name: Mapped[str | None] = mapped_column(String(32))
    #: 计划针对的交易日（通常写在头一天晚上）
    plan_date: Mapped[date] = mapped_column(Date)
    buy_price: Mapped[float] = mapped_column(Float)
    stop_price: Mapped[float] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)

    # --- 计划闭环（FEAT-PLAN-LOOP，2026-10-31）------------------------------
    #: 来源：形态 key（`wudao_sample` 等）/ 悟道池 key / `manual`
    source: Mapped[str | None] = mapped_column(String(32))
    #: 来源显示名（形态中文名 / 悟道池名），列表直接展示，免回查注册表
    source_name: Mapped[str | None] = mapped_column(String(64))
    #: 名单信号日（形态命中的那一天），与 `plan_date`（执行日）区分开
    signal_date: Mapped[date | None] = mapped_column(Date)
    #: 名单给的参考价（信号日收盘 / 突破价），用户改计划时仍留着对照
    ref_price: Mapped[float | None] = mapped_column(Float)
    #: 买入价区上限：`buy_price` 仍是触发价（下限），超过 `buy_high` 不再追
    buy_high: Mapped[float | None] = mapped_column(Float)
    target_price: Mapped[float | None] = mapped_column(Float)
    #: 仓位备注（自由文本：几成仓、分几笔），只是提示，不参与计算
    position_note: Mapped[str | None] = mapped_column(Text)
    #: 仅观察：不进入执行统计
    observe_only: Mapped[bool] = mapped_column(Boolean, default=False)
    #: 计划状态：observe / pending / executed / cancelled / expired（null = 还没同步过）
    status: Mapped[str | None] = mapped_column(String(16))
    #: `manual` = 用户手动改过，自动核对不再覆盖；`auto` = 由日线核对同步
    status_source: Mapped[str | None] = mapped_column(String(8))
    #: 实际买入价（用户回填）；填了就算「已执行」
    actual_price: Mapped[float | None] = mapped_column(Float)
    #: 是否按计划执行（回填）
    followed_plan: Mapped[bool | None] = mapped_column(Boolean)
    #: 偏差原因：追高 / 未等到 / 情绪误判 / 其它
    deviation: Mapped[str | None] = mapped_column(String(32))

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    __table_args__ = (
        Index("ix_trade_plan_user_date", "user_id", "plan_date"),
        # 同一用户、同一只票、同一天只留一条；重复保存按更新处理（见 api/plans.py）
        Index("ux_trade_plan_user_code_date", "user_id", "code", "plan_date", unique=True),
    )


class CollectLog(Base):
    """采集日志。"""

    __tablename__ = "collect_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trade_date: Mapped[date | None] = mapped_column(Date)
    task: Mapped[str] = mapped_column(String(32))
    # 实际取值：ok / partial / failed / skipped / empty（注释原来只写了
    # `ok / partial / failed`，与库里实际出现过的值不符，2026-10-10 按实对齐）：
    # - ok      完整成功
    # - partial 跑过但有步骤失败（尾部链路用，见 `scheduler._mark_tail`）——
    #           表示「当天的活跑过了」，`tail_done` 据此**不整条重跑**（可见性优先于自动重跑）
    # - failed  这一步失败（`_step` 捕获异常即记）
    # - skipped 正常跳过（超数据源窗口 / 配额让路 / 依赖缺失）
    # - empty   取到 0 行但不算失败（开盘红当日名单还没发布、DDE 无命中等）
    status: Mapped[str] = mapped_column(String(16))
    rows: Mapped[int | None] = mapped_column(Integer)
    message: Mapped[str | None] = mapped_column(Text)
    cost_seconds: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class IfindUsage(Base):
    """iFinD 调用次数按天累计。

    iFinD 的权益**按 `tools/call` 次数计费**，账号级一个计量周期（约一个月，
    起点见 `Settings.ifind_cycle_start_day`）可用次数随资源包变动（2026-10-19 起
    为 5,452 次）——
    定时采集、形态选股、手工补数全都在花同一个额度。没有这张表，
    「这个周期还剩多少」根本无从回答，配额守卫也无从谈起。

    按 `(日期, server, tool)` 累加而不是记流水：要知道的是「谁在花」，
    不是「每一笔分别是什么时候花的」。
    """

    __tablename__ = "ifind_usage"

    usage_date: Mapped[date] = mapped_column(Date, primary_key=True)
    # stock / index / edb ...（对应 ifind.SERVERS 的键）
    server: Mapped[str] = mapped_column(String(32), primary_key=True)
    tool: Mapped[str] = mapped_column(String(64), primary_key=True)
    calls: Mapped[int] = mapped_column(Integer, default=0)


class StockUniverse(Base):
    """形态选股的股票池（当日快照）。

    不是「全部 A 股」，而是**近 20 日日均成交额达到门槛**的那一批 ——
    日成交额几百万的僵尸票出了形态也没法交易，采它们的日线纯属白花 iFinD 配额。

    每天**整表替换**而不是增量维护：池子的语义就是「今天要采哪些票」，
    留一批已经掉队的行只会让采集去拉无意义的股票。建池失败时保留旧池，
    否则当天会因为池子空掉而完全不采。
    """

    __tablename__ = "stock_universe"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32))
    # 建池时选股接口给的区间日均成交额（元），门槛就是按它过滤的
    avg_amount: Mapped[float | None] = mapped_column(Float)
    total_mv: Mapped[float | None] = mapped_column(Float)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class PatternHit(Base):
    """形态命中的个股（一天一个形态一行）。

    只存**命中**的行：全池 3032 只 × 10 个形态每天落 3 万行，其中绝大多数是
    「没命中」，没有任何查询价值。

    `close / pct_chg / amount` 是命中当日的行情快照，冗余存一份 —— 列表页每行都要
    展示这三项，存下来让接口变成单表读取；而且它们记的是**引擎当时看到的那个值**，
    事后补数覆盖了日线也不会让历史命中记录的展示跟着变。

    `key_levels`（突破价/支撑价）与 `detail`（平台振幅、放量倍数…）用 JSON 存：
    不同形态的字段完全不同，拆成列会得到一张几乎全空的大宽表。它们是给人看的
    解释材料（「凭什么说这只突破了」），不需要被查询。
    """

    __tablename__ = "pattern_hit"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    # 形态 key，对应 services.patterns.PATTERNS 里的标识
    pattern: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32))
    score: Mapped[float] = mapped_column(Float)
    close: Mapped[float | None] = mapped_column(Float)
    pct_chg: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)
    key_levels: Mapped[dict | None] = mapped_column(JSON)
    detail: Mapped[dict | None] = mapped_column(JSON)


class MarginDaily(Base):
    """两融（融资融券）市场日度数据。来源：iFinD EDB（上交所 / 深交所）。

    按交易所分开存（`market` 区分），因为两所的披露时点不同 —— 实测深交所比
    上交所**晚一天**（09-18 那天上所有数、深市还是空），合并成一行会让
    「今天两融增加了多少」在深市数据到达前后给出两个矛盾的答案。

    单位统一成**亿元**（iFinD 原始单位）。存融券**余额**而不是卖出量，
    因为它与融资余额相加才是「两融余额」这个市场最常看的指标。
    """

    __tablename__ = "margin_daily"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    market: Mapped[str] = mapped_column(String(8), primary_key=True)  # sh / sz
    financing_balance: Mapped[float | None] = mapped_column(Float)  # 融资余额
    financing_buy: Mapped[float | None] = mapped_column(Float)  # 融资买入额
    securities_balance: Mapped[float | None] = mapped_column(Float)  # 融券余额


class HsgtDaily(Base):
    """沪深股通成交金额（「北向资金」现在唯一还公布的口径）。

    ⚠️ **只有成交总额，没有净流入。** 2024-08-19 起交易所不再按日披露买入 /
    卖出金额，改为按季公布持股数量，所以「北向净流入」这个指标**在数据源层面
    已经不存在** —— 实测三方印证：akshare 的净买额字段恒为 0、iFinD 的
    「沪股通:当日买入成交金额」截止在 20240816（停披露那天）、而
    「沪股通:当日成交金额」仍在更新。

    所以这里的数字是**买卖合计**，只反映外资活跃度，**不含方向**。

    单位：百万元（iFinD 原始单位）。
    """

    __tablename__ = "hsgt_daily"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    channel: Mapped[str] = mapped_column(String(8), primary_key=True)  # sh / sz
    turnover: Mapped[float | None] = mapped_column(Float)  # 当日成交金额


class EtfShare(Base):
    """ETF 每日份额与行情快照。

    来源（2026-10-18 换源）：**份额**取上交所按日归档 + 深交所当前快照，
    **行情**（收盘价 / 涨跌幅 / 成交额）取通达信盘后包 —— 全部免费，**零 iFinD 配额**。
    两所的数据日期经常差一天，落库日期以深交所快照日期为准（见
    `sources/etf_exchange`）；旧路径（同花顺清单 + iFinD，约 59 次/天）保留为降级用，
    见 `collect_funds._collect_etf_ifind`。

    为什么要存**份额**而不是只看涨跌：份额变化就是真金白银的申赎 ——
    份额涨是净申购（钱进来）、跌是净赎回（钱出去），比「成交额」更能反映
    资金的真实方向（成交额只说明换手活跃）。

    换源记录：原来走 akshare 的东财 ETF 快照（`push2delay`），而那一系从本机与
    云端都连不上（实测 HTTP 000，同域名的 push2ex 正常）—— 该项在云端一直**静默
    失效**，页面上只表现为 ETF 面板空白。2026-09-22 换成 iFinD（见 §8.46）。
    """

    __tablename__ = "etf_share"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(64))
    shares: Mapped[float | None] = mapped_column(Float)  # 最新份额（份）
    close: Mapped[float | None] = mapped_column(Float)
    pct_chg: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)  # 成交额（元）


class EtfCategory(Base):
    """ETF → 行业 / 主题的分类映射。

    分类**不是上游给的字段**，是本地词典从 ETF 名称推出来的
    （见 `services/etf_category.py` —— 没有任何数据源直接提供 ETF 的行业归属）。

    单独一张表而不是塞进 `etf_share`：分类是 ETF 的**属性**，不是某一天的属性。
    词典调整后重跑一次采集，全部历史立刻跟着变；塞进日表就得逐天回填。
    """

    __tablename__ = "etf_category"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(32))


class EtfBar(Base):
    """ETF 日线（通达信盘后包，2026-10-31 加）。零 iFinD 配额。

    **为什么不合并进 `etf_share`**：`etf_flow.usable_days` 用「每天的行数」判断某天
    能不能当基准日。往 `etf_share` 回补 2026-09-21 之前只有行情、没有份额的行，会让
    这些天也被判成「可用日」，净申赎就会拿空份额去配对（见 `services/etf_flow`）。

    `prev_close` 是**交易所口径的前收**，除息与份额折算日已经调整过 —— 2026-10-31
    实测：510100（XD 除息）用 `close / prev_close - 1` 是 +0.43%（拿前一日收盘算是
    −2.69%）、159583（1 拆 2）是 +2.83%（拿前一日收盘算是 −48.58%）。所以 `pct_chg`
    直接存这个比值，价格序列按它复利即可，不会在分红日出现假跌。

    来源按日期整包下载，**历史可回补**（官网保留 ≥ 3 年），与只能当天采的转债不同。
    """

    __tablename__ = "etf_bar"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    #: 6 位代码。沪 5xxxxx / 深 1xxxxx，两所不重号
    code: Mapped[str] = mapped_column(String(16), primary_key=True)

    open: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)
    low: Mapped[float | None] = mapped_column(Float)
    close: Mapped[float | None] = mapped_column(Float)
    #: 交易所前收（除息 / 折算日已调整）
    prev_close: Mapped[float | None] = mapped_column(Float)
    #: 涨跌幅（%）= close / prev_close − 1。序列按它复利，不直接除 close
    pct_chg: Mapped[float | None] = mapped_column(Float)
    #: 成交量（股/份）
    volume: Mapped[int | None] = mapped_column(BigInteger)
    #: 成交额（元）
    amount: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str | None] = mapped_column(String(16))


class EtfBasic(Base):
    """ETF 属性（名称 / 归类 / 是否 T+0），每天 upsert，**不删行**。

    名单口径（2026-10-31 探测结论）：**当天盘后包里名称含「ETF」**为准，再用
    「代码在 `etf_share` 历史里出现过」补一次并集 —— 名称截断的券会漏掉。
    ⚠️ 不能拿今天的名单去过滤历史日：2026 年新上的约 390 只在 2025 年的包里本来就没有。
    """

    __tablename__ = "etf_basic"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(64))
    #: 去掉 XD/UC 前缀、管理人、ETF/基金/联接/LOF 后缀后的名字，同指数去重用它
    norm_name: Mapped[str | None] = mapped_column(String(64))
    #: 跟踪指数：接口已失效（`fund_individual_basic_info_xq` 报 KeyError），本期留空
    track_index: Mapped[str | None] = mapped_column(String(64))
    #: 股票 / QDII / 债券 / 货币 / 商品（来自 `fund_name_em` 的基金类型）
    fund_type: Mapped[str | None] = mapped_column(String(16))
    #: 当日可回转交易（跨境 QDII / 债券 / 货币 / 商品），由 `fund_type` 推出
    t0: Mapped[bool] = mapped_column(Boolean, default=False)
    #: 本地最早一根日线（近似上市日）
    first_bar_date: Mapped[date | None] = mapped_column(Date)
    #: 连续 10 个交易日不在盘后包里就写日期，不删行
    delist_date: Mapped[date | None] = mapped_column(Date)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class LhbInstitution(Base):
    """龙虎榜**机构席位**统计。来源：akshare「机构买卖每日统计」。

    单独一张表而不是并进 `lhb`：那张表记的是个股**总**买卖额（含游资、散户
    席位），这里只算**机构专用席位**，口径与来源都不同（一个 push2ex、
    一个 datacenter），合并会互相污染。机构净买额是「机构在买」最直接的证据。

    ⚠️ 这张表**只有机构汇总**，没有「哪家营业部买了哪只票」——逐股营业部明细
    单独放在 `LhbSeat`（2026-12-08；原先这里记的「接口已下线」经复测不成立，
    akshare 1.18.96 的 `stock_lhb_stock_detail_em` 仍可用）。
    """

    __tablename__ = "lhb_institution"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    # 同一只股票可能因多条上榜原因重复出现（与 `lhb` 表同理），
    # 所以 reason 必须进主键，否则 upsert 会撞 UNIQUE 约束
    reason: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32))
    close: Mapped[float | None] = mapped_column(Float)
    pct_chg: Mapped[float | None] = mapped_column(Float)
    buy_count: Mapped[int | None] = mapped_column(Integer)  # 买方机构数
    sell_count: Mapped[int | None] = mapped_column(Integer)  # 卖方机构数
    buy_amount: Mapped[float | None] = mapped_column(Float)  # 机构买入总额
    sell_amount: Mapped[float | None] = mapped_column(Float)  # 机构卖出总额
    net_amount: Mapped[float | None] = mapped_column(Float)  # 机构买入净额


Index("ix_stock_daily_code", StockDaily.code)
Index("ix_limit_pool_type", LimitPool.trade_date, LimitPool.pool_type)
# 「这只票哪天涨停过」是个股页 / 个股分析的高频查询，条件是 `code == ? AND
# pool_type = 'up'`；主键以 trade_date 打头，用不上（2026-10-21 体检补）
Index("ix_limit_pool_code_date", LimitPool.code, LimitPool.trade_date)
Index("ix_pattern_hit_date", PatternHit.trade_date, PatternHit.pattern, PatternHit.score)
Index("ix_lhb_code", Lhb.code)
# 席位反查：按营业部名取最近 N 天的上榜记录
Index("ix_lhb_seat_name_date", LhbSeat.seat_name, LhbSeat.trade_date)

# 「按 code 取某只票的历史序列」的复合索引（2026-10-10 加）。三张表的主键都是
# `(trade_date, code)` 或含 `trade_date` 打头，按 code 查吃不到主键（会退化成全表
# SCAN）；单列 `ix_stock_daily_code` 也只解决「定位」、解决不了 `ORDER BY trade_date`
#（会多一步 `USE TEMP B-TREE FOR ORDER BY`，`stock_daily` 250 万行时很贵）。
# 复合索引让「按 code 过滤 + 按日期排序」一次走索引。
Index("ix_stock_daily_code_date", StockDaily.code, StockDaily.trade_date)
Index("ix_stock_concept_code_date", StockConcept.code, StockConcept.trade_date)
Index("ix_stock_dde_code_date", StockDde.code, StockDde.trade_date)
# sector_daily 的同款「按 code 取序列」索引（2026-10-11 加）。它的主键是
# (trade_date, sector_code)、**trade_date 打头**，而这张表的高频查询全是
# **sector_code 打头**：板块详情 /series（`sector_code == code AND trade_date <= T
# ORDER BY trade_date DESC`）与板块对比 /compare（`sector_code IN (...) AND
# trade_date BETWEEN`，都在 api/sector.py）—— 前导列对不上，主键帮不了忙，
# 每次打开板块页都是全表扫（表约 11 万行且随历史增长）。复合索引让「按 code
# 过滤 + 按日期排序/取范围」一次走索引；老库由 `db._add_missing_indexes`
# 按索引名自动补建（幂等）。
Index("ix_sector_daily_code_date", SectorDaily.sector_code, SectorDaily.trade_date)
# sector_member 的「板块 → 成分股」索引（2026-10-22 加）。主键是
# (trade_date, sector_code, code)，**trade_date 打头** —— 而成分股面板与
# `api/sector._fallback_members` 查的是 `sector_code == ? [AND trade_date < ?]
# ORDER BY trade_date DESC`，前导列对不上，只能全扫 82 万行（实测 EXPLAIN 是 SCAN）。
# 已有的 ix_sector_member_code_date 解的是反方向（个股 → 板块）。
Index("ix_sector_member_sector_date", SectorMember.sector_code, SectorMember.trade_date)

# 「按用户取做 T 记录」（2026-10-23 体检补）：`trade_t` 只有 (trade_id, trade_date)
# 索引，而 `services.trade_journal.load_enriched/stats` 的过滤条件是 `user_id == ?`，
# EXPLAIN 实测是 `SCAN trade_t`（`/api/journal`、`/api/journal/stats` 每刷新一次就把
# 所有用户的做 T 行扫一遍）。补 user_id 打头的复合索引。
Index("ix_trade_t_user_date", TradeT.user_id, TradeT.trade_date)
# 「按池类型取全历史」：`WHERE pool_type = 'up'` 这类查询吃不到以 trade_date 打头的
# `ix_limit_pool_type`。相似日功能已下线（2026-10-24），索引**保留** —— 它让「某个池
# 的全部历史」不用扫全表，代价只是写入时多维护一棵树。
Index("ix_limit_pool_pooltype_date", LimitPool.pool_type, LimitPool.trade_date)
# 「按指数代码取历史收盘」：`index_daily` 主键是 (trade_date, code)，按 code 查历史
# （如取某指数的收盘序列）吃不到主键，实测是 `SCAN index_daily`。
Index("ix_index_daily_code_date", IndexDaily.code, IndexDaily.trade_date)


# `samples` 每帧的下标。**写端（`jobs/collect_auction`）与读端（`api/auction`）共用这一份**，
# 免得两头各写一遍数字、改一处忘一处。⚠️ 老行只有前 3 个，读端一律**越界当 None**。
SAMPLE_TIME = 0
SAMPLE_PRICE = 1
SAMPLE_AMOUNT = 2  # 当日累计成交额（元）
SAMPLE_COMMITTEE = 3  # 委差（股）：委买总量 − 委卖总量
SAMPLE_BID1_PRICE = 4  # 买一价
SAMPLE_BID1_VOLUME = 5  # 买一量（股）
SAMPLE_ASK1_PRICE = 6  # 卖一价
SAMPLE_ASK1_VOLUME = 7  # 卖一量（股）


class AuctionSnapshot(Base):
    """集合竞价快照（每交易日一只票一行，含逐分钟采样）。

    来源：**腾讯批量行情**（`sources/tencent.fetch_spot`），不是 iFinD（零配额）。

    为什么要逐分钟存：集合竞价的**过程**本身就是信息 —— 9:20 撤单截止前后的**价格**跳变、
    最后 1 分钟的急涌，都只能从时间序列里看出来（页面上的「波动率」就靠它）。
    ⚠️ 但**成交额这一路没有过程**：腾讯在 9:25 结算前不给累计成交额（实测 0915–0925 每帧
    都是 0，只有 0926 才有值），所以任何「分段成交额 / 逐分钟量能」都做不出来 ——
    页面原先那条「竞价量能走势」曲线就是这么撤掉的（2026-10-13）。

    - 上面那几列是 **9:25 竞价结果**（最后一帧），主表用
    - `samples` 存逐分钟 `[[HHMM, 价, 累计成交额(元), 委差, 买一价, 买一量, 卖一价, 卖一量], …]`
      （下标见模块顶部的 `SAMPLE_*`），供波动率 / 未匹配量差 / 撤单 / 封成比。
      ⚠️ 后 5 列是 2026-10-12 才加的，**老行只有前 3 个** —— 读端按固定下标取、越界当 None。
    - `consecutive`（几板）不在这里，读接口按**昨日**涨停池现算（9:25 时当天的池还没有）

    ⚠️ 竞价时段 `price` 是**虚拟开盘参考价**、`amount` 是**虚拟匹配额**，9:25 才结算成
    真实成交价/额；`open`（今开）9:25 之前为空。
    """

    __tablename__ = "auction_snapshot"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32))
    # --- 9:25 竞价结果 ---
    price: Mapped[float | None] = mapped_column(Float)  # 竞价成交价（= 当日开盘价）
    pre_close: Mapped[float | None] = mapped_column(Float)
    pct_chg: Mapped[float | None] = mapped_column(Float)  # 竞价涨幅（%）
    open: Mapped[float | None] = mapped_column(Float)  # 今开
    amount: Mapped[float | None] = mapped_column(Float)  # 竞价成交额（元）
    volume: Mapped[float | None] = mapped_column(Float)  # 竞价成交量（股）
    turnover: Mapped[float | None] = mapped_column(Float)  # 竞价换手率（%）
    volume_ratio: Mapped[float | None] = mapped_column(Float)  # 竞价量比
    float_mv: Mapped[float | None] = mapped_column(Float)  # 流通市值（元）
    total_mv: Mapped[float | None] = mapped_column(Float)  # 总市值（元）
    limit_up: Mapped[float | None] = mapped_column(Float)
    limit_down: Mapped[float | None] = mapped_column(Float)
    # **开盘后（9:31 那一帧）的现价**。「开盘后涨幅」= 它 ÷ 昨收 − 1 —— 用来判断
    # 高开之后是**站住了还是被砸**（A 股开盘价 = 竞价成交价，所以「开盘涨幅」与「竞价涨幅」
    # 恒等、没用；有信息量的是开盘**之后**这一档）。
    # ⚠️ 由 9:31 的补采帧单独写入（那一帧**不碰**竞价结果列），所以它是**逐步**才有的：
    # 该帧上线之前的日子为空。
    post_open_price: Mapped[float | None] = mapped_column(Float)
    # 逐分钟：[[HHMM, price, amount], …]（amount 为当日累计成交额，元）
    samples: Mapped[list | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class FuturesPosition(Base):
    """股指期货前 20 席位的净空持仓（中金所每日持仓排名，2026-10-19 加）。

    来源：`akshare.get_cffex_rank_table`（中金所官网），**零 iFinD 配额**。
    中金所约收盘后 16:00 发布，所以采集挂在 17:30 那一趟（`run_late`）。

    **口径**（与第三方截图逐项对数验证过）：

    - 每个品种当天有多个合约（当月 / 下月 / 当季 / 下季），逐合约取 `rank == 999`
      那一行 —— 它是中金所**直接给出的前 20 名合计**。⚠️ 不要自己把 rank 1~20
      求和：返回值里那条合计行也在 DataFrame 里，再加一遍数值正好翻倍。
    - `top_net_short` = 前 20 持卖单量 − 前 20 持买单量，正数 = 净空。
    - `top_change` = 同一行的当日变化：正 = 加空，负 = 减空。
    - `citic_*` 同口径，但只取席位「中信期货(代客)」那一行（多空两个榜分别取，
      同一行的多头榜与空头榜不是同一家）。
    - 四个合约按品种加总后落一行，单位：手。
    """

    __tablename__ = "futures_position"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    variety: Mapped[str] = mapped_column(String(4), primary_key=True)  # IF/IC/IH/IM
    top_net_short: Mapped[int | None] = mapped_column(Integer)  # 前20净空
    top_change: Mapped[int | None] = mapped_column(Integer)  # 前20当日变化
    citic_net_short: Mapped[int | None] = mapped_column(Integer)  # 中信净空
    citic_change: Mapped[int | None] = mapped_column(Integer)  # 中信当日变化


class CbBasic(Base):
    """可转债的**静态条款**（2026-10-30 加）。每天整表 upsert，**不删行**。

    为什么单独一张表：转股价 / 评级 / 规模 / 票息这些是转债的**属性**，不是某一天的
    属性。词典（条款）改了重跑一次采集，全部历史立刻跟着变；塞进日表就得逐天回填。

    来源与实测（2026-10-30 在线上服务器跑的探测）：

    - 名称 / 正股 / 评级 / 发行规模 / 上市日 / 转股价 / 溢价率：东财 `bond_zh_cov`
      （一次调用给全市场，约 1000 行，其中未上市的占大头）；
    - 票息原文 / 到期赎回价 / 到期日 / 转股起始日 / 强赎触发价：东财
      `bond_zh_cov_info(symbol, "基本信息")`，**一券一次调用**，所以只在首次见到这只券时
      补一次（见 `scripts/fill_cb_terms.py`），不进每日采集。

    ⚠️ **代码格式**：站内 `stock_daily.code` / `stock_basic.code` 都是**不带后缀**的 6 位
    （实测线上库：`000001`），所以转债代码也统一成 `113042` 这种，**不加 `.SH`**。
    原始指令里写的「113xxx.SH（与 stock_daily.code 同口径）」前提有误，以实测为准。
    """

    __tablename__ = "cb_basic"

    bond_code: Mapped[str] = mapped_column(String(16), primary_key=True)
    bond_name: Mapped[str | None] = mapped_column(String(32))
    stock_code: Mapped[str | None] = mapped_column(String(16))
    #: 正股名称。**判断 ST 用**（名字带 ST / *ST / 退）
    stock_name: Mapped[str | None] = mapped_column(String(32))

    list_date: Mapped[date | None] = mapped_column(Date)
    maturity_date: Mapped[date | None] = mapped_column(Date)
    #: 转股起始日。晚于今天 = 还没进转股期
    convert_start_date: Mapped[date | None] = mapped_column(Date)

    #: 发行规模（亿元）
    issue_size: Mapped[float | None] = mapped_column(Float)
    rating: Mapped[str | None] = mapped_column(String(16))
    #: 到期赎回价（含最后一期利息），YTM 的终值用
    maturity_call_price: Mapped[float | None] = mapped_column(Float)
    #: 利率说明原文（如「第一年0.30%、第二年0.80%…」），YTM 解析用
    coupon_text: Mapped[str | None] = mapped_column(Text)

    #: 条款触发比例（%），默认按常见条款 130 / 70 / 85；能从条款原文解析出来就覆盖
    redeem_trigger_pct: Mapped[float | None] = mapped_column(Float)
    resale_trigger_pct: Mapped[float | None] = mapped_column(Float)
    revise_trigger_pct: Mapped[float | None] = mapped_column(Float)

    #: 到期 / 强赎完成 / 摘牌的日期。**写日期，不删行** —— 删了回测就有幸存者偏差
    delist_date: Mapped[date | None] = mapped_column(Date)
    #: 上一次尝试补条款的日期（不管成功与否）。用来把「永远补不上」的券排到一周之后，
    #: 否则每天的前 N 只永远被它们占着，新券永远轮不到（2026-10-30 复查 P1-2）
    terms_tried_at: Mapped[date | None] = mapped_column(Date)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class CbDaily(Base):
    """可转债**当日快照**（2026-10-30 加）。零 iFinD 配额。

    来源（2026-10-30 实测，线上服务器）：

    - **行情**：新浪 `bond_zh_hs_cov_spot` —— 现价 / 涨跌幅 / 最高最低 / 成交额。
      东财的比价表 `bond_cov_comparison` **两条链路都连不上**（`RemoteDisconnected`），
      所以不用它；
    - **条款与估值**：东财 `bond_zh_cov` —— 正股、转股价、转股价值、转股溢价率、
      发行规模、评级、上市日；
    - **剩余规模 / 强赎状态**：集思录 `bond_cb_redeem_jsl` —— 免费、不带 cookie 就有
      300 多行（实测 318 行），其中**剩余规模齐全**。缺的按「未知」处理，
      **不拿发行规模冒充**（两个数差的就是「还剩多少没转股」）。

    ⚠️ **只能当天采，不能回补**：三个来源都只有实时快照，没有按日的历史接口
    （`bond_zh_cov_value_analysis` 在 akshare 1.18.96 上直接 `Length mismatch` 报错）。
    所以采集器拒绝非今天的日期 —— 拿今天的行情写进昨天的日期，比缺一天严重得多。
    """

    __tablename__ = "cb_daily"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    bond_code: Mapped[str] = mapped_column(String(16), primary_key=True)

    # ---- 行情（新浪）----
    close: Mapped[float | None] = mapped_column(Float)
    prev_close: Mapped[float | None] = mapped_column(Float)
    pct_chg: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)
    low: Mapped[float | None] = mapped_column(Float)
    #: 成交额（元）
    amount: Mapped[float | None] = mapped_column(Float)
    #: 当日振幅（%）= (最高 − 最低) ÷ 昨收 × 100
    amplitude: Mapped[float | None] = mapped_column(Float)
    #: 换手率（%）= 成交额 ÷ 剩余规模 × 100，只在剩余规模已知时才给
    turnover: Mapped[float | None] = mapped_column(Float)

    # ---- 正股 ----
    stock_close: Mapped[float | None] = mapped_column(Float)
    stock_pct_chg: Mapped[float | None] = mapped_column(Float)

    # ---- 转债估值（东财）----
    #: 当天生效的转股价
    conv_price: Mapped[float | None] = mapped_column(Float)
    #: 转股价值 = 100 ÷ 转股价 × 正股价
    conv_value: Mapped[float | None] = mapped_column(Float)
    #: 转股溢价率（%）。**统一用 % 数值**（2.5 表示 2.5%），不再混小数
    premium_pct: Mapped[float | None] = mapped_column(Float)
    #: 到期 YTM（%），由 `services.convertible.ytm` 用票息 + 到期赎回价二分求得；
    #: 票息没补齐（`cb_basic.coupon_text` 为空）时为 None，**不拿 0 顶**
    ytm_pct: Mapped[float | None] = mapped_column(Float)

    # ---- 剩余 / 强赎（集思录）----
    #: 剩余规模（亿元）。集思录没这条记录时为 None
    remain_size: Mapped[float | None] = mapped_column(Float)
    #: 原样保留集思录的说法：已公告强赎 / 公告要强赎 / 公告不强赎 / 已满足强赎条件 / 空。
    #: ⚠️ 「已满足强赎条件」**不等于**已公告强赎 —— 公司还没表态，很多后来会公告不强赎，
    #: 所以不能按「强赎风险」剔除（2026-10-30 复查 P1-1）
    redeem_status: Mapped[str | None] = mapped_column(String(32))
    #: 集思录「强赎天计数」里的已满足天数（如 `12/15 | 30` 取 12）。它是**从条款生效起算的
    #: 完整计数**，比我们自算的近 30 日窗口可靠 —— 本地 10-30 才开始有数据，自算要等到
    #: 12 月中旬才凑满窗口（复查 P1-4）
    redeem_days: Mapped[int | None] = mapped_column(Integer)
    #: 同一串计数里的「触发所需天数」（通常 15）。标签的分母要用它，
    #: 写成 30 会让人以为「12/30 还差很远」—— 其实 12/15 就差 3 天
    redeem_days_required: Mapped[int | None] = mapped_column(Integer)
    #: 最后交易日（强赎完成日通常等同于最后转股日）
    last_trade_date: Mapped[date | None] = mapped_column(Date)

    source: Mapped[str | None] = mapped_column(String(32))


class AnalysisSnapshot(Base):
    """查票分析的结论快照（FEAT-ANALYSIS-SNAPSHOT，2026-10-31）。**按用户隔离**。

    存两份东西，各有用途，别只留一份：
    - `summary`：一行能读的结论文本，列表页直接展示，不用反序列化 JSON；
    - `payload`：当时 `/api/analysis/lookup` 的完整返回（阶段、收盘、行业…），
      点开时原样复原结论卡。

    为什么不复用 `pattern_hit` 或重新查一遍：结论依赖**当时**的日线与模板判据，
    几个月后重查得到的是新结论 —— 快照的意义就是「我当时看到的是什么」。
    """

    __tablename__ = "analysis_snapshot"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"), index=True)
    code: Mapped[str] = mapped_column(String(16), index=True)
    name: Mapped[str | None] = mapped_column(String(32))
    #: 列表展示用的一句话结论
    summary: Mapped[str] = mapped_column(Text)
    #: 当时分析接口的完整返回（恢复结论卡用）
    payload: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
