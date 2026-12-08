"""API 响应模型。"""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --------------------------------------------------------------------- 指数


class IndexQuote(ApiModel):
    code: str
    name: str | None
    close: float | None
    pct_chg: float | None
    amount: float | None
    up_count: int | None
    down_count: int | None
    # limit_up_count / limit_down_count 已删（2026-10-11）：那是 iFinD 高频接口
    # 透传的涨停家数口径（实测仅上证有值，services/sentiment 自己都判它「严重
    # 低估」不可用），与情绪区的东财涨停池口径并存、却从未被前端消费 —— 留着
    # 只会哪天被误当成「涨停家数」用。库里的列保留（采集顺带写入，零额外配额）。
    # --- 以下由本地算法补上（`services/index_tech.py`，不落库）---
    ma5: float | None = None
    ma20: float | None = None
    above_ma5: bool | None = None
    above_ma20: bool | None = None
    # 今日成交额 / 前 5 日均额。>1.1 放量、<0.9 缩量
    vol_ratio: float | None = None
    # 量价配合标签：放量上涨 / 缩量下跌 / 平量横盘 …
    vol_price: str | None = None


# --------------------------------------------------------------------- 情绪


class SentimentOut(ApiModel):
    trade_date: date
    limit_up_count: int | None
    limit_down_count: int | None
    broken_count: int | None
    seal_rate: float | None
    broken_rate: float | None
    max_consecutive: int | None
    up_count: int | None
    down_count: int | None
    # 全市场口径的涨跌超 5% 家数（只有当日值）
    up5_count: int | None
    down5_count: int | None
    total_amount: float | None
    yesterday_limit_today_avg: float | None


class SentimentNextDayPoint(BaseModel):
    """D 日情绪 + D 日样本集合 + D+1 表现（S1-B）。

    `data_quality_status`：VERIFIED / PARTIAL / PENDING / UNVERIFIED / EMPTY。
    PENDING（D+1 行情未到齐）时 `avg_pct` / `up_ratio` / `limit_up_again_ratio`
    一律为 null —— 不按 0% 计入。
    """

    sample_date: date
    outcome_date: date | None
    group: str
    sentiment_value: float | None
    #: D 日情绪原始值（便于前端在 tooltip 里写清口径）
    limit_up_count: int | None
    broken_rate: float | None
    max_consecutive: int | None
    up_count: int | None
    down_count: int | None
    advance_ratio: float | None
    sample_count: int
    valid_count: int
    missing_count: int
    avg_pct: float | None
    median_pct: float | None
    outcome_up_count: int
    outcome_down_count: int
    outcome_flat_count: int
    up_ratio: float | None
    #: D+1 再次涨停数（D+1 涨停池不可信时为 null）
    limit_up_again_count: int | None
    limit_up_again_ratio: float | None
    not_limit_up_count: int | None
    #: D+1 涨停池不可信、无法判断是否再次涨停的样本数
    unverifiable_count: int
    avg_open_pct: float | None
    avg_close_vs_open: float | None
    data_quality_status: str
    data_quality_reasons: list[str] = []
    data_as_of: date | None


class SentimentNextDayBand(BaseModel):
    """一个情绪档位下的 D+1 汇总（固定、版本化阈值，不按结果反向优化）。"""

    label: str
    lower: float | None
    upper: float | None
    day_count: int
    stat_day_count: int
    sample_count: int
    valid_count: int
    #: 逐券 pooled 均值：每个证券-交易日一个观测（S2 起 `avg_pct` 同此口径）
    security_weighted_avg_pct: float | None
    #: 交易日等权均值：S1 旧口径，保留用于对照
    day_equal_weight_avg_pct: float | None
    avg_pct: float | None
    #: 全部有效观测（证券-交易日）的中位数，不是「每日中位数的中位数」
    median_pct: float | None
    up_ratio: float | None
    limit_up_again_ratio: float | None


class SentimentNextDaySummary(BaseModel):
    """总体统计（只聚合有有效行情的日期；PENDING 日不计入样本）。

    `avg_pct` / `security_weighted_avg_pct` 为逐券 pooled 口径，
    `day_equal_weight_avg_pct` 为交易日等权（旧口径）；两者可能明显不同。
    """

    day_count: int
    stat_day_count: int
    sample_count: int
    valid_count: int
    missing_count: int
    security_weighted_avg_pct: float | None
    day_equal_weight_avg_pct: float | None
    avg_pct: float | None
    median_pct: float | None
    up_count: int
    down_count: int
    flat_count: int
    up_ratio: float | None
    limit_up_again_count: int | None
    limit_up_again_ratio: float | None
    not_limit_up_count: int | None
    unverifiable_count: int
    avg_open_pct: float | None
    avg_close_vs_open: float | None


class SentimentNextDayQuality(BaseModel):
    status_counts: dict[str, int]
    pending_days: list[str]
    unverified_days: list[str]
    #: D 日所选情绪指标缺失的日期：保留逐券统计，但不放进任何情绪档位
    metric_missing_days: list[str] = []
    group_note: str


class SentimentNextDayThreshold(BaseModel):
    label: str
    lower: float | None
    upper: float | None


class SentimentNextDayOut(BaseModel):
    """情绪环境 × 次日表现。"""

    group: str
    group_label: str
    metric: str
    metric_label: str
    days: int
    #: 情绪分档的固定版本（改动档位必须升版本）
    threshold_version: str
    #: 多日聚合口径版本；v2 起 `avg_pct` 为逐券 pooled
    aggregation_version: str
    thresholds: list[SentimentNextDayThreshold]
    #: 本地日线的最后日期：晚于它的 D+1 一律 PENDING
    data_as_of: date | None
    dates: list[date]
    series: list[SentimentNextDayPoint]
    summary: SentimentNextDaySummary
    bands: list[SentimentNextDayBand]
    quality: SentimentNextDayQuality
    notes: list[str]


class DivergenceOut(BaseModel):
    """指数与个股广度是否背离（当日）。

    `level` 供前端上色：`weight_pull`（权重拉抬）/ `theme_active`（题材活跃）/
    `aligned`（同向）。判据与阈值写在 `services/index_tech.py` 里，
    `detail` 把依据数字（指数涨跌幅、涨跌家数）带出来，结论不自成黑盒。
    """

    level: str
    title: str
    detail: str


class TurnoverSeries(BaseModel):
    """两市成交额的近期序列，只给复盘页的柱状图用。

    不复用 `SentimentOut` 列表：这里要的是「**截至所选交易日**」的那一段
    （翻到历史日期时不能把之后的日子也画出来），且只要图表用得上的三个数组。
    """

    dates: list[date]
    # 上证指数 + 深证成指 成交额（元）。**缺数的日子必须是 null**，
    # 不能补 0 —— 图上留空隙与「当天真的没成交」是两件事
    amounts: list[float | None]
    # 当日**上证指数**涨跌幅，只用来给柱子定红绿（红=涨、绿=跌），与 amounts 等长。
    # 注意它跟成交额自己涨跌无关：这是 K 线副图的老惯例，让柱子同时说「量价配合」
    pct_chg: list[float | None]


# ------------------------------------------------------------- 恐惧贪婪指数
#
# 口径与算法见 `services/fear_greed.py`：六项原始指标各自按**滚动 250 个交易日
# 分位**折算成 0-100，再等权平均；越高越贪婪。原始值存在 `fear_greed_daily`
# 表里，分数是读取时现算的 —— 所以改窗口或改分档不必回补数据。


class FearGreedBand(BaseModel):
    """一个档位的区间与名称。`key` 给前端映射配色，中文名给图例。"""

    key: str
    label: str
    lower: float
    upper: float


class FearGreedSub(BaseModel):
    """一项子指标：原始值 + 它在滚动窗口里的分位分。"""

    key: str
    label: str
    value: float | None
    score: float | None
    # 值的单位（`%` / `倍` / 空串），前端拼在数字后面
    unit: str
    # 一句话口径说明，给 tooltip 用
    hint: str
    # 这一项沿用更早某天的数据时给那个日期（目前只有两融：T+1 才披露，当天常缺）。
    # None 表示就是当日值；前端据此在数值旁标「沿用 10-29」。
    carried: date | None = None


class FearGreedLatest(BaseModel):
    """最新一天的读数 + 六项明细。`change` 是较上一个**有效**分数的变化量。"""

    trade_date: date
    score: float | None
    level: str | None
    change: float | None
    subs: list[FearGreedSub]


class FearGreedBrief(BaseModel):
    """首页用的一小块读数：读数 + 五档色带（不展开六项明细）。

    色带的阈值一并带上（而不是让前端另写一份 25/45/55/75）：分档口径只有后端
    一处，首页与情绪周期页画的色带、指针位置因此严格一致。
    """

    trade_date: date
    score: float | None
    level: str | None
    change: float | None
    bands: list[FearGreedBand]


class FearGreedBenchmark(BaseModel):
    """叠在恐贪曲线上做对照的基准指数收盘点位。

    `close` 与 `FearGreedOut.dates` **严格等长**（缺日留 null），前端才能直接按序号对齐
    两条线 —— 让前端按日期 join 的话，两边取数窗口差一天就会整体错位。
    """

    code: str
    name: str
    close: list[float | None]


class FearGreedOut(BaseModel):
    """恐贪指数序列（0-100，越高越贪婪），喂折线图。

    `scores` 与 `dates` 严格等长，算不出来的日子是 null（图上留空隙，而不是画成 0 —
    — 0 是「极度恐慌」，那是截然不同的结论）。

    `bands` 是分档阈值（后端是唯一出处），前端据此画五档色带与分档横线。
    六项明细只给最新一天：`days` 天内每天都带六个分项会让响应体从几 KB 涨到几百 KB，
    而中间那些天的分项页面上并不展示。
    """

    dates: list[date]
    scores: list[float | None]
    bands: list[FearGreedBand]
    # 分位窗口（交易日），口径说明里要写出来
    window: int
    # 表内总天数：说明这个读数背后有多少历史，也是「数据够不够用」的判据
    coverage: int
    latest: FearGreedLatest | None
    # 叠加对照的基准指数（上证指数）收盘点位。库里该区间没有指数数据时为 null
    benchmark: FearGreedBenchmark | None = None


# ----------------------------------------------------------- 市场宽度温度计
#
# 原始值由 `jobs/collect_breadth.py` 落库（`breadth_daily` 表），读取侧不做二次
# 加工 —— 与恐贪「原始值落库」同一个约定，但这里读的就是原始值本身。


class BreadthLatest(BaseModel):
    """最新一天的市场宽度读数（页面顶部的 chips）。"""

    trade_date: date
    above_ma20: float | None
    above_ma60: float | None
    above_ma250: float | None
    high60: int | None
    low60: int | None
    high250: int | None
    low250: int | None
    universe_count: int | None


class BreadthOut(BaseModel):
    """市场宽度温度计序列：站上 MA20/60/250 的占比 + 创 60/250 日新高新低家数。

    各数组与 `dates` **严格等长**，缺数的日子是 null：
    - `above_ma250` 在站内 K 线历史还不够 250 个交易日时**整列为 null**（不满 N 根
      K 线的票不进分母，见 `jobs/collect_breadth.py` 的口径说明）；
    - 新高新低是**家数**（整数），不是占比。
    """

    dates: list[date]
    above_ma20: list[float | None]
    above_ma60: list[float | None]
    above_ma250: list[float | None]
    high60: list[int | None]
    low60: list[int | None]
    high250: list[int | None]
    low250: list[int | None]
    # 表内总天数：说明这条曲线背后有多少历史
    coverage: int
    latest: BreadthLatest | None


# ------------------------------------------------------------- 短线接力温度
#
# 评分算法与分档见 `services/relay_temp.py`：六项打板生态指标各自按**固定阈值**
# 折算成 0-100 再等权平均（不用滚动分位 —— 打板数据积累历史短，且这些量天然
# 有刻度）。不建表，序列在 API 读取时现算。


class RelayTempBand(BaseModel):
    """一个档位的区间与名称（与 `FearGreedBand` 同构，前端复用配色映射）。"""

    key: str
    label: str
    lower: float
    upper: float


class RelayTempSub(BaseModel):
    """一项子指标：原始值 + 它按固定阈值折算的 0-100 分。"""

    key: str
    label: str
    value: float | None
    score: float | None
    unit: str
    hint: str


class RelayTempLatest(BaseModel):
    """最新一天的读数 + 六项明细。"""

    trade_date: date
    score: float | None
    level: str | None
    change: float | None
    subs: list[RelayTempSub]


class RelayTempOut(BaseModel):
    """短线接力温度序列（0-100，越高越热），喂折线图。

    `scores` 与 `dates` 严格等长，有效子指标不足的日子是 null（图上留空隙）。
    没有 `window`：固定阈值映射，不看历史分位，也就无所谓窗口。
    """

    dates: list[date]
    scores: list[float | None]
    bands: list[RelayTempBand]
    coverage: int
    latest: RelayTempLatest | None


# ------------------------------------------------------------- 期指年化基差
#
# 原始值由 `jobs/collect_futures_basis.py` 落库（`futures_basis_daily` 表，
# 一行 = 一天 × 一个品种），读取侧不做二次加工。


class FuturesBasisLatest(BaseModel):
    """最新一天一个品种的基差读数（页面顶部的 chips）。"""

    trade_date: date
    code: str
    name: str | None
    # (期货 − 现货) / 现货 × 100（%）。负值 = 贴水（对冲压力）
    basis_pct: float | None
    # 年化基差（%）：basis × 365 / 距交割日天数
    annual_pct: float | None
    days_to_expiry: int | None


class FuturesBasisSeries(BaseModel):
    """一个品种的年化 / 原始基差序列。各数组与 `FuturesBasisOut.dates` 严格等长，
    缺数的日子是 null（期现有一侧缺价的交易日整天没采到，图上断线、不补 0）。"""

    code: str
    name: str | None
    annual_pct: list[float | None]
    basis_pct: list[float | None]


class FuturesBasisOut(BaseModel):
    """期指年化基差序列：IF / IH / IC / IM 四品种各一条年化线。"""

    dates: list[date]
    series: list[FuturesBasisSeries]
    # 表内总天数（按 trade_date 去重）：说明曲线背后有多少历史
    coverage: int
    latest: list[FuturesBasisLatest]


# ------------------------------------------------------------------ 中国波指 QVIX
#
# 原始值由 `jobs/collect_qvix.py` 落库（`volatility_daily` 表）。**不是交易所官方
# iVX**（那条 2018 年停更）—— 数据由期权论坛按方差互换思路合成，站内只落库与读取。


class VolatilityLatest(BaseModel):
    """最新一天一个品种的波动率读数（页面顶部的 chips）。"""

    trade_date: date
    code: str
    name: str | None
    # QVIX 收盘 = 隐含波动率（百分数，17.95 表示 17.95%）
    close: float | None
    # 较前一交易日的涨跌幅（%）—— 波动率自己的跳变幅度本身就是信息
    chg: float | None
    # 在滚动 window 个交易日里的分位（0-100）
    percentile: float | None


class VolatilitySeries(BaseModel):
    """一个品种的 QVIX 序列。数组与 `VolatilityOut.dates` 严格等长。"""

    code: str
    name: str | None
    close: list[float | None]


class VolatilityOut(BaseModel):
    """中国波指（QVIX）序列：50ETF / 300ETF 各一条隐含波动率线。

    ⚠️ 数据由期权论坛合成，加权方案不在站内（见 `jobs/collect_qvix.py` 的取舍说明）。
    """

    dates: list[date]
    series: list[VolatilitySeries]
    # 分位窗口（交易日）
    window: int
    # 表内总天数（按 trade_date 去重）
    coverage: int
    latest: list[VolatilityLatest]
    # 上证指数收盘点位（与 dates 等长），叠图看「指数跌 → 波动率升」的反向关系
    benchmark: FearGreedBenchmark | None


# --------------------------------------------------------------------- ERP
#
# 原始值由 `jobs/collect_erp.py` 落库（`erp_daily` 表）；历史分位读取时现算，
# 复用恐贪的滚动 250 交易日中位秩分位（`services/fear_greed.percentile_score`）。


class ErpLatest(BaseModel):
    """最新一天的 ERP 读数（页面顶部的 chips）。"""

    trade_date: date
    erp: float | None
    # 滚动 250 交易日分位（0-100）。ERP 越高 = 股票相对债券越便宜
    percentile: float | None
    pe_ttm: float | None
    bond_yield: float | None


class ErpOut(BaseModel):
    """ERP 股债性价比序列：ERP（百分点）+ 它的滚动分位 + PE-TTM + 10Y 国债。

    各数组与 `dates` 严格等长；PE 或国债缺一项的交易日整天没落库，
    所以数组里没有半行 null 的日子（日期本身缺）。
    """

    dates: list[date]
    erp: list[float | None]
    percentile: list[float | None]
    pe_ttm: list[float | None]
    bond_yield: list[float | None]
    # 分位窗口（交易日），口径说明里要写出来
    window: int
    # 表内总天数：说明这条曲线背后有多少历史
    coverage: int
    latest: ErpLatest | None


# ---------------------------------------------------------- NH-NL 新高新低扩散
#
# 原始值（创 60/250 日收盘新高新低家数）读 `breadth_daily`（宽度温度计采集 job
# 落库的那张表），diff 与累计净值在 API 读取时现算（见 `services/nhnl.py`），不建新表。


class NhNlLatest(BaseModel):
    """最新一天的高新低读数（页面顶部的 chips）。"""

    trade_date: date
    high60: int | None
    low60: int | None
    # 新高 − 新低。任一侧缺数为 null（不补 0：0 是「打平」，是真实结论）
    diff60: int | None
    high250: int | None
    low250: int | None
    diff250: int | None


class NhNlOut(BaseModel):
    """NH-NL 新高新低扩散序列：每日差值 + 差值的累计净值（类 AD 线）。

    各数组与 `dates` 严格等长；250 日口径在站内 K 线历史还不够 250 个交易日时
    **整列为 null**（与宽度温度计同口径），图上断线展示。`benchmark` 是上证指数
    收盘点位（与 `dates` 等长），叠在净值线上看顶底背离。
    """

    dates: list[date]
    diff60: list[int | None]
    diff250: list[int | None]
    # diff 的逐日累计（从 0 起）；diff 缺数的日子为 null，累加器保持不动
    cum60: list[float | None]
    cum250: list[float | None]
    # 表内总天数：说明这条曲线背后有多少历史
    coverage: int
    latest: NhNlLatest | None
    benchmark: FearGreedBenchmark | None


# ---------------------------------------------------------------- 量能潮 OBV
#
# 原始值是基准指数（上证指数，与恐贪基准同源）的日线涨跌幅与成交额，读
# `index_daily`，OBV 与成交额分位在 API 读取时现算（见 `services/obv.py`），不建新表。


class ObvLatest(BaseModel):
    """最新一天的量能潮读数（页面顶部的 chips）。"""

    trade_date: date
    # 当日成交额（元）
    amount: float | None
    # 当日 OBV 变动额（元，带正负；平盘为 0）
    obv_change: float | None
    # OBV 累计净额（元，从 0 起累加）
    obv: float | None
    # 成交额在滚动 250 个交易日里的分位（0-100）
    percentile: float | None


class ObvOut(BaseModel):
    """量能潮 OBV 序列：累计净额 + 成交额 + 成交额的滚动 250 日分位。

    各数组与 `dates` 严格等长；成交额缺失的日子 `obv` 为 null（图上断线、
    不补 0），分位历史不足（窗口内有效值 < 20）的日子 `percentile` 为 null。
    """

    dates: list[date]
    obv: list[float | None]
    # 当日变动额（元，带正负；平盘为 0，成交额缺失为 null）
    obv_change: list[float | None]
    amount: list[float | None]
    percentile: list[float | None]
    # 分位窗口（交易日），口径说明里要写出来
    window: int
    # 表内总天数：说明这条曲线背后有多少历史
    coverage: int
    latest: ObvLatest | None


# ---------------------------------------------------------------- ETF 净申赎
#
# 原始值是 `etf_share` 的逐日份额与收盘价；净申赎 = Σ(份额变化 × 当日收盘价)，
# 读取时现算（见 `services/etf_flow.py`），不建新表。
# **金额单位一律是元**（与 `api/funds` 的约定一致，前端负责换算成亿）。
class EtfFlowLatest(BaseModel):
    """最近一个可算日的净申赎读数（页面顶部的 chips）。"""

    trade_date: date
    # 当日净申赎（元，带正负；净赎回为负）
    net: float | None
    # 这笔净额跨了几个交易日：正常相邻两天为 1；> 1 说明中间有覆盖不足的日子
    # （跨境/QDII 的滞后快照日），净额是「自上一个覆盖达标日以来」的累计
    span: int | None
    # 窗口内逐日净申赎的累计（元，从窗口首日起算）
    cumulative: float | None
    # 近 N 个有数的交易日累计净申赎（元），任一天缺数则为 null
    sum5: float | None
    sum20: float | None


class EtfFlowOut(BaseModel):
    """ETF 净申赎序列：单日净额 + 窗口内累计 + 基准指数。

    各数组与 `dates` 严格等长。**日期按交易日历铺，净额只在两个「覆盖达标」的
    交易日之间算**（达标 = 在日历里且快照不少于 `min_rows` 只）—— 覆盖不足的日子
    整点留 null（图上断线、不补 0：断口是缺数据，0 是「一分钱没进」）。
    """

    dates: list[date]
    # 单日净申赎（元，带正负）
    net: list[float | None]
    # 每一天的净额所跨越的交易日数（1 = 相邻两天）
    span: list[int | None]
    # 窗口内逐日累计（元，从 0 起；缺数的日子为 null，累加器保持不动）
    cumulative: list[float | None]
    # 「覆盖达标」的行数下限，口径说明里要写出来
    min_rows: int
    # 表内覆盖达标的交易日数（不是窗口长度）
    coverage: int
    latest: EtfFlowLatest | None
    benchmark: FearGreedBenchmark | None


# ---- 两融杠杆温度


class MarginTempLatest(BaseModel):
    """两融杠杆温度的最新一天读数。金额单位统一为**亿元**（原始口径，接口层不换算）。"""

    trade_date: date
    # 沪 + 深合计两融余额（亿元）
    balance: float | None
    # 较前一交易日的增减（亿元，带正负）
    balance_chg: float | None
    # 20 日变化率（%）
    chg20: float | None
    # 杠杆温度：20 日变化率在滚动窗口里的中位秩（0-100）
    temperature: float | None


class MarginTempOut(BaseModel):
    """两融杠杆温度序列：余额走势 + 20 日变化率 + 分位温度。

    各数组与 `dates` 严格等长。余额缺失（两所只要有一所没披露就跳过该日，避免把
    「深市待披露」当成「深市归零」）的日子整点留 null，图上断线、不补 0。
    """

    dates: list[date]
    # 沪深合计两融余额（亿元）
    balance: list[float | None]
    # 20 日变化率（%）
    chg20: list[float | None]
    # 温度：chg20 在滚动 `window` 个观测窗口里的中位秩（0-100）
    temperature: list[float | None]
    # 温度的分位窗口（交易日）
    window: int
    # 变化率回溯的观测数
    chg_days: int
    # 表内可用交易日数（不是窗口长度）
    coverage: int
    latest: MarginTempLatest | None


# ---- 行业宽度


class IndustryBreadthItem(BaseModel):
    """一个一级行业的宽度。"""

    industry: str
    # 该行业当日有效家数（有收盘价且 K 线数 ≥ ma_window）
    total: int
    # 站上均线的家数
    above: int
    # 站上占比（%）
    ratio: float | None


class IndustryBreadthOut(BaseModel):
    """行业宽度（当日横截面）：各一级行业「站上 MA20」的个股占比。

    横截面读数，不是时间序列（逐日算 250 天要好几秒，会把整页卡住，见端点说明）。
    """

    trade_date: date
    ma_window: int
    # 按占比降序；占比不可比的行业排最后
    items: list[IndustryBreadthItem]
    # 全市场站上占比（各行业合计口径）
    overall: float | None
    # 各行业占比的中位数
    median: float | None
    # 纳入统计的个股数
    coverage: int


# ---- 北向活跃度


class NorthboundLatest(BaseModel):
    """北向活跃度的最新读数。⚠️ 只有成交额、**没有净流入**（交易所 2024-08 起停披露）。"""

    trade_date: date
    # 沪深股通成交额（亿元）
    turnover: float | None
    # 占两市成交额（%）
    ratio: float | None
    # 近 5 个交易日占比均值（%）
    ratio_ma5: float | None
    # 近 20 个交易日占比均值（%）
    ratio_ma20: float | None


class NorthboundOut(BaseModel):
    """北向活跃度：沪深股通**成交额**占两市成交额的比例（%）。

    日期骨架取 `market_sentiment`；**通道关闭日没有北向数据，那个点记 null、图上断开**
    —— 断口是「没数据」，不是「北向没交易」。
    """

    dates: list[date]
    # 北向成交额 ÷ 两市成交额（%）
    ratio: list[float | None]
    # 沪深股通成交额（亿元）
    turnover: list[float | None]
    # 有北向数据的交易日数（不是窗口长度）
    coverage: int
    latest: NorthboundLatest | None
    # 上证指数收盘点位（与 dates 等长），叠图看外资参与度与点位的背离
    benchmark: FearGreedBenchmark | None


class MarketOverview(BaseModel):
    trade_date: date
    indexes: list[IndexQuote]
    sentiment: SentimentOut | None
    # 背离判断。历史日期没有涨跌家数（数据源只给当日），这里是 null
    divergence: DivergenceOut | None = None
    # 成交额柱状图的尾巴（截至 trade_date），没有情绪数据时为 null
    turnover: TurnoverSeries | None = None
    # 恐惧贪婪指数的当日简报。截至 `trade_date` 算（翻历史日期时不会泄露未来），
    # 库里还没这天数据、或算不出分时为 null
    fear_greed: FearGreedBrief | None = None


class IndexSeries(BaseModel):
    """一条指数序列。各数组与 IndexHistory.dates 一一对应，缺失为 null。"""

    code: str
    name: str | None
    close: list[float | None]
    pct_chg: list[float | None]
    amount: list[float | None]


class IndexHistory(BaseModel):
    """指数历史序列，按日期升序对齐，直接喂给图表。"""

    dates: list[date]
    series: list[IndexSeries]


# --------------------------------------------------------------- 涨停板三池


class LimitStock(ApiModel):
    code: str
    name: str | None
    pct_chg: float | None
    price: float | None
    amount: float | None
    float_mv: float | None
    total_mv: float | None
    turnover: float | None
    seal_amount: float | None
    first_seal_time: str | None
    last_seal_time: str | None
    open_times: int | None
    consecutive: int | None
    industry: str | None
    # 开盘啦**精选板块**名，来自涨停天梯的落库结果（`stock_concept`）。
    # 与 `industry` 是两个口径：industry 是 iFinD 的同花顺行业（「半导体」），
    # 这个是开盘啦 App 那张天梯的口径（「芯片」）。`stock_concept` 只覆盖涨停股，
    # 非涨停池的票恒为 None —— 不知道就留空，不拿 industry 顶上（混口径比空着更糟）。
    board: str | None = None
    # **涨停原因**，来自同花顺涨停池的 `reason_type`（`limit_reason` 表），
    # 形如「房地产+城市更新+北京国资」。原样展示，不拆分。
    reason: str | None = None
    # 「几天几板」：最近一段的**交易日跨度**与**涨停次数**（`5天3板` → 5 / 3）。
    # 只在涨停次数 ≥ 2 时给（首板由 `consecutive` 表达，这里不重复）。
    # 口径见 `api/limit._board_sequences`；目前只有涨停池（type=up）会填。
    board_days: int | None = None
    board_count: int | None = None


class LadderLevel(BaseModel):
    """涨停梯队的一层。"""

    consecutive: int
    count: int
    stocks: list[LimitStock]


class LimitPoolOut(BaseModel):
    trade_date: date
    pool_type: str
    total: int
    # 梯队分层只对涨停有意义：跌停是「连续跌停」、炸板没有连板数
    ladder: list[LadderLevel] | None
    stocks: list[LimitStock]


# ------------------------------------------------------------------ 涨停股票池


class LadderBoardStock(LimitStock):
    """涨停股票池里的一只票：比通用 `LimitStock` 多一个**今日状态**。

    行是按**昨日**连板档分组的，所以行内会同时出现「今天还在涨停的」和
    「今天炸板的」——`status` 就是用来区分它们的。
    """

    #: `up` = 今日涨停（晋级成功）｜`broken` = 今日炸板（失败）｜`other` = 今日两者都不是
    status: str


class LadderBoardRow(BaseModel):
    """涨停股票池的一行 = 「昨日该连板档」的一批候选票。

    ⚠️ 基准是**昨日**的涨停池，不是今日：
    `level=3` 这一行读作「3进4」——昨日 3 板的那批票，今天接住了几只。
    这与 `/limit/pool` 的 `ladder`（按**今日**连板高度分层、只含今日涨停票）
    是两个视角，别混。
    """

    #: 昨日连板档。**0 表示「昨日非涨停」**（今日首板行）
    level: int
    #: 展示用标签：`3进4` / 首板行固定 `首板`
    label: str
    #: 候选数 = **昨日该档全部**家数（与 `/limit/promotion` 的分母同一口径）
    base: int
    #: 其中今日涨停晋级数
    promoted: int
    #: 晋级率（百分比）。base 为 0 时 null，别写成 0 —— 0 会被读成「全军覆没」
    rate: float | None
    stocks: list[LadderBoardStock]


class LadderBoardOut(BaseModel):
    trade_date: date
    #: 对比基准日（上一交易日）。为空说明库里没有昨日涨停池，晋级无从谈起
    prev_date: date | None
    rows: list[LadderBoardRow]


class PromotionLevel(BaseModel):
    """某一档连板的晋级情况。各数组与 PromotionSeries.dates 一一对应。"""

    level: int
    label: str
    # 昨日该档的股票数
    counts: list[int]
    # 其中今日晋级到下一档的数量
    promoted: list[int]
    # 晋级率（百分比），昨日该档无票时为 null
    rates: list[float | None]


class PromotionSeries(BaseModel):
    """连板晋级率序列。打板复盘的核心指标。"""

    dates: list[date]
    levels: list[PromotionLevel]
    overall_counts: list[int]
    overall_promoted: list[int]
    overall_rates: list[float | None]


# --------------------------------------------------------------- 晋级漏斗（P0-B）


class PromotionFunnelStock(ApiModel):
    """漏斗里的一只票。不可验证时除代码/原因外允许为 null。"""

    code: str
    name: str | None = None
    previous_level: int
    today_consecutive: int | None = None
    #: PROMOTED / BROKEN / FAILED / UNVERIFIABLE
    status: str
    reason_code: str | None = None
    reason_text: str | None = None
    #: up / broken / up+broken / null
    today_pool_type: str | None = None
    pct_chg: float | None = None
    close: float | None = None
    #: 开盘啦精选板块；炸板股没有该来源，留空，不拿行业替代
    board: str | None = None
    industry: str | None = None
    first_seal_time: str | None = None
    open_times: int | None = None
    seal_amount: float | None = None
    quote_date: date | None = None
    data_quality: str


class PromotionFunnelLevel(BaseModel):
    level: int
    label: str
    base: int
    promoted: int
    broken: int
    failed: int
    unverifiable: int
    valid_base: int
    #: 旧口径：promoted / base；base=0 时为 null
    legacy_rate: float | None = None
    #: 可验证口径：promoted / valid_base；valid_base=0 时为 null
    verified_rate: float | None = None
    stocks: list[PromotionFunnelStock] = []


class PromotionFunnelQuality(BaseModel):
    status: str
    reasons: list[str] = []
    prev_up: str
    today_up: str
    today_broken: str
    today_daily: str


class PromotionFunnelOut(BaseModel):
    trade_date: date
    prev_date: date | None = None
    quality: PromotionFunnelQuality
    levels: list[PromotionFunnelLevel] = []


class PromotionFunnelDateItem(BaseModel):
    trade_date: date
    prev_date: date | None = None
    has_previous_pool: bool
    has_today_pool: bool
    quality_status: str
    can_calculate_verified_rate: bool


class PromotionFunnelDatesOut(BaseModel):
    dates: list[PromotionFunnelDateItem] = []


# ------------------------------------------------------------------ 龙虎榜


class LhbOut(ApiModel):
    trade_date: date
    code: str
    name: str | None
    reason: str
    close: float | None
    pct_chg: float | None
    net_buy: float | None
    buy_amount: float | None
    sell_amount: float | None
    interpretation: str | None


class LhbSeatItem(ApiModel):
    """一只票某一天的买入 / 卖出前五里的一个席位。"""

    seat_name: str
    # 游资识别（见 services/hot_money.py）：hot_money / institution / northbound
    seat_kind: str
    # 知名营业部的市场绰号（「作手新一」这类），未命中时为 null
    seat_nickname: str | None
    buy_amount: float | None
    sell_amount: float | None
    net_amount: float | None
    # 占总成交比例，0~1 的小数（东财口径）
    buy_ratio: float | None
    sell_ratio: float | None


class LhbSeatDetailOut(ApiModel):
    trade_date: date
    code: str
    name: str | None
    buy: list[LhbSeatItem] = []
    sell: list[LhbSeatItem] = []
    # False = 这一天的席位明细还没采到（不是「没有席位」），前端要分开提示
    available: bool


class LhbSeatHistoryItem(ApiModel):
    trade_date: date
    code: str
    name: str | None
    # buy / sell：按席位当日的净额方向
    side: str
    buy_amount: float | None
    sell_amount: float | None
    net_amount: float | None


class LhbSeatHistoryOut(ApiModel):
    seat_name: str
    # 与席位明细同一套游资识别口径，用于历史面板的标签
    seat_kind: str
    seat_nickname: str | None
    days: int
    items: list[LhbSeatHistoryItem] = []


# -------------------------------------------------------------------- 板块


class SectorQuote(BaseModel):
    """板块排行里的一行。精选与行业一套结构，没有的字段留 null。

    ⚠️ 换开盘红之后**只有 4 个字段真的有值**：名称 / 涨跌幅 / 成交额 / 强度。
    净流入、涨跌家数、领涨股、成分股数在它的板块行里没有可反解的对应列，
    一律是 null（见 `sources/kaipanhong.py` 顶部）—— 本就没有的字段不能给 0。
    """

    code: str
    name: str
    taxonomy: str
    # 开盘啦的强度值，也是它 App 里板块榜的排序依据。**量纲不可跨口径比**
    strength: float | None
    pct_chg: float | None
    # 由已落库的历史复利算出，历史不够 N 个交易日时为 null
    pct_chg_5d: float | None
    amount: float | None
    net_inflow: float | None
    up_count: int | None
    down_count: int | None
    member_count: int | None
    leader_name: str | None
    leader_pct_chg: float | None
    # 当日涨停家数。走「个股 → 精选板块」归属聚合，只有精选口径有；
    # 行业为 null（涨停天梯只给精选板块的归属）
    limit_up_count: int | None


class SectorRanking(BaseModel):
    trade_date: date
    taxonomy: str
    total: int
    # 当日无涨跌幅（数据源还没更新）的板块数，用来提示数据不完整
    missing: int
    # 当日取自 iFinD 兜底口径（成分股加权平均）的板块数。同花顺概念指数
    # 当天拿不到，这些行的数字与同花顺官网可能差 0.5~2 个百分点，次日会订正。
    estimated: int
    boards: list[SectorQuote]


class SectorSeries(BaseModel):
    """单个板块的日线序列，用于板块详情走势图。"""

    code: str
    name: str
    taxonomy: str
    dates: list[date]
    pct_chg: list[float | None]
    amount: list[float | None]


class SectorCompareSeries(BaseModel):
    """对比图里的一条线。values 是以 base 为起点复利出来的净值，非真实指数点位。"""

    code: str
    name: str
    taxonomy: str
    values: list[float | None]


class SectorCompare(BaseModel):
    dates: list[date]
    # 归一化基准，各条线都从它起步，所以纵轴只能看相对强弱
    base: float
    series: list[SectorCompareSeries]


class SectorMemberItem(BaseModel):
    code: str
    name: str | None
    close: float | None
    pct_chg: float | None
    amount: float | None
    turnover: float | None
    # 当日连板数；没涨停时为 null（不是 0，0 会被读成「首板」）
    consecutive: int | None


class SectorMembers(BaseModel):
    trade_date: date
    sector_code: str
    sector_name: str
    taxonomy: str
    # 成分股数。开盘红一次给全量，所以就是取到几只
    member_count: int | None
    # 旧字段：iFinD 选股接口有 100 行上限，换开盘红之后不再有，恒为 false。
    # 保留是为了不动前端类型（前端仍拿它决定要不要显示「只显示前 100 只」的提示）
    truncated: bool
    # 取不到成分股时的原因，能取到就是 null。当日必然取不到 —— 开盘红的成分股
    # 接口只服务历史日期，页面要如实说明，不能显示成「该板块没有成分股」
    note: str | None = None
    members: list[SectorMemberItem]


class ThemeSearchSector(BaseModel):
    """参与交叉检索的一个板块（含当天覆盖）。"""

    code: str
    name: str
    taxonomy: str
    #: 当天该板块在 `sector_member` 里的成员行数
    member_count: int
    has_data: bool


class ThemeSearchHit(BaseModel):
    """命中的一个板块（每只股票保留全部命中来源，不做静默合并）。"""

    code: str
    name: str


class ThemeSearchStock(BaseModel):
    """交叉检索结果里的一只证券。"""

    code: str
    name: str | None
    #: 命中的所选板块数（AND = 全部；OR = 至少 1 个）
    match_count: int
    sectors: list[ThemeSearchHit]
    #: 这条记录来自哪个成员快照日
    trade_date: date
    #: 当日涨停连板数；没涨停 / 不在涨停池时为 null（0 会被误读成首板）
    limit_up_consecutive: int | None


class ThemeSearchCoverage(BaseModel):
    """当日快照覆盖。

    S3 起明确区分：
    - `observed_sector_count` / `expected_sector_count`：**同 taxonomy**、按
      `(taxonomy, sector_code)` 去重的观察覆盖；
    - `has_completion_proof`：是否有成员级完成证据。当前数据源恒为 false，
      数量达标不等于成员完整。
    `sector_count` / `expected_sectors` / `has_completeness_evidence` 为旧字段，
    S3 起分别映射到观察覆盖与**严格完成证明**，语义见 `quality_version`。
    """

    observed_sector_count: int
    expected_sector_count: int
    sector_count: int
    expected_sectors: int
    sample_rows: int
    distinct_stocks: int
    coverage_taxonomies: list[str]
    selected_sector_count: int
    selected_sector_observed: int
    has_completion_proof: bool
    has_completeness_evidence: bool
    coverage_status: str
    coverage_unknown: bool
    note: str | None = None


class ThemeSearchQuality(BaseModel):
    status: str
    version: str
    reasons: list[str] = []


class ThemeSearchOut(BaseModel):
    """题材 AND / OR 交叉检索（只读本地 `sector_member` 快照）。"""

    requested_as_of: date | None
    resolved_as_of: date | None
    source_snapshot_date: date | None
    fetched_at: datetime | None
    is_exact_date: bool
    #: 能否证明「观察日盘前已知」；证据不足为 null，不猜 true
    known_by_observation_time: bool | None
    #: 本轮只读展示，不进入任何策略/信号
    historical_signal_eligible: bool
    #: 所选观察日与快照日的天数差（最新视图为 null）
    snapshot_age_days: int | None
    quality_version: str
    taxonomy: str
    selected_sectors: list[ThemeSearchSector]
    mode: str
    market: str
    total: int
    shown: int
    has_more: bool
    offset: int
    limit: int
    coverage: ThemeSearchCoverage
    quality: ThemeSearchQuality
    warnings: list[str] = []
    items: list[ThemeSearchStock] = []


class FundFlowItem(BaseModel):
    """板块资金流里的一行（**开盘啦板块口径**）。

    金额单位是**亿元**（库里 `sector_daily.net_inflow` 存的是元，接口层换算），
    字段名不带单位，所以口径写在这里 —— 免得有人按元去算，差 1e8 倍。

    `in_amount` / `out_amount` 恒为 None：净流入是「成分股主力净流入之和」，
    **没有「流入 / 流出」这个拆法**（见 `jobs/collect_board_flow.py`）。
    """

    name: str
    pct_chg: float | None
    in_amount: float | None
    out_amount: float | None
    net_amount: float | None
    member_count: int | None
    leader_name: str | None
    leader_pct_chg: float | None


class SectorFundFlowOut(BaseModel):
    """板块资金流向（页面上的排行榜 + 条形图）。

    `taxonomy` 与板块页**同一套**（`kph_selected` 精选 / `kph_industry` 行业）——
    2026-09-23 之前这里是同花顺口径，与站内板块不是一套名字，换掉之后
    `name` 可以直接和板块页的板块对上（但仍然只给名字、不给代码：曲线按名字画）。

    名单已剔掉两类板块：`BOARD_EXCLUDE` 关键词命中的（业绩 / 地域 / 事件类）与
    **成分股多于 `excluded_members_over` 的宽泛板块**（后者是量纲判据，阈值是配置项，
    所以随响应回传，见 `Settings.board_flow_max_members`）。
    """

    trade_date: date
    taxonomy: str
    taxonomy_label: str
    total: int
    # 成分股超过这个数的板块已被剔掉（配置项，前端据它写文案，别硬写数字）
    excluded_members_over: int
    # 已按净额降序（净流入在前），前端自己切 top / bottom
    items: list[FundFlowItem]


class FundFlowSeries(BaseModel):
    """一条累计净流入曲线（一个板块）。

    `values` 与 `FundFlowHistoryOut.dates` **等长**，单位同样是亿元，存的是**累计值**
    （从窗口起点起加总），不是当日值 —— 曲线看的就是「这十几天资金净流进/流出多少」。

    三个取值规则（后端算好，前端不要再动）：

    - **起点之前是 `null`**：该板块在窗口前几天还没进过榜（来源每天返回的板块集合会
      有出入），画成 0 就成了「那几天不流入不流出」，是假的。
    - **中间缺的那天顺延**：板块存在但那天没出现在快照里，累计值保持不变（不是归零、
      也不是断线）。
    - 一旦有第一个数据点，后面就不会再出现 `null`。
    """

    name: str
    values: list[float | None]


class FundFlowHistoryOut(BaseModel):
    """板块资金流的**多日累计**曲线（页面下方的折线图）。"""

    taxonomy: str
    taxonomy_label: str
    # 升序（左旧右新），与 series 里每条曲线的 values 一一对应
    dates: list[date]
    # 已按「窗口内累计净额的绝对值」降序 —— 动得最狠的排前面，颜色也就固定了
    series: list[FundFlowSeries]
    # 库里实际有几个交易日。**少于 2 天时前端要提示**：一个点连不成线
    days: int


class FundFlowMatrixCell(BaseModel):
    """资金流矩阵里的一格：某天净流入的第 N 名。

    `net_amount` 单位是**亿元**（与 `FundFlowItem` 同一套），正值是净流入。
    带 `code` 是为了让格子能点进板块详情 —— 与轮动矩阵的 `RotationCell` 一样。
    """

    code: str
    name: str
    net_amount: float
    pct_chg: float | None


class FundFlowMatrixColumn(BaseModel):
    """矩阵的一列 = 一个交易日的净流入前 N 名。"""

    trade_date: date
    cells: list[FundFlowMatrixCell]


class FundFlowMatrixOut(BaseModel):
    """板块资金流的**多日矩阵**：列是交易日（从新到旧）、行是当日的第 N 名。

    与 `/rotation` 那张矩阵是同一套版式（前端两块表上下对齐、同一天落在同一列），
    区别只在排序指标 —— 这里固定按 `net_inflow` **降序**（净流入榜的多日版；
    净流出就是同一张榜的另一头，前端用红绿区分方向即可）。
    """

    # **实际数据日**（可能早于请求日，同 `/fund-flow`）；库里有几天由 columns 长度体现
    trade_date: date
    taxonomy: str
    taxonomy_label: str
    top: int
    columns: list[FundFlowMatrixColumn]


class SectorHeatItem(BaseModel):
    """板块热力里的一格。只带一眼要看的信息，不带全套字段。"""

    code: str
    name: str
    pct_chg: float | None
    amount: float | None
    limit_up_count: int | None


class SectorHeatGroup(BaseModel):
    taxonomy: str
    total: int
    rising: int
    falling: int
    average: float | None
    leaders: list[SectorHeatItem]
    laggards: list[SectorHeatItem]


class SectorHeat(BaseModel):
    """首页「板块热力」：精选与行业各一组强弱概览。"""

    trade_date: date
    # 字段名从 concept 改成 selected：口径换成了开盘红的「精选板块」，
    # 继续叫 concept 会让「概念」这个已经不存在的东西留在接口里
    selected: SectorHeatGroup
    industry: SectorHeatGroup


class RotationCell(BaseModel):
    """轮动矩阵里的一格：某天排名第 N 的板块。

    `value` 是**排序所依据的那个指标**（量能=成交额、强度=涨跌幅），
    `pct_chg` 另外带上，因为按成交额排序时格子里的数字也该按涨跌上色。
    """

    code: str
    name: str
    value: float | None
    pct_chg: float | None


class RotationLeader(BaseModel):
    """某个板块当天的领涨个股（矩阵里「领涨」那一行的一只）。

    ⚠️ 口径是「该板块**当日的涨停股**」，来自开盘红的涨停天梯（`stock_concept`），
    **不是**开盘啦那种「当日涨幅前 5 名」。后者的精确做法只有逐个板块调成分股接口
    （`ZhiShuStockList_W8`），20 列就是 20 次按需请求、首次要约 7 秒 ——
    为一行次级信息不值当。涨停股对短线也更直接，而且是零额外请求（数据已在库里）。
    """

    code: str
    name: str | None
    # 当日连板数。1 = 首板；拿不到（不在涨停池里）时是 null
    consecutive: int | None


class RotationLeaderDay(BaseModel):
    """「领涨」行的一天：某板块在该交易日的涨停股（按连板数 → 封板时间排序）。

    单独一个接口（不在 `/rotation` 里）是因为这一行**跟着选中的板块走**：
    点一次格子就换一次，而矩阵本身不变。塞进 `/rotation` 的话，前端每次点格子都得
    重取整个矩阵，而那个面板一进 loading 就整块变成「加载中…」—— 点一下闪一下。
    """

    trade_date: date
    # 该板块当天没有涨停股就是空列表（页面显示「—」）
    leaders: list[RotationLeader] = []


class RotationColumn(BaseModel):
    """一列 = 一个交易日，格子按指标从高到低排。"""

    trade_date: date
    cells: list[RotationCell]


class SectorRotation(BaseModel):
    """板块轮动矩阵：每列一天、每行当天的第 N 名。

    列是**从新到旧**排的（最新在最左）—— 盯盘时先看当天，再往左回溯。
    """

    taxonomy: str
    metric: str
    metric_label: str
    top: int
    columns: list[RotationColumn]


# ------------------------------------------------------------------ 涨停题材


class LimitThemeItem(BaseModel):
    """一个题材（概念板块）当日聚集了多少只涨停股。"""

    concept: str
    count: int
    pct_chg: float | None


class LimitStockTheme(BaseModel):
    """单只涨停股挂的题材。按板块当日涨跌幅降序，最热的排前面。

    返回**全部**题材，展示时再截断 —— 前端要按这个列表做题材筛选，
    截断了就会出现「标签写着 10 只涨停、点进去只剩 1 只」。
    """

    code: str
    themes: list[str]


class LimitThemes(BaseModel):
    trade_date: date
    # 至少 MIN_CLUSTER 只涨停股共同挂着的题材，按涨停家数降序
    clusters: list[LimitThemeItem]
    stocks: list[LimitStockTheme]


# --------------------------------------------------------------- 个股异动

# 口径与三处「与原型不同」的差异见 `api/anomaly_map.py` 的模块说明。


class AnomalyRowOut(ApiModel):
    """异动图谱里的一行。

    `sector` 是**板块分组键**（同花顺行业末段），`industry` 是完整三级路径 ——
    页面按前者分组、后者放 tooltip。`date` / `time` / `generated_at` 一律给字符串：
    这一屏不做日期运算，接口直接给「显示用」的形态，前端不再自己格式化。
    """

    sector: str
    #: 交易日 YYYY-MM-DD
    date: str
    #: 封板时间（HH:MM）或「收盘」（中大阳线）
    time: str
    code: str
    name: str
    #: 涨停 / 涨停炸板 / 中大阳线异动
    type: str
    #: 连板标签：首板 / N连板；炸板与中大阳线为空串
    board: str
    pct: float | None
    #: 总市值（**亿元**，保留 1 位）
    cap: float | None
    industry: str | None
    reason: str | None
    #: 同批异动（同一天同一板块的全部行），标签形如「名称(涨停@09:31)」，含自己
    cohort: list[str]
    #: 该行所在 (交易日, 板块) 是不是「本轮首次集群涨停」那天
    theme_start: bool
    #: 该板块本轮启动日**早于窗口**时，只在它在窗口内首次出现的那行给这个真实日期
    early_start: str | None


class AnomalyMapOut(ApiModel):
    """个股异动图谱（`/api/anomaly-map`）。"""

    start: str
    end: str
    days: int
    generated_at: str
    #: 过滤口径文案（前端原样展示，别在前端再拼一遍）
    filter: str
    #: 数据来源文案
    source: str
    #: 题材启动日的判定口径（前端原样展示，别在前端再拼一遍）
    theme_rule: str
    #: 板块下拉的选项（已按命中条数降序）
    sectors: list[str]
    #: 窗口内亮了绿标（本轮启动日落在窗口里）的板块数
    theme_start_days: int
    rows: list[AnomalyRowOut]


class IndustryStockOut(ApiModel):
    """某板块（同花顺行业末段）在某个交易日的全部个股。

    回答的是「这个板块里都有谁」，与 `AnomalyRowOut` 那张「谁在动」的表不是一回事：
    这里**不看有没有异动**，板块的每一只票都在。
    """

    code: str
    name: str | None
    close: float | None
    pct_chg: float | None
    #: 成交额（元）
    amount: float | None
    #: 总市值（**亿元**，保留 1 位，与 `AnomalyRowOut.cap` 同口径）
    cap: float | None


class IndustryStocksOut(ApiModel):
    """`/api/anomaly-map/industry` 的返回。"""

    #: 板块名（同花顺行业路径末段，已去掉 Ⅰ/Ⅱ/Ⅲ 级别记号）
    sector: str
    #: 实际取到的交易日（停牌/未采集的那天可能没有行情）
    trade_date: date | None
    count: int
    #: 按当日涨跌幅降序（没行情的排最后）
    items: list[IndustryStockOut]


# --------------------------------------------------------------- 数据管理


class CollectStepResult(BaseModel):
    status: str
    rows: int
    cost: float
    message: str | None


class CollectResult(BaseModel):
    trade_date: str
    steps: dict[str, CollectStepResult]


class CollectLogOut(ApiModel):
    trade_date: date | None
    task: str
    status: str
    rows: int | None
    message: str | None
    cost_seconds: float | None
    created_at: datetime


class SchedulerStatus(BaseModel):
    """定时采集任务状态。"""

    enabled: bool
    running: bool
    collect_time: str
    # 收盘后那一趟（龙虎榜 / 机构席位 / 涨停题材 / 两融 / 北向）—— 这几类 15:05 还没发布，
    # 页面要显示它，否则「龙虎榜 0 条」会被当成故障（见 config.late_collect_hour）
    late_collect_time: str
    # 同一趟的兜底时刻（见 config.late_retry_hour）：来源当天什么时候更新不确定，
    # 只赌一个时刻会赌空，所以固定跑两趟
    late_retry_time: str
    # 当天板块成分股的预取时刻（见 config.members_collect_hour）：开盘红要到晚上才
    # 发布当天成分股，所以它比上面那两趟都晚
    members_collect_time: str
    # 它的兜底时刻（见 config.members_retry_hour）：22:00 撞上「还没发布」时再试一次；
    # 正常日子那一趟几乎不花请求（已在库的板块全跳过）
    members_retry_time: str
    catchup_on_start: bool
    next_run_time: str | None
    late_next_run_time: str | None
    last_run: str | None
    last_result: dict | None


class TableCoverage(BaseModel):
    """单张表的覆盖情况。各表能回补的范围不同，必须分别展示。"""

    label: str
    days: int
    latest: date | None


class IfindToolUsage(BaseModel):
    server: str
    tool: str
    calls: int


class IfindQuota(BaseModel):
    """iFinD 调用配额视图。

    额度是**账号级**的 —— 定时采集、形态选股、手工补数共用一个池子，
    所以这个视图不属于任何单一链路，单独给一块。

    计量窗口是**订阅周期**不是自然月：iFinD 后台「计量区间」是
    2026-09-17 ~ 2026-10-17 这种滚动窗口，起止都落在订阅日（见
    IFIND_CYCLE_START_DAY），所以字段一律用 cycle 而不是 month。
    """

    # 当前计量周期的起止日（含）。跨月，所以两个都要给前端
    cycle_start: date
    cycle_end: date
    monthly_quota: int
    cycle_calls: int
    cycle_remaining: int
    today_calls: int
    cycle_trade_days_passed: int
    cycle_trade_days_total: int
    # 计量从哪天开始。晚于周期起点时，cycle_calls 只是本周期**有记录以来**的消耗
    counting_since: date | None
    # 外推实际用到的样本交易日数
    sampled_trade_days: int
    # 按样本期的日均用量外推到整周期。样本不足（<3 个交易日）时为 None
    projected_cycle_calls: int | None
    # 已用比例。**只用于页面展示**（让路判据已改成 `need_ratio`，见下）
    usage_ratio: float | None
    # 让路判据的三个输入：余下交易日（含今天）、按满负荷估的需求、需求 ÷ 剩余额度。
    # `need_ratio` 为 None 表示剩余额度已经是 0（最紧张）
    days_left: int
    need_calls: int
    need_ratio: float | None
    # 当前档位（见 `services.usage.QuotaLevel`）：数值越大越紧张，让路顺序是
    # 「先停命中前 50 只 DDE 补齐 → ETF → 全市场日线+DDE 扫描 → 只留主线」
    level: int
    level_label: str
    by_tool: list[IfindToolUsage]


class AdminStatus(BaseModel):
    latest_sentiment_date: date | None
    latest_limit_pool_date: date | None
    latest_lhb_date: date | None
    latest_index_date: date | None
    data_days: int
    coverage: list[TableCoverage]
    scheduler: SchedulerStatus
    recent_logs: list[CollectLogOut]
    ifind_quota: IfindQuota


# -------------------------------------------------------------------- 自选股


class WatchlistPatchIn(BaseModel):
    """`PATCH /api/watchlist/{code}` 的入参：只有可改的字段（2026-11-04）。

    以前这个接口复用 `WatchlistIn`，body 里必须带 `code` —— 但 code 在路径里，
    body 那个既用不上、又像是"能改代码"。新建一只票仍然用 `WatchlistIn`。
    """

    name: str | None = Field(None, max_length=64)
    note: str | None = Field(None, max_length=2000)


class WatchlistIn(BaseModel):
    # 长度上限（2026-10-10 加）：这些字段以前没有上限，一个登录用户就能塞进来
    # 任意大的字符串（备注是 TEXT，只进不出地占库）。上限按「人写得出来的量」给。
    # `code` 收的是代码 / 名称 / 拼音首字母，32 够。
    code: str = Field(..., max_length=32)
    name: str | None = Field(None, max_length=64)
    note: str | None = Field(None, max_length=2000)


class WatchlistRow(BaseModel):
    """自选股一行。

    行情来自本地缓存的日线（stock_daily），不是实时行情 —— 页面因此
    不需要联网，打开即读。没有缓存的股票这几项为 null。
    """

    code: str
    name: str | None
    tags: list[str] | None
    note: str | None
    added_at: datetime
    latest_date: date | None
    close: float | None
    pct_chg: float | None


# ------------------------------------------------------------------ 个股详情


class StockDailyRow(ApiModel):
    trade_date: date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    pct_chg: float | None
    volume: float | None
    amount: float | None
    #: 换手率（百分数，如 2.18 表示 2.18%）。**只有日 K 有值** ——
    #: 周 / 月是几天的合并，换手率不能相加、均值也没意义，所以重采样后是 None
    turnover: float | None = None
    #: 这一天是不是涨停（按板块限幅判定，见 `services/limit_rules.py`）。
    #: **只有日 K 有值**；周 / 月 K 是 None —— 一根柱子是几天的合并，
    #: 「这天涨停」在那个粒度上不成立（周涨幅够不到 10% 不代表那一周没有涨停日）。
    is_limit_up: bool | None = None
    #: 这一天是不是跌停（同上，判据见 `is_limit_down`）。同样只有日 K 有值
    is_limit_down: bool | None = None


class StockDdeRow(ApiModel):
    """个股某一天的 DDE 与主力净流入。

    单位一律**元**（iFinD 原始单位）—— 亿/万的换算放在前端展示层，别在这里先除一遍。
    """

    trade_date: date
    # 主力净流入额
    net_inflow: float | None
    # 「5日DDE」—— 名字是来源自己的窗口口径，不是「当日 DDE」
    dde: float | None


class StockDdeOut(BaseModel):
    code: str
    name: str | None
    # 实际给了多少个交易日：少于请求的 days，说明这只票的历史（或缓存）就这么长
    days: int
    rows: list[StockDdeRow]
    # 取不到数据时的原因；取到了就是 null
    note: str | None = None


class ChipPoint(ApiModel):
    """筹码分布直方图的一个价格格。`weight` 是占比（0~1，格内求和为 1）。"""

    price: float
    weight: float


class ChipDistributionOut(BaseModel):
    """筹码分布（CYQ）：本地按换手率衰减计算，口径见 `services/chip.py`。

    比例都是 0~1（`profit_ratio = 0.09` 表示 9% 的筹码处于盈利）；价格单位元。
    """

    code: str
    name: str | None
    # 最后一根日线的日期；日线不足时为 None
    trade_date: date | None = None
    days: int
    price: float | None = None
    # 获利比例：现价及以下的筹码占比
    profit_ratio: float | None = None
    avg_cost: float | None = None
    cost_90_low: float | None = None
    cost_90_high: float | None = None
    cost_70_low: float | None = None
    cost_70_high: float | None = None
    # (90% 区间上沿 − 下沿) / (上沿 + 下沿)：越小越集中
    concentration_90: float | None = None
    concentration_70: float | None = None
    peak_price: float | None = None
    histogram: list[ChipPoint] = []
    note: str | None = None


class TrapSignalOut(BaseModel):
    """杀猪盘体检的一个信号。

    `status`：`hit`（命中）/ `miss`（未命中）/ `unknown`（数据不足，**不投票**）。
    """

    key: str
    name: str
    status: str
    severity: str
    evidence: str


class TrapCheckOut(BaseModel):
    """杀猪盘体检结果。评分只加命中信号的权重；unknown 不当作 0 分。"""

    code: str
    name: str | None
    trade_date: date | None = None
    score: int
    level: str
    level_label: str
    summary: str
    signals: list[TrapSignalOut] = []
    #: 用户补充背景带来的等级上调档数（0 = 没提供或不含触发词）
    context_boost: int = 0


class WudaoPhase(ApiModel):
    """悟道「阶段判定」：8 个标签之一 + 一眼看懂的说明。

    判定在 `services/patterns.classify_phase`（与「明天盯 / 明天预案」共用同一批判据），
    这里只是把它搬给前端。

    ⚠️ **但不等于名单**（2026-10-09 起）：名单只收创业板 + 科创板、且出口另有一道
    `_wudao_leave_ok`（收盘离开最高 ≤ 2.9%）—— 两处都故意没进 `classify_phase`。
    所以这里显示「明天盯 / 明天预案」时，悟道页的名单里**可能没有它**（实测 09-28：
    判「明天盯」的 31 只里只有 6 只在名单）。见 `api/analysis.py` 的模块说明。
    """

    #: silent / wake / sample / start / digest / diverge / dump / weak / unknown
    phase: str
    label: str
    #: 现在该怎么做（原型 `PHASE_DO`）
    action: str
    #: 一句话结论（带量比等数字）
    text: str
    #: 样板/启动的「像不像」档（更像你要的 / 能盯略吵 / …）
    fit_label: str
    fit_text: str
    prefer: int
    #: 近 8 日的上影情况
    shadow_label: str
    shadow_text: str
    #: 左侧压力
    pressure_label: str
    pressure_text: str
    #: 明天的计划 / 主要风险
    plan_text: str
    risk_text: str
    #: 关键价位：样板=今高、启动=昨高，其余为 None
    watch_price: float | None = None
    metrics: dict[str, float | None] = Field(default_factory=dict)


class PoolHorizon(ApiModel):
    """一个收益档位的统计量（收益都是**百分数**，1.23 = +1.23%）。"""

    days: int
    samples: int = 0
    mean: float | None = None
    median: float | None = None
    up_pct: float | None = None
    #: 相对**同一天全市场等权平均**的超额（与回测脚本、形态页跟踪同一口径）
    excess: float | None = None
    #: 跑赢同日全市场的比例
    beat_pct: float | None = None


class PoolStanding(ApiModel):
    """一个悟道池子的「成绩单」：**每天照这个池子全买，之后会怎样**。"""

    pattern: str
    name: str
    #: 窗口内全部命中条数 / 去重只数 / 有命中的扫描日数
    hits: int = 0
    stocks: int = 0
    scan_days: int = 0
    returns: list[PoolHorizon] = Field(default_factory=list)
    #: 破位率的样本数（到线率那一列用 `touch_samples`，两者可能不等）
    samples: int = 0
    #: 到线率：命中后 N 日内**收盘**站上「要过的那条线」的比例。池子没有这条线时是 null
    touch: float | None = None
    touch_samples: int = 0
    #: 破位率：同期**收盘**跌破「作废位」的比例
    stop: float | None = None
    #: 破位用的是哪个位 —— 「作废位」还是「命中日最低价（代理）」。两种口径不能看起来一样
    stop_source: str = ""


class PoolStandingOut(ApiModel):
    """悟道池子的成绩单（`/api/patterns/standing`）。"""

    start: str
    #: 窗口里实际有命中的扫描日数（样本还少时会等于 1，页面要如实显示）
    cohorts: int
    scan_days: list[str] = Field(default_factory=list)
    track_days: int
    line_days: int
    pools: list[PoolStanding] = Field(default_factory=list)


class PatternScorecardRow(PoolStanding):
    """一个形态的成绩单。字段与池子成绩单一致，另加分组与结论。"""

    #: 形态分组（趋势 / 突破 / 量价 / 几何 …），用于表里分组显示
    group: str = ""
    #: 结论：有效 / 观察 / 噪声 / 样本不足（阈值见 `services.pattern_track`）
    verdict: str = ""


class PatternScorecardOut(ApiModel):
    """全形态成绩单（`/api/patterns/scorecard`）。"""

    start: str
    cohorts: int
    scan_days: list[str] = Field(default_factory=list)
    track_days: int
    line_days: int
    #: 同一 (形态, 代码) 的去重窗口（交易日）
    dedup_days: int
    patterns: list[PatternScorecardRow] = Field(default_factory=list)


class StockNewsRow(ApiModel):
    """一条个股新闻。"""

    #: 发布时间，东财原样给（"2026-08-26 09:59:14"）
    published_at: str
    title: str
    summary: str
    #: 文章来源，如「界面新闻」
    source: str
    url: str


class StockNewsOut(ApiModel):
    """个股新闻列表。`rows` 为空时看 `note` 是「真没搜到」还是「源没返回」。"""

    code: str
    name: str | None = None
    rows: list[StockNewsRow] = Field(default_factory=list)
    #: 被筛掉的「只在正文表格里提到代码」的名单类稿件条数（界面上要标出来，不静默丢）
    hidden: int = 0
    note: str | None = None


class StockEventMeta(ApiModel):
    """公告 / 研报 / 解禁三张表的公共字段。"""

    code: str
    name: str | None = None
    #: 取不到时的原因（页面照常显示其它内容）；`stale=True` 表示给的是上次缓存
    note: str | None = None
    stale: bool = False
    #: 这份数据是什么时候写进缓存的（"2026-10-18T15:30:00"）
    fetched_at: str | None = None


class StockNoticeRow(ApiModel):
    """一条公告。"""

    published_at: str
    title: str
    #: 东财公告类型（其他 / 半年度报告摘要 / 风险提示 …）
    category: str
    url: str


class StockNoticesOut(StockEventMeta):
    rows: list[StockNoticeRow] = Field(default_factory=list)


class StockReportRow(ApiModel):
    """一条机构研报。"""

    published_at: str
    title: str
    institution: str
    #: 东财评级（买入 / 增持 / 中性 …）
    rating: str
    industry: str
    #: 盈利预测一行文本；上游没有预测时为空串（**不拿评级冒充目标价**）
    forecast: str
    url: str


class StockReportsOut(StockEventMeta):
    rows: list[StockReportRow] = Field(default_factory=list)


class StockUnlockRow(ApiModel):
    """一笔未来限售解禁。两个 `ratio_*` 是**比例**（0.05 = 5%）。"""

    unlock_date: str
    shares: float | None = None
    market_value: float | None = None
    ratio_total: float | None = None
    ratio_float: float | None = None
    share_type: str


class StockUnlocksOut(StockEventMeta):
    rows: list[StockUnlockRow] = Field(default_factory=list)


class TradeJournalIn(ApiModel):
    """新增 / 修改一笔交易时的入参（2026-10-18 清单 #1）。"""

    # 长度上限（2026-11-01 审计 P2-2）：与 WatchlistIn / NoteIn 同一套做法 ——
    # 没有上限时一个登录用户就能往 TEXT 里塞任意大的字符串，把库和列表响应一起撑大。
    code: str = Field(..., max_length=16)
    name: str | None = Field(None, max_length=64)
    entry_date: date
    entry_price: float
    #: 买入股数（可选）。买入金额 = 买入价 × 股数，现算不落库
    shares: int | None = None
    exit_date: date | None = None
    exit_price: float | None = None
    #: 仓位（占自己总资金的比例，0-100）
    position_pct: float | None = None
    #: pattern / wudao / theme / other
    reason_type: str = Field("other", max_length=16)
    #: 形态 key / 悟道池 key / 题材名
    reason_key: str | None = Field(None, max_length=64)
    reason_text: str | None = Field(None, max_length=20000)
    plan_stop: float | None = None
    note: str | None = Field(None, max_length=20000)


class JournalReasonHit(ApiModel):
    """个股在某交易日命中的一个形态（回溯理由时用）。"""

    key: str
    name: str
    score: float


class JournalReasonSuggestion(ApiModel):
    """交易日志「按代码 + 买入日回溯理由」的结果。

    数据只来自库里已有的形态扫描（`pattern_hit`）与涨停天梯快照（`stock_concept`），
    **不发外部请求、不占配额**。那天没跑扫描、或该票当天没命中，两个列表都会是空的 ——
    前端据此提示「当天没有可比对的记录」，不替用户编一个理由。
    """

    code: str
    trade_date: date
    #: 当天命中的形态，按分数降序
    patterns: list[JournalReasonHit] = Field(default_factory=list)
    #: 当天所属题材（涨停天梯快照；没涨停过就是空）
    themes: list[str] = Field(default_factory=list)
    #: 这只票**今天**相对 20 日线的乖离（%，负数）；没到超跌阈值时为 null。
    #: 做 T 表单据此默认把触发设为「超跌」（阈值见 `patterns.OVERSOLD_DEV_PCT`）
    oversold_dev: float | None = None
    #: 上面的乖离是按哪一天的日线算的。做 T 表单只有在「T 的日期 == 这一天」时才
    #: 自动预选「超跌」，补记旧 T 时不能拿今天的乖离去套（2026-10-21 复查 #3）
    oversold_date: date | None = None


class TradeTIn(ApiModel):
    """新增 / 修改一次做 T 时的入参（2026-10-21 做 T 记录需求）。"""

    #: 第一腿日期
    trade_date: date
    #: 第二腿日期。与第一腿相同就是当日 T；不同是隔日 T；没做第二腿时留空
    leg2_date: date | None = None
    #: long = 正T（先买后卖）/ short = 倒T（先卖后买）
    direction: str = "long"
    buy_price: float | None = None
    sell_price: float | None = None
    #: 这次 T 的数量占底仓的比例（0-100）。1/3 仓就填 33
    ratio_pct: float = 33.0
    #: oversold（日线做T超跌）/ intraday_high（分时冲高）/ theme_fade（题材退潮）/ other
    trigger: str = Field("other", max_length=16)
    note: str | None = Field(None, max_length=20000)


class TradeTRow(TradeTIn):
    """一次做 T + 现算指标（对应 `services.trade_journal._t_metrics`）。

    字段名有意不叫 `date`（CI #91 的教训：`date` 会遮住导入的 `datetime.date`）。
    """

    id: int
    trade_id: int
    #: 两腿都有成交价 = 已完成；未完成时缺的那一腿按期末价计
    completed: bool = False
    #: 价差 = 卖出腿 / 买入腿 − 1（未完成时缺的腿用期末价；单位 %）
    spread_pct: float | None = None
    #: 扣费后价差（只对已完成的有意义；佣金万 2.5×2 + 印花税 0.05%）
    net_pct: float | None = None
    #: 对底仓收益的贡献（降本），按底仓买入价计；单位 %
    contrib_pct: float | None = None
    #: 卖飞幅度（只对「倒T 没接回」）：期末价 / 卖出价 − 1
    fly_pct: float | None = None
    #: 成功 = 已完成且扣费后价差为正
    success: bool = False
    #: 期末价（未平仓 = 最新收盘，已平仓 = 卖出价）；未完成时用它顶替缺的那一腿
    end_price: float | None = None
    #: 盘中记的未完成 T：缺的腿用昨收代替，价差 / 降本要等收盘后再算（前端显示「等收盘」）
    pending_close: bool = False
    #: 价格不在当天日线 [low, high] 区间内的软提示（不拦截保存）
    warnings: list[str] = Field(default_factory=list)


class TradeJournalRow(TradeJournalIn):
    id: int
    #: 买入金额 = 买入价 × 股数（没填股数时为 None）
    entry_amount: float | None = None
    #: 理由的中文名（形态 / 池子查注册表，题材用 key，其它用自由文本）
    reason_label: str
    #: 买入当天的接力温度档位（冰点 / 偏冷 / 温和 / 活跃 / 沸腾）
    sentiment_level: str | None = None
    #: 个股所属板块（同花顺三级行业路径的末段）
    sector: str | None = None
    #: 买入日到卖出日的交易日数（含两端；未平仓算到最新日线）
    holding_days: int | None = None
    return_pct: float | None = None
    #: 持仓期间收盘价相对买入价的最大跌幅（≤0）
    max_drawdown_pct: float | None = None
    #: 持仓期间收盘价是否跌破计划止损位；没设止损时为 None
    stop_hit: bool | None = None
    #: 触发止损后是否真的在止损位或更低卖出；未触发 / 没平仓时为 None / False
    stop_executed: bool | None = None
    #: 未平仓 = True（`return_pct` 是浮动盈亏）
    open: bool = False
    latest_date: date | None = None
    #: 最新一根日线的**不复权**收盘价（持仓行显示「最新价」，与行情软件一致）
    latest_close: float | None = None
    #: 日线不够、算不出指标时的原因
    metrics_note: str | None = None
    #: 这只票的做 T 明细，按第一腿日期升序
    t_ops: list[TradeTRow] = Field(default_factory=list)
    t_count: int = 0
    #: 各条做 T 贡献的简单相加（每条都是相对各自底仓的百分比）
    t_contrib_pct: float | None = None
    #: 未完成的做 T 条数（缺第二腿）
    t_open_count: int = 0
    #: 含 T 收益 = `return_pct + t_contrib_pct`；`return_pct` 的原口径不动
    return_with_t_pct: float | None = None
    created_at: datetime
    updated_at: datetime


class TradeJournalOut(ApiModel):
    rows: list[TradeJournalRow] = Field(default_factory=list)


class TradeStatsRow(ApiModel):
    label: str
    trades: int = 0
    #: 已平仓 = 计入胜率 / 平均收益的笔数
    closed: int = 0
    open: int = 0
    win_rate: float | None = None
    avg_return: float | None = None
    avg_drawdown: float | None = None
    avg_holding_days: float | None = None


class TradeTStatsRow(ApiModel):
    """做 T 的分组成绩（按方向 / 按触发）。成功率只看**已完成**的。"""

    label: str
    count: int = 0
    completed: int = 0
    open: int = 0
    success_rate: float | None = None
    avg_net_pct: float | None = None
    #: 各条贡献的简单相加（每条相对各自底仓，跨票相加仅供参考）
    total_contrib_pct: float | None = None
    fly_count: int = 0
    avg_fly_pct: float | None = None


class TradeTStats(ApiModel):
    summary: TradeTStatsRow = Field(
        default_factory=lambda: TradeTStatsRow(label="全部做T")
    )
    by_direction: list[TradeTStatsRow] = Field(default_factory=list)
    by_trigger: list[TradeTStatsRow] = Field(default_factory=list)


class TradeStatsOut(ApiModel):
    summary: TradeStatsRow
    by_reason: list[TradeStatsRow] = Field(default_factory=list)
    by_sentiment: list[TradeStatsRow] = Field(default_factory=list)
    by_sector: list[TradeStatsRow] = Field(default_factory=list)
    #: 做 T 成绩（2026-10-21）；没有记录时 count 全 0
    t_stats: TradeTStats = Field(default_factory=TradeTStats)


class TradePlanIn(ApiModel):
    """新增 / 修改次日计划（2026-10-18 清单 #2）。"""

    # 长度上限（2026-11-01 审计 P2-2），同 `WatchlistIn`
    code: str = Field(..., max_length=16)
    name: str | None = Field(None, max_length=64)
    plan_date: date
    #: 过这个价买（买入价区的下限 / 触发价）
    buy_price: float
    #: 破这个价放弃
    stop_price: float
    note: str | None = Field(None, max_length=20000)
    # --- 计划闭环（FEAT-PLAN-LOOP）---
    #: 来源：形态 key / 悟道池 key / manual
    source: str | None = Field(None, max_length=64)
    source_name: str | None = Field(None, max_length=64)
    signal_date: date | None = None
    ref_price: float | None = None
    #: 买入价区上限；超过它不再追（可空 = 不设上限）
    buy_high: float | None = None
    target_price: float | None = None
    position_note: str | None = Field(None, max_length=20000)
    observe_only: bool = False
    #: 回填的实际买入价（填了就视为已执行）
    actual_price: float | None = None
    followed_plan: bool | None = None
    #: 偏差原因：追高 / 未等到 / 情绪误判 / 其它
    deviation: str | None = Field(None, max_length=64)


class TradePlanRow(TradePlanIn):
    id: int
    #: 日线核对结果：触发 / 未触发 / 放弃（破位）/ 同日触发并跌破 / 待验证 / 无日线…
    status: str
    #: 计划状态（落库）：observe / pending / executed / cancelled / expired
    plan_status: str | None = None
    plan_status_label: str | None = None
    #: manual = 用户手动改过；auto = 自动同步
    status_source: str | None = None
    #: 关联的交易日志（「记一笔」写回）
    journal_id: int | None = None
    journal_exit_price: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    #: 实际成交价：跳空高开时是开盘价（≥ 买点）；一字板买不进时为 null
    fill_price: float | None = None
    #: 触发后：计划日收盘相对买点
    day_close_pct: float | None = None
    max_favorable_pct: float | None = None
    max_adverse_pct: float | None = None
    #: 触发后未来 1/3/5 个交易日的收盘相对买点（还没有数据时为 null）
    next_1d_pct: float | None = None
    next_3d_pct: float | None = None
    next_5d_pct: float | None = None
    created_at: datetime
    updated_at: datetime


class TradePlanOut(ApiModel):
    rows: list[TradePlanRow] = Field(default_factory=list)


class PlanFromSignalIn(ApiModel):
    """从形态 / 悟道名单一键生成计划。"""

    code: str
    pattern: str
    #: 名单命中日；缺省取该形态最近一次命中
    signal_date: date | None = None
    #: 执行日；缺省 = 信号日的下一个交易日
    plan_date: date | None = None
    #: 已存在时是否覆盖价位（默认不覆盖，避免冲掉用户改过的计划）
    overwrite: bool = False


class PlanFromSignalOut(ApiModel):
    #: true = 新建；false = 该票当天已有计划，原样返回
    created: bool
    row: TradePlanRow


class PlanExecuteIn(ApiModel):
    """计划回填：实际买入价 + 是否按计划 + 偏差原因。"""

    actual_price: float
    followed_plan: bool = True
    deviation: str | None = None
    #: 成交日；缺省 = 计划日
    entry_date: date | None = None
    shares: int | None = None
    position_pct: float | None = None
    note: str | None = None


class PlanExecuteOut(ApiModel):
    row: TradePlanRow
    journal_id: int


class PlanStatusIn(ApiModel):
    """手动改计划状态；`status=null` 表示交回自动同步。"""

    status: str | None = None


class PlanStatsOut(ApiModel):
    """区间执行质量（FEAT-PLAN-LOOP D）。"""

    start: date
    end: date
    plans: int
    #: 参与执行率分母的条数（总数 − 仅观察）
    observable: int
    executed: int
    cancelled: int
    expired: int
    pending: int
    observe: int
    execution_rate: float | None = None
    followed: int
    follow_rate: float | None = None
    linked_journals: int
    closed: int
    win_rate: float | None = None
    avg_return_pct: float | None = None
    by_deviation: dict[str, int] = Field(default_factory=dict)
    note: str | None = None


class TradePlanSuggestion(ApiModel):
    code: str
    name: str | None = None
    #: watchlist / pattern
    source: str
    in_watchlist: bool = False
    pattern: str | None = None
    pattern_name: str | None = None
    buy_price: float | None = None
    stop_price: float | None = None
    #: 开盘红精选板块（该股最近一次涨停挂的题材；没涨停过就是空列表）。
    #: 与 `industry` **不是一套分类**：前者回答「做过什么题材」，后者回答「做什么生意」。
    sectors: list[str] = Field(default_factory=list)
    #: 同花顺三级行业路径（`电子-半导体-集成电路Ⅲ`），与形态页同源
    industry: str | None = None


class TradePlanSuggestionsOut(ApiModel):
    rows: list[TradePlanSuggestion] = Field(default_factory=list)


class StockResolveOut(ApiModel):
    """「名称 / 拼音首字母 / 代码 → 代码」的解析结果。

    交易日志的「名称」框失焦时调它，好让用户先写名字、代码自动带出。
    只查 `stock_basic`，**不算任何行情**（与 `/analysis/lookup` 的解析规则同一套）。
    """

    code: str
    #: 库里的标准名称；查不到（极少：6 位代码直接放行时可能不在 `stock_basic`）为 None
    name: str | None = None


class StockAnalysis(ApiModel):
    """个股分析页（`/api/analysis/lookup`）的返回：解析结果 + 阶段判定 + 旁证。

    「旁证」是原型那个框里「技术 / 新闻 / 基本面三面合议」的站内可做部分：
    技术面＝`phase`，基本面＝`industry`（做什么生意），题材/复盘＝`sectors` + 计数。
    **新闻另走一个接口**（`GET /api/stock/{code}/news`，东财口径）—— 它要出外网、还可能取不到，
    塞进这里会让整页一起等、一起失败。

    ⚠️ 三面是**并列参考，不做自动合议**（没有哪一步把它们综合成一个判断）——
    页面文案别再写成「合议」。
    """

    code: str
    name: str | None = None
    #: 判定用的那根日线是哪天（原型的框也会把日期显示出来）
    trade_date: date | None = None
    close: float | None = None
    pct_chg: float | None = None
    #: 阶段判定；日线不足 25 根时是 None
    phase: WudaoPhase | None = None
    #: 所属同花顺三级行业（「房地产-房地产-住宅开发」这种路径），做什么生意
    industry: str | None = None
    #: 最近一次涨停时挂的开盘红精选板块 —— 做过什么题材。只覆盖涨停过的票
    sectors: list[str] = Field(default_factory=list)
    #: 复盘关联：上过涨停池 / 上过龙虎榜的**天数**（不是行数，更不是历史累计）。
    #: ⚠️ 两个都是**在库里已有数据的天数内**数的（分母＝下面两个窗口天数），页面必须把
    #: 窗口一起显示，否则会被读成「这只票一辈子涨停 12 次」。
    #: ⚠️ 两个都按**去重交易日**数：`limit_pool` 主键含 `pool_type`、`lhb` 主键含 `reason`，
    #: 直接 `count(*)` 会把「同一天多个上榜原因」算成多次（实测库里 21236 行 `lhb` 里
    #: 有 2557 个「票-日」是多行、最多一天 6 行）。
    limit_up_count: int = 0
    lhb_count: int = 0
    #: `limit_pool` / `lhb` 两张表各自覆盖的交易日数（= 上面两个计数的分母窗口）。
    #: 两张表分开给，因为它们的窗口不一定一样（补数失败、某天缺采都会造成差异）。
    limit_up_days: int = 0
    lhb_days: int = 0


class StockProfile(BaseModel):
    code: str
    name: str | None
    in_watchlist: bool
    note: str | None
    latest: StockDailyRow | None
    # 本地缓存的日线覆盖
    day_count: int
    first_date: date | None
    last_date: date | None
    # 该股历史上过涨停池的日期，便于和复盘关联
    limit_up_dates: list[date]
    lhb_count: int
    #: 近 5 个交易日涨跌幅（百分数，如 6.31 表示 +6.31%）。
    #: 日线不足 6 根（次新股 / 刚缓存）时是 None —— 前端不显示这一格，不填 0
    pct_chg_5d: float | None = None
    # 下面四个来自 `stock_basic`（建池时随选股接口取回，覆盖全 A，见 8.68.13）。
    # ⚠️ 市值与市盈率是**按 asof 那天的价格算的快照**，读取时已按最新收盘价缩放；
    #    自由流通市值 / 实际换手率只用股本（慢变）+ 最新数据推，不需要缩放。
    #: 总市值（元）
    total_mv: float | None = None
    #: 自由流通市值（元）= 自由流通股 × 最新收盘价
    free_float_mv: float | None = None
    #: 实际换手率（百分数）= 成交量 ÷ 自由流通股。口径与 iFinD 自己返回的逐位相同
    actual_turnover: float | None = None
    #: 动态市盈率 = iFinD「预测市盈率」（按分析师预测净利润算，同花顺口径）
    pe_forecast: float | None = None
    #: 上面那几个指标的数据日（缩放基准日）。None = 没有这些数据
    total_mv_asof: date | None = None
    #: 悟道「阶段判定」（8 个标签 / 左侧压力 / 上影 / 计划）—— 日线不足 25 根时是 None
    phase: WudaoPhase | None = None


class StockThemeItem(BaseModel):
    """个股挂的一个题材，附带该板块最近一个交易日的表现。

    板块表现取自 `sector_daily` 的最新交易日 —— 个股题材本身不是按日的快照，
    所以只能给「最近一个交易日」的板块涨跌幅，不能声称是某天的。
    """
    concept: str
    # 能对上板块表时给板块代码；对不上（如「沪深300样本股」）为 null
    board_code: str | None
    pct_chg: float | None


class StockLimitRecord(ApiModel):
    """个股的一条涨停 / 炸板记录（全局研究侧栏的「涨停」Tab）。"""

    trade_date: date
    pool_type: str
    name: str | None
    pct_chg: float | None
    price: float | None
    consecutive: int | None
    seal_amount: float | None
    first_seal_time: str | None
    open_times: int | None


class StockThemes(BaseModel):
    code: str
    name: str | None
    # 上面的板块涨跌幅对应的交易日
    board_date: date | None
    themes: list[StockThemeItem]
    #: 被「身份 / 地域 / 业绩」类黑名单剔掉的标签（2026-10-21）。
    #: 正常有题材时前端不用它；`themes` 为空而这里非空时，页面显示「—」并在
    #: 悬浮提示里说明「仅身份/业绩标签：…」，而不是把这些标签当题材展示。
    suppressed: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- 个股研究依据


class StockResearchTheme(BaseModel):
    name: str
    sector_code: str | None
    taxonomy: str | None
    fetched_at: datetime | None
    #: CLOSE / PRIOR_DAY / SAME_DAY_UNKNOWN / LATER / POST_CLOSE_UNKNOWN / UNKNOWN /
    #: END_OF_DAY_FACT
    known_by: str


class StockResearchDaily(BaseModel):
    trade_date: date
    close: float | None
    pct_chg: float | None
    known_by: str = "CLOSE"


class StockResearchEndOfDayFact(BaseModel):
    """S5-A：没有首次入库时间的日终事实（只作复盘，不是可交易盘中信号）。"""

    daily: StockResearchDaily | None = None
    sentiment: dict[str, int | float | None] | None = None
    known_by: str = "END_OF_DAY_FACT"
    reason_code: str = "END_OF_DAY_FACT_NOT_AT_CUTOFF"
    note: str | None = None


class StockResearchCutoffKnown(BaseModel):
    """S4-A：有充分时间证明在 cutoff 已知、且质量满足来源规则的字段。"""

    previous_close_date: date | None
    #: UP / BROKEN / DOWN / NOT_IN_POOL / POOL_CONFLICT / UNKNOWN
    pool_status: str
    board_height: int | None
    #: 只含「来源可信 + 截止前已知」的成员池（不是数据库当前行的直接投影）
    observed_pool_membership: list[str]
    #: 三个池来源是否都在截止前可证明；false 时不得推断「不在其余池」
    pool_scope_complete: bool = True
    #: 有成员记录但未能在截止前证明的来源（up / broken / down）
    unconfirmed_pool_sources: list[str] = []
    #: 已废弃：来源质量不是时点事实，改用顶层 `source_quality`
    pool_quality: dict[str, str] = {}
    daily: StockResearchDaily | None
    #: 只含 PRIOR_DAY（观察日之前已取到）的题材
    themes: list[StockResearchTheme]
    #: 当前数据源无法证明盘后发布时间 → 恒为空，保留字段便于未来升级
    concepts: list[StockResearchTheme]
    sentiment: dict[str, int | float | None] | None


class StockResearchUnknownOrLater(BaseModel):
    """S4-A：`LATER / SAME_DAY_UNKNOWN / POST_CLOSE_UNKNOWN / UNKNOWN` 集合。"""

    themes: list[StockResearchTheme]
    concepts: list[StockResearchTheme]
    reasons: list[str] = []
    #: 截止前未能证明的池成员/冲突（后得或不可证明），绝不进已知区
    pool: dict | None = None


class StockResearchAsKnown(BaseModel):
    """**兼容字段**：已知子集（不含 LATER / 同日未知 / 盘后未知）。

    S4 起不再承载 `LATER` 题材；新代码请读 `at_cutoff_known`。
    """

    previous_close_date: date | None
    limit_status: str
    board_height: int | None
    observed_pool_membership: list[str]
    pool_scope_complete: bool = True
    unconfirmed_pool_sources: list[str] = []
    pool_quality: dict[str, str] = {}
    daily: StockResearchDaily | None
    themes: list[StockResearchTheme]
    concepts: list[StockResearchTheme]
    sentiment: dict[str, int | float | None] | None
    schema_version: str = "research-evidence-v3"
    subset_of: str | None = "at_cutoff_known"


class StockResearchOutcome(BaseModel):
    """D+1 后验；只供复盘，不反写 D 日依据。"""

    outcome_date: date | None
    status: str
    pct_chg: float | None
    close: float | None
    limit_up_again: bool | None
    #: 关键字段是否齐全（行存在 ≠ 字段有效）
    sample_valid: bool = False
    missing_fields: list[str] = []
    reason_code: str | None
    known_by: str = "FORWARD"


class StockResearchEvidence(BaseModel):
    claim: str
    source_table: str
    source_trade_date: date | None
    #: 本站写入时间（不等于上游发布时间）
    fetched_at: datetime | None
    #: 上游首次发布时间；无法证实时为 null，不虚构
    source_published_at: datetime | None = None
    #: 本站观察到这条证据的时间（有则填，无则 null）
    observed_at: datetime | None = None
    #: 时点判定的「最早可用时刻」= max(observed_at, published_at)；无法判定时为 null
    known_at: datetime | None = None
    #: 该证据对应的观察 cutoff 时刻（Asia/Shanghai，ISO 8601）
    cutoff_at: str | None = None
    known_by: str
    #: 来源完成性（与 known_by 的时点语义分开）
    evidence_quality: str | None = None
    #: 兼容旧字段，等同 evidence_quality
    quality: str
    reason_code: str | None
    is_forward_known: bool
    #: AT_CUTOFF_KNOWN / UNKNOWN_OR_LATER / FORWARD_OUTCOME，三桶互斥
    time_bucket: str
    summary: str | None = None


class WorkbenchOut(BaseModel):
    """S5-C：盘后主线研究工作台的聚合响应（只读研究，不生成交易信号）。"""

    model_config = ConfigDict(extra="allow")

    as_of: date
    data_as_of: date | None
    quality_version: str = "workbench-quality-v1"
    scope: dict
    sentiment: dict
    promotion: dict
    resonance: dict
    outcome: dict
    quality: dict
    pagination: dict
    rows: list[dict]
    stock_research: dict | None = None
    warnings: list[str] = []
    notes: list[str] = []


class SectorResonanceOut(BaseModel):
    """S4-C：板块 × 连板梯队 × D+1 的只读研究结果（附带逐券行）。"""

    model_config = ConfigDict(extra="allow")

    as_of: date
    member_snapshot_date: date | None
    outcome_date: date | None
    mode: str
    market: str
    total: int
    shown: int
    has_more: bool
    quality: dict
    coverage: dict
    pit: dict
    state_counts: dict[str, int]
    outcome: dict
    outcome_status: str
    by_state: dict
    rows: list[dict]
    warnings: list[str]
    notes: list[str]


class QualitySourceItem(BaseModel):
    """S4-B：单个数据源在某交易日的可信度快照（只读诊断）。"""

    model_config = ConfigDict(extra="allow")

    source: str
    trade_date: date | None
    status: str
    reason_codes: list[str] = []
    observed_rows: int = 0
    expected_rows: int | None = None
    observed_sectors: int | None = None
    expected_sectors: int | None = None
    completion_proof: bool = False
    latest_observation_date: date | None = None
    latest_valid_snapshot: date | None = None
    latest_attempt: dict | None = None
    note: str | None = None


class QualityOverviewOut(BaseModel):
    database: str | None
    quality_version: str = "data-quality-v2"
    as_of: date
    days: int
    window_start: date | None
    window_end: date | None
    sources: list[str]
    items: list[QualitySourceItem]
    #: 结构性依赖不可用（例如交易日历缺失）时的安全原因码
    structural_error: str | None = None


class QualityTimelineOut(BaseModel):
    database: str | None
    quality_version: str = "data-quality-v2"
    source: str
    days: int
    window_start: date | None
    window_end: date | None
    generated_at: datetime
    points: list[QualitySourceItem]


class StockResearchContextQuality(BaseModel):
    status: str
    reasons: list[str] = []


class StockResearchContextOut(BaseModel):
    code: str
    name: str | None
    requested_as_of: date | None
    resolved_trade_date: date
    data_as_of: date | None
    #: S5-A 时点协议版本
    evidence_version: str = "research-evidence-v3"
    pit_version: str = "research-evidence-v3"
    observation_date: date | None = None
    #: 当前只支持 CLOSE
    cutoff: str = "CLOSE"
    #: CLOSE 在系统内的明确时刻（观察日 15:00 Asia/Shanghai，ISO 8601）
    cutoff_at: str | None = None
    cutoff_label: str | None = None
    timezone: str = "Asia/Shanghai"
    #: S5 审查整改：naive 时间策略、cutoff 时刻与写入时间来源（可审计）
    time_policy: dict = {}
    #: 来源采集质量（当前审查元数据，不是 15:00 时点事实）
    source_quality: dict = {}
    #: 本轮只读展示，不进入任何策略/信号
    historical_signal_eligible: bool
    quality: StockResearchContextQuality
    at_cutoff_known: StockResearchCutoffKnown
    #: 没有首次入库时间的日终事实（只作复盘）
    end_of_day_fact: StockResearchEndOfDayFact | None = None
    unknown_or_later: StockResearchUnknownOrLater
    #: 兼容字段：已知子集（不含 LATER/同日未知/盘后未知/日终事实）
    as_known_on_day: StockResearchAsKnown
    later_outcome: StockResearchOutcome
    evidence: list[StockResearchEvidence]
    #: 三桶计数（机器可断言）
    evidence_counts: dict[str, int] = {}
    notes: list[str] = []


# ------------------------------------------------------------------ 复盘笔记


class NoteIn(BaseModel):
    # 长度上限（2026-10-10 加，理由同 WatchlistIn）：复盘笔记是自由文本，
    # 按「一天写满两屏」量级给 20000 字，正常写根本碰不到。
    market_view: str | None = Field(None, max_length=20000)
    next_plan: str | None = Field(None, max_length=20000)
    # --- 结构化（FEAT-JOURNAL-STRUCT）---
    mainlines: list[str] = Field(default_factory=list)
    mistake_tags: list[str] = Field(default_factory=list)
    good_tags: list[str] = Field(default_factory=list)
    watch_points: str | None = Field(None, max_length=5000)
    plan_ids: list[int] = Field(default_factory=list)


class NoteOut(ApiModel):
    trade_date: date
    market_view: str | None
    next_plan: str | None
    mainlines: list[str] = Field(default_factory=list)
    mistake_tags: list[str] = Field(default_factory=list)
    good_tags: list[str] = Field(default_factory=list)
    watch_points: str | None = None
    plan_ids: list[int] = Field(default_factory=list)
    updated_at: datetime | None


class NoteTagCount(ApiModel):
    tag: str
    count: int


class NoteSummaryOut(ApiModel):
    month: str
    notes: int
    mainlines: list[NoteTagCount] = Field(default_factory=list)
    mistakes: list[NoteTagCount] = Field(default_factory=list)
    goods: list[NoteTagCount] = Field(default_factory=list)
    #: 最近的观察点（最多 10 条）
    watch_points: list[str] = Field(default_factory=list)
    plan_links: int = 0


# ------------------------------------------------------------------ 形态选股


class PatternMeta(BaseModel):
    """形态清单的一项，给前端做分组筛选。"""

    key: str
    name: str
    group: str
    #: 实验态：默认在筛选条隐藏（扫描照跑，不删注册表）
    experimental: bool = False
    #: 对应的同花顺公式文件名（静态对照，见 `services.patterns.THS_MAP`）
    ths: str | None = None


class PatternHitItem(BaseModel):
    """一只票命中的某一个形态。"""

    pattern: str
    pattern_name: str
    group: str
    score: float
    # 突破价 / 支撑价等关键位，用于在 K 线图上画线
    key_levels: dict
    # 平台振幅、放量倍数等明细，用于解释「凭什么说它命中了」
    detail: dict


class PatternStockOut(BaseModel):
    """一只票的形态命中汇总 —— 列表页一行。

    一只票可能同时命中多个形态（如既创 120 日新高又回踩不破），归并成一行、
    多个标签。`score` 取其中最高分，作为排序依据。

    `avg_amount` / `total_mv` 来自**股票池**（`stock_universe`），是这只票的
    **属性**而不是信号当天的快照，所以从池子实时取、不冗余存进 `pattern_hit` ——
    池子外的票（日均成交额跌到门槛以下）这两项为 null。
    `close` / `pct_chg` / `amount` 相反，是逐日快照，必须随命中记录一起存下来。
    """

    code: str
    name: str | None
    trade_date: date
    #: 窗口模式（`/patterns/hits?days=N`）下这一轮**首次**命中的日期、以及这一轮持续了几个
    #: 交易日、最后一天是哪天。单日模式下 `run_days` 恒为 1、`last_date` 等于 `trade_date`。
    #:
    #: 为什么要这个：像「堆量上涨后缩量」这种**状态型**形态，只要量能天天创新低就会天天
    #: 命中（实测中红医疗连中 6 天），十天的名单里同一只票会占五六行。窗口模式把「同一只票
    #: 同一轮」合并成一条、日期显示首次那天（2026-10-14 用户要求）。
    run_days: int = 1
    last_date: date | None = None
    close: float | None
    pct_chg: float | None
    amount: float | None
    # 近 20 日日均成交额（元），判断「这个突破能不能承接我的仓位」
    avg_amount: float | None
    # 总市值（元），判断「是题材小票还是权重」
    total_mv: float | None
    # 该股所属的**开盘红精选板块**（2026-09-29 用户要求列在「代码 / 名称」后面）。
    #
    # ⚠️ 口径就是个股页「所属题材」那一个（`stock_concept`）—— 「这只票**最近一次
    # 涨停**是因为哪个板块」，**不是**「它属于哪些概念」。开盘红没有非涨停个股的板块
    # 归属接口（见设计文档 8.32.4），所以从未涨停过的票这里是**空**的。
    # 实测：最新命中日的 1973 只里 1466 只有（**74.3%**），池内整体 75.2%。
    # 取的是「该股出现过的最近一天」而不是「命中当天」—— 当天口径只有那几十只涨停股
    # 有值，等于整列空着。
    #
    # ⚠️ **接口这一层绝不拿行业或其他口径来顶**（空就是空，口径要干净）。
    # 页面上也是**两列/两行分开**，谁都不回落：悟道页与形态页是「板块」「行业」各一列，
    # 个股页是「精选板块」「所属行业」两行。
    # （2026-10-09 曾短暂试过「板块空时在悟道页回落显示行业」这一版，看过效果后
    #   用户改成「拆成两列」，于是回落的代码已撤掉 —— 别再加回来。）
    sectors: list[str] = []
    # 所属**同花顺行业**，来自 `stock_basic.industry`（2026-09-29 起由建池那条路顺手带回来，
    # 7 天一次、覆盖全 A）。
    #
    # ⚠️ 与上面的 `sectors` **不是一个口径**，不要合并成一列：
    # - 这个答「公司做什么生意」，值是**三级路径**（`房地产-房地产-住宅开发`），
    #   页面只显示第一级，完整路径放 tooltip；
    # - 上面那个答「最近一次涨停是因为哪个板块」，是开盘红精选板块（`地产链`）。
    # 英文名撞车（都叫 industry）是来源的锅：`limit_pool.industry` 也是同花顺行业，
    # 而开盘红那套在 `sectors` 里。
    industry: str | None = None
    #: 阶段判定（`services.patterns.classify_phase`）—— 与个股页／个股分析页同一个判据
    #: （取数壳 `services.stock_phase`）。2026-10-10 用户要求列在「代码 / 名称」后面。
    #:
    #: 只带 key 与中文标签：整块 `WudaoPhase` 有十几个字段，一屏几百行太重，而列表里
    #: 只显示一个词。**日线不足 25 根时为 None**（次新 / 刚缓存），页面按惯例显示「—」。
    phase: str | None = None
    phase_label: str | None = None
    #: 趋势模板（Minervini 八条）参考标签（2026-11-01）。
    #:
    #: `True` / `False` 是明确判定；**可用日线不足 250 根、或当天没有 `rps250` 时是 None**
    #: —— 「数据不够、不下结论」不能显示成 ✗（新股会被全部打错）。只对返回的行现算，
    #: 不是筛选条件；5 年回测未过 +1pp 决策线，只作人工二次筛选的参考。
    trend_template: bool | None = None
    score: float
    #: 量价因子分（0~100，**池内**分位加权：rev20 / illiq20 / amp20 = 0.30 / 0.30 / 0.40）。
    #:
    #: 只有 `order=factor` 时才算，其余情况是 None。⚠️ 它只回答「同一天这一批命中里
    #: 先看哪只」，不跨池比较，也**不是**「分越高越会涨」的预测（IC 报告 §7）。
    #: 算不出来的票（日线不足 20 根等）这里是 None，排序时排在最后。
    factor_score: float | None = None
    patterns: list[PatternHitItem]


class PatternHitsOut(BaseModel):
    """命中列表 + 截断信息（2026-10-22 加）。

    为什么要带上 `total` / `truncated`：以前接口只返回一个列表，调用方只能靠
    「条数正好等于上限」去猜有没有被截断（`days > 1` 的窗口模式下去重后尤其不准）——
    猜错就把「还有更多」当成「就这些」，页面也不会提示。现在由后端如实给出
    **截断前**的条数。
    """

    items: list[PatternStockOut]
    #: 应用 `limit` **之前**的条数（按票归并后）
    total: int
    #: `total > len(items)`，即这次返回的是被截断的前 `limit` 条
    truncated: bool


class PatternCount(BaseModel):
    pattern: str
    pattern_name: str
    group: str
    # 命中该形态的股票数
    stocks: int


class PatternSummary(BaseModel):
    """某日的形态命中概况，给首页面板与飞书简报用。"""

    trade_date: date | None
    total_hits: int
    total_stocks: int
    by_pattern: list[PatternCount]


class PatternTrackPoint(BaseModel):
    """循环里**第 `day` 个交易日**上的统计。

    ⚠️ **收益与比例都是百分数**（`mean=1.23` 表示 +1.23%、`up_pct=54.3` 表示 54.3%），
    不是 0~1 的比率 —— 免得前端再猜一次单位。
    """

    # 筛选后第几个交易日（1 起）
    day: int
    # 有完整数据的样本数（这一天该股没有行、或循环还没走到这一天时不计入）
    samples: int
    mean: float | None
    median: float | None
    # 上涨占比
    up_pct: float | None
    # 平均超额：各样本收益 − **它自己循环那天**的全市场平均
    excess: float | None
    # 跑赢当天全市场平均的比例
    beat_pct: float | None


class PatternTrackCohort(BaseModel):
    """一个循环：某个筛选日选出的前 N 只，以及它们之后每一天的表现。"""

    trade_date: date
    # 当天选出的只数（不足 `top` 就是那天命中总数不够）
    stocks: int
    # 这个循环已经能算到第几个交易日（= 已走完多少；`track_days` 就是走完了）
    progress: int
    # 长度 = `progress`：**没走到的日子不返回**，不编造数据。
    # 曲线上的峰 / 谷（最多浮盈、最深回撤）由前端从这里面取，接口不另存一份。
    points: list[PatternTrackPoint]


class PatternTrackSummary(BaseModel):
    cohorts_used: int
    # 逐循环样本合计（同一只票重复上榜会重复计）
    stocks: int
    # 去重后的只数
    unique: int
    first_date: date | None
    last_date: date | None


class PatternTrackOut(BaseModel):
    cohorts: int
    track_days: int
    top: int
    summary: PatternTrackSummary
    # 所有循环在同一个「第 n 个交易日」上摊平的统计 —— 表格底部的「合计」行用
    average: list[PatternTrackPoint]
    days: list[PatternTrackCohort]


class PatternTrackStock(BaseModel):
    """明细表里的一只票。"""

    code: str
    name: str | None
    score: float
    # 之后第 1..track_days 个交易日的**当日涨跌幅**（百分数，1.23 = +1.23%）。
    # ⚠️ 是**每天的涨跌幅**，不是从筛选日起算的累计；该股那天没有行情行时为 null
    pct: list[float | None]


class PatternTrackDetail(BaseModel):
    """某个循环选中的票的逐日明细。"""

    trade_date: date
    top: int
    track_days: int
    # 已经走到第几个交易日（0 表示还没走到任何一天）
    progress: int
    # 每一列对应的实际交易日，与每行 `pct` 一一对应（给表头做提示用）
    days: list[date]
    rows: list[PatternTrackStock]


# ------------------------------------------------------------------ 资金面


class MarginSnapshot(BaseModel):
    """单个市场的两融快照，**单位元**。"""

    financing_balance: float | None  # 融资余额
    financing_buy: float | None  # 融资买入额
    securities_balance: float | None  # 融券余额


class FuturesNetShort(BaseModel):
    """一个股指期货品种的净空（手）：中信期货与主要玩家各一套。"""

    variety: str  # IF / IC / IH / IM
    name: str  # 沪深300 / 中证500 / 上证50 / 中证1000
    # 主要玩家 = 前 20 席位合计
    net_short: int
    change: int  # 当日变化：正 = 加空，负 = 减空
    # 中信期货单席位
    citic_net_short: int
    citic_change: int


class FundFlowOverview(BaseModel):
    """资金面总览（当日）。所有金额单位：元。"""

    trade_date: date
    # 两融数据**实际所属**的交易日，可能早于 `trade_date`（见 api/funds._latest_complete_margin_day）：
    # 两融由交易所各自发布、iFinD 常要次日才给全，页面顶部的日期却是「最新情绪日」。
    # 前端必须把它标出来，否则会把昨天的两融读成今天的。没有可用数据时为 None。
    margin_date: date | None
    sh: MarginSnapshot | None
    sz: MarginSnapshot | None
    # 两市合计。**两市都有数时才给** —— 深市常比沪市晚一天（实测），
    # 只有一个市场时相加会把「待披露」误报成「归零」
    financing_total: float | None
    financing_buy_total: float | None
    # 与上一交易日相比的融资余额变化（同口径，两边齐全才算）
    financing_change: float | None
    # 沪深股通**成交总额**。⚠️ 官方 2024-08 起不再披露买卖方向，
    # 所以这里没有「净流入」—— 只有活跃度
    hsgt_turnover: float | None
    hsgt_turnover_prev: float | None
    # 龙虎榜机构席位净买额合计（按代码去重后相加）
    institution_net: float | None
    institution_count: int
    # ETF 净申赎估算（份额变化 × 收盘价）。缺上一日数据时为 None
    etf_net_inflow: float | None
    # 期指前 20 净空（2026-10-19 加）。中金所约 16:00 才发布，这里取**最近一份**，
    # `futures_date` 就是它的日期 —— 可能早于 `trade_date`
    futures_date: date | None
    futures_net_short: list[FuturesNetShort]
    # 大盘主力净流入 = 全市场 DDE 主力净流入额之和（iFinD 口径，元）。
    # 负数 = 净流出；`_prev` 用于算「较上日」
    main_net_inflow: float | None
    main_net_inflow_prev: float | None


class FundsSeries(BaseModel):
    """两融与北向成交额的走势。"""

    dates: list[date]
    financing_balance: list[float | None]
    financing_buy: list[float | None]
    hsgt_turnover: list[float | None]
    # 该日两市数据是否齐全。不齐的日子上面两个序列是 None，
    # 前端据此断开曲线，而不是画成 0
    financing_complete: list[bool]


class FuturesSeries(BaseModel):
    """期指前 20 净空的走势（手）：四个品种各一条 + 四品种合计。

    ⚠️ `futures_position` 从 2026-10-16 才开始采，早期日期给 `None`（前端断线），
    不要当成 0 —— 那会把「没数据」画成「净空归零」。
    """

    dates: list[date]
    if_net: list[int | None]
    ic_net: list[int | None]
    ih_net: list[int | None]
    im_net: list[int | None]
    #: 当天四个品种都齐才给合计，否则 None（避免画出一条只含部分品种的假曲线）
    total: list[int | None]


class EtfFlowItem(BaseModel):
    code: str
    name: str | None
    close: float | None
    pct_chg: float | None
    amount: float | None  # 成交额（元）
    shares: float | None  # 当日份额（份）
    share_delta: float | None  # 份额变化（份），正数 = 净申购
    net_inflow: float | None  # 净申赎估算（元）


class EtfFlowBoard(BaseModel):
    trade_date: date
    prev_date: date | None = None
    has_prev: bool
    items: list[EtfFlowItem]


class EtfIndustryItem(BaseModel):
    """一个行业 / 主题分类下的 ETF 汇总。

    **没有合计份额变化**：份额单位是「份」，不同 ETF 每份净值差几个数量级，
    相加出来的数字没有任何含义。能加的是金额 —— 净申赎与成交额。
    """

    category: str
    fund_count: int
    net_inflow: float | None  # 该分类净申赎合计（元）
    amount: float | None  # 该分类成交额合计（元）
    pct_chg: float | None  # 成交额加权平均涨跌幅
    # 该分类下的 ETF 明细，只给前几只（按净申赎降序），全量交给「按单只」视图
    funds: list[EtfFlowItem]


class EtfIndustryBoard(BaseModel):
    trade_date: date
    prev_date: date | None = None
    has_prev: bool
    items: list[EtfIndustryItem]


class InstitutionItem(BaseModel):
    code: str
    name: str | None
    close: float | None
    pct_chg: float | None
    buy_count: int | None
    sell_count: int | None
    buy_amount: float | None
    sell_amount: float | None
    net_amount: float | None
    reason: str | None
    #: 开盘红精选板块（该股最近一次涨停因哪个题材；没涨停过就是空列表）
    sectors: list[str] = []
    #: 同花顺三级行业路径（`电子-半导体-集成电路Ⅲ`），与 `sectors` 不是一套分类
    industry: str | None = None


class InstitutionBoard(BaseModel):
    trade_date: date
    items: list[InstitutionItem]
    # 去重后的股票数（原始行数会因「多条上榜原因」更多）
    total: int


class DdeItem(BaseModel):
    code: str
    name: str | None
    # 收盘价与涨跌幅来自日线（`stock_daily`）。它只覆盖「流动性池 + 池外涨停」，
    # 所以池外那部分票这两列是空 —— 空的照实显示「—」，不要用 0 顶替
    close: float | None
    pct_chg: float | None
    # 5日DDE（元）。与个股页那一栏是**同一个数**（同一张表、同一口径，实测一致）
    dde: float | None
    #: 开盘红精选板块（该股最近一次涨停因哪个题材；没涨停过就是空列表）
    sectors: list[str] = []
    #: 同花顺三级行业路径，与 `sectors` 不是一套分类
    industry: str | None = None


class DdeBoard(BaseModel):
    trade_date: date
    items: list[DdeItem]
    # 当天**有 DDE 的票数**，不是全市场只数 —— 来源在收盘后逐步发布，
    # 当天 18 点前后大约只覆盖七成（见设计文档 8.44/8.46）
    total: int


# --------------------------------------------------------------- 会员与登录
#
# 见设计文档 §8.69。密码永远不出现在任何响应里（连哈希也不给）。


class RegisterIn(BaseModel):
    # 长度上限（2026-10-10 加）：这些入参以前完全没有上限，而 `hash_password` 对超长
    # 输入照样跑满 scrypt —— 一个几十 MB 的「密码」就是一次白送的 DoS。
    # 口令给 128（远比正常口令宽），用户名与 `api/auth.USERNAME_MAX` 对齐。
    invite_code: str = Field(..., max_length=64)
    username: str = Field(..., max_length=32)
    password: str = Field(..., max_length=128)


class LoginIn(BaseModel):
    username: str = Field(..., max_length=32)
    password: str = Field(..., max_length=128)


class PasswordIn(BaseModel):
    old_password: str = Field(..., max_length=128)
    new_password: str = Field(..., max_length=128)


class MeOut(ApiModel):
    """「我是谁」—— 前端启动时问一次，用来决定显示什么、能不能进数据管理页。"""

    id: int
    username: str
    is_admin: bool


class InviteIn(BaseModel):
    # 长度 / 数量上限（2026-10-11 加）：以前两者都没有上限，一个管理员请求就能塞超长 note
    # 或让循环次数失控。note 按「人写得出来的量」给 2000；count 由 admin 侧再夹到 20。
    note: str | None = Field(None, max_length=2000)
    # 一次生成几个。发一群人时省得点很多次。
    # 上限写死 20（2026-11-04）：以前这里是 1000、再在 admin 里静默夹到 20，
    # 用户填 50 只会拿到 20 个码却看不到任何提示 —— 现在直接 422。
    count: int = Field(1, ge=1, le=20)


class InviteOut(ApiModel):
    code: str
    note: str | None
    created_at: datetime
    used_by: int | None
    # 用掉它的那个人的用户名（列表里直接看得懂，不用再去对 id）
    used_by_name: str | None = None
    used_at: datetime | None
    disabled_at: datetime | None


class MemberOut(ApiModel):
    id: int
    username: str
    is_admin: bool
    created_at: datetime
    # 「最近访问」—— 任何带会话的请求都会按 1 小时节流刷新（见 models.AppUser.last_seen_at）。
    # ⚠️ 不要理解成「最近登录」：会话是滑动续期的，会员可以一直不重新登录。
    last_seen_at: datetime | None
    disabled_at: datetime | None
    # 他是拿哪个邀请码进来的（来源可追）
    invite_code: str | None = None


class ResetPasswordIn(BaseModel):
    # 上限必须与 `LoginIn.password` **一致**（都是 128）：否则管理员能重置出一个超长密码，
    # 而登录入口在 128 就把它拒了 —— 那个账号从此永远登不进去（2026-10-11 加）。
    new_password: str = Field(..., max_length=128)


class DisabledIn(BaseModel):
    disabled: bool


# ------------------------------------------------------------------ 竞价强度
#
# 数据来自 `auction_snapshot`（腾讯批量行情，逐分钟采样），见 `jobs/collect_auction.py`。
# ⚠️ 参考图里那张表还有 净额 / 承接强度 / 北向 / 人气排名 几列，这些**数据源层面拿不到**
#（北向净流入 2024-08 起已停止披露；承接强度是外部工具专有指标），本站一律不编。


class AuctionRow(ApiModel):
    """一只票的集合竞价快照（9:25 竞价结果 + 昨日连板数）。"""

    code: str
    name: str | None
    price: float | None  # 竞价成交价（= 当日开盘价）
    pre_close: float | None
    pct_chg: float | None  # 竞价涨幅（%）
    # 今开。⚠️ 它与 `price` **恒等**（A 股开盘价 = 集合竞价成交价），所以**不提供**
    # 「开盘涨幅」—— 那一项与 `pct_chg` 恒等，留着只是重复（2026-10-12 撤）
    open: float | None
    amount: float | None  # 竞价成交额（元）
    volume: float | None  # 竞价成交量（股）
    turnover: float | None  # 竞价换手率（%）
    volume_ratio: float | None  # 竞价量比
    float_mv: float | None
    total_mv: float | None
    limit_up: float | None
    limit_down: float | None
    # 昨日连板数（当日 9:25 时今日的池还没有）。非涨停股为 None
    consecutive: int | None = None
    # **竞价量比（自算）**：当日竞价成交量 ÷ 前 5 个交易日的竞价成交量均值。
    # 口径取自同花顺对「竞价量比」的定义；历史不足 3 天时留空（我们的采样从
    # 2026-10-12 才开始，前几天必然是空的）。见 `api/auction._auction_ratios`。
    auction_ratio: float | None = None
    # --- 派生指标（见 api/auction._metrics）---
    #: **竞价价格波动率（%）** = 9:15–9:26 竞价最高价与最低价之差 ÷ 昨收。
    #: 高开但波动极小 = 资金一致性强；上下大幅波动 = 分歧大、开盘易跳水。
    amplitude: float | None = None
    #: **自由流通市值（元）** = 自由流通股 × 竞价价（同花顺自由流通口径）
    free_float_mv: float | None = None
    #: **真实竞价换手（%）** = 竞价量 ÷ 自由流通股。普通换手率的分母含大量不动的筹码，会低估
    free_turnover: float | None = None
    #: **竞价成交额占比（%）** = 竞价额 ÷ 昨日全天成交额。绝对金额在大/小盘之间不可比
    amount_ratio: float | None = None
    #: **竞价涨幅排名**：全市场位次（1 起、并列同名次）
    rank: int | None = None
    #: **板块内（同花顺行业）竞价涨幅排名**
    industry_rank: int | None = None
    #: **昨日是否炸板**（昨日在炸板池里）。与 `consecutive`（昨日涨停池的连板数）互斥
    prev_broken: bool = False
    #: **昨日全天换手率（%）**
    prev_turnover: float | None = None
    #: **未匹配量差（委差，单位「股」）** = 委买总量 − 委卖总量，取竞价终值。
    #: 正 = 未匹配的买盘更多。⚠️ 腾讯竞价时段是否填这个字段尚未核实，可能恒为空
    committee_diff: float | None = None
    #: **9:20 撤单率（%）** = (9:20 涨停/跌停价上的挂单量 − 9:21 的) ÷ 9:20 的 × 100。
    #: 9:20 之后不能撤单，撤得越少越真；**负值**表示挂单还在增加。只在两帧都取到挂单量时有值
    cancel_rate: float | None = None
    #: **封成比（%）** = 涨停价上的封单额 ÷ 自由流通市值。只在**竞价就封在涨停价上**时有值
    #: （打板核心指标：>1% 较强、>3% 超强）
    seal_ratio: float | None = None
    #: **开盘后涨幅（%）** = 9:31 现价 ÷ 昨收 − 1。判断高开之后是**站住了还是被砸**。
    #: ⚠️ 由 9:31 的补采帧提供，该帧上线（2026-10-12 之后）的日子才有；之前为空
    post_open_pct: float | None = None
    #: **自由流通盘占比（%）** = 自由流通市值 ÷ 总市值。越低越容易被资金控盘，
    #: 那种票的竞价异动参考性要打折扣
    free_float_ratio: float | None = None


class AuctionSummary(BaseModel):
    """竞价强度的**市场级**概览（页面顶部那条情绪带）。

    与主表不同：这里的口径**不受筛选 / 截断影响**，一律按全市场算。
    """

    trade_date: date
    #: 上一交易日（按交易日历）
    prev_trade_date: date | None = None
    #: 昨日涨停家数
    prev_limit_count: int = 0
    #: **短线情绪温度计**：昨日所有涨停股今日的**平均竞价涨幅（%）**。
    #: >2% 情绪亢奋（高开的胜率与溢价都高）；<0 退潮期（个股竞价再好看也易炸板）
    prev_limit_avg_pct: float | None = None
    #: 昨日连板梯队。⚠️ 竞价是**盘前**，今日的梯队还不存在，所以这里看的是**昨日**结构
    prev_board_1: int = 0
    prev_board_2: int = 0
    prev_board_3plus: int = 0
    prev_max_board: int = 0
    #: 全市场竞价涨跌家数（按竞价涨幅）
    up_count: int = 0
    down_count: int = 0
    flat_count: int = 0
    #: **竞价即涨停**家数（竞价价 ≥ 涨停价）
    limit_count: int = 0


class AuctionListOut(BaseModel):
    trade_date: date
    total: int  # 当日有竞价数据的全市场只数（不受筛选 / 截断影响）
    shown: int  # 本次实际返回的行数
    rows: list[AuctionRow]
    #: 市场级概览（情绪带）。当日没有竞价数据时为 None
    summary: AuctionSummary | None = None


class AuctionBoardItem(BaseModel):
    """一个**同花顺行业（最后一级）**的竞价强度汇总。

    ⚠️ 与页面上「开盘红板块」不是同一套分类：那个只覆盖涨停股，没法给全市场分组，
    所以板块聚合只能用同花顺行业（`stock_basic.industry`，全 A 都有）。
    """

    industry: str
    count: int  # 该行业的只数
    avg_pct: float | None  # 平均竞价涨幅（%）
    amount: float | None  # 竞价成交额合计（元）
    limit_count: int  # **竞价即涨停**的家数（竞价价 ≥ 涨停价，不是收盘是否涨停）


class AuctionBoardsOut(BaseModel):
    trade_date: date
    items: list[AuctionBoardItem]


class AuctionAnomalyRow(ApiModel):
    """竞价异动的一只票（P0-A）。

    金额单位一律**元**；`pct_change_after_auction` 的单位是**百分点**，
    计算式为 `post_open_pct - auction_pct`，不是成交额变化。
    """

    trade_date: date
    prev_trade_date: date | None
    code: str
    name: str | None
    industry: str | None
    concept: str | None
    #: 题材来源（目前只有开盘啦精选板块时为 "开盘啦"）
    concept_source: str | None
    #: 题材快照日期（只使用观察日**之前**的快照，P2-01）
    concept_as_of: str | None
    #: 昨日状态：limit_up / broken / failed_relay / None
    prev_limit_status: str | None
    #: 昨日连板高度（断板股为断板前的高度）
    prev_board_height: int | None
    #: 0926 竞价终值
    auction_price: float | None
    auction_pct: float | None
    #: 0926 帧的累计成交额（元）
    auction_amount: float | None
    #: 昨日全天成交额（元，来自上一交易日日线）
    yesterday_amount: float | None
    #: 竞价金额 ÷ 昨日全天成交额（%）
    auction_amount_ratio: float | None
    #: 0931 开盘后价格
    post_open_price: float | None
    post_open_pct: float | None
    #: 9:25→9:31 涨幅变化（百分点）= post_open_pct - auction_pct
    pct_change_after_auction: float | None
    #: 实际采用的帧（0926 / 0931），缺帧为 None
    auction_frame: str | None
    post_open_frame: str | None
    #: 竞价终值质量（VALID / NO_QUOTE / FRAME_MISSING / STALE_QUOTE /
    #: SOURCE_TIME_UNKNOWN / INCOMPLETE）
    auction_quality_status: str
    #: 开盘承接质量（VALID / PENDING / NO_QUOTE / FRAME_MISSING /
    #: SOURCE_TIME_UNKNOWN / INCOMPLETE）
    post_open_quality_status: str
    #: 完整观测质量：只有竞价与承接都 VALID 才是 VALID；承接未到为 PENDING
    data_quality_status: str
    quality_reasons: list[str] = []


class AuctionAnomalyGroup(BaseModel):
    """一个分类的样本数与有效数据数（轻量摘要）。

    `total` 是**分类候选数**，不等于当日已有竞价记录数；
    竞价有效数 / 承接有效数 / 全完整数分别统计，不能互相冒充。
    """

    group: str
    label: str
    total: int
    #: 兼容旧字段：等于 fully_valid_count
    valid: int
    auction_valid_count: int = 0
    post_open_valid_count: int = 0
    fully_valid_count: int = 0
    quality_status: str
    quality_reasons: list[str] = []


class AuctionAnomalyFrame(BaseModel):
    """一条 `auction_frame` 采集证据。"""

    scheduled_frame: str | None = None
    frame_kind: str | None = None
    late: bool = False
    actual_started_at: str | None = None
    source_quote_time: str | None = None
    source_quote_time_min: str | None = None
    raw_source_quote_time_min: str | None = None
    raw_source_quote_time_max: str | None = None
    requested_codes: int = 0
    returned_codes: int = 0
    valid_codes: int = 0
    dropped_old_quote: int = 0
    dropped_stale_quote: int = 0
    dropped_newer_quote: int = 0
    dropped_unknown_quote: int = 0
    source_time_unknown: int = 0
    source_time_unknown_count: int = 0
    source_time_unknown_codes_truncated: bool = False
    dropped_old_codes_truncated: bool = False
    dropped_stale_codes_truncated: bool = False
    dropped_newer_codes_truncated: bool = False
    dropped_unknown_codes_truncated: bool = False
    failed_batches: int = 0
    total_batches: int = 0
    written_codes: int = 0
    already_covered_codes: int = 0
    ignored_not_newer_codes: int = 0
    fetch_requested_codes: int = 0
    eligible_existing_codes: int = 0
    raw_returned_codes: int = 0
    missing_quote_codes: int = 0
    filtered_out_codes: int = 0
    coverage_ratio: float | None = None
    coverage_status: str | None = None
    quote_times_count: int = 0
    noop: bool = False
    status: str | None = None
    reason: str | None = None
    elapsed_ms: int = 0
    #: 最近一次尝试（可能是失败/跳过）的诊断信息，与 `status`（有效数据来源）分开
    last_attempt_status: str | None = None
    last_attempt_reason: str | None = None
    last_attempt_started_at: str | None = None
    last_attempt_failed: bool = False
    #: 本次质量结论采用的**有效数据**日志状态（ok / partial / None）
    last_effective_status: str | None = None


class AuctionAnomalyQuality(BaseModel):
    """日期级竞价数据质量。"""

    #: NOT_COLLECTED / SOURCE_UNAVAILABLE / INCOMPLETE / VALID
    status: str
    reasons: list[str] = []
    #: 诊断提示：不降级日期质量（如「最近一次尝试失败，但有效数据仍在」）
    warnings: list[str] = []
    frames: list[AuctionAnomalyFrame] = []
    auction_count: int = 0
    #: 有 0926 竞价终值的只数
    result_count: int = 0
    #: 有 0931 开盘后价格的只数
    post_open_count: int = 0
    auction_coverage_ratio: float | None = None
    auction_coverage_status: str | None = None
    post_open_coverage_ratio: float | None = None
    post_open_coverage_status: str | None = None


class AuctionAnomalyOut(BaseModel):
    trade_date: date
    prev_trade_date: date | None
    group: str
    sort: str
    order: str
    limit: int
    total: int
    shown: int
    rows: list[AuctionAnomalyRow]
    groups: list[AuctionAnomalyGroup]
    quality: AuctionAnomalyQuality


class IndexValuationItem(BaseModel):
    """一个核心指数的当前估值与近 10 年分位。

    分位是**中位秩**（0 = 历史最低、100 = 历史最高），窗口内约 500 个周频采样点；
    样本不足 20 个点时给 None（页面显示「—」），不填 0。
    """

    code: str
    name: str
    #: 该指数最后一个采样日（周频，可能比其它指数晚/早几天）
    as_of: date | None
    pe_ttm: float | None
    pe_pct: float | None
    pb: float | None
    pb_pct: float | None
    #: PE 分位对应的温度档：极冷 / 偏冷 / 正常 / 偏热 / 极热
    tone: str | None
    #: 分位窗口里**实际**有几年数据（科创50 这类新指数不足 10 年，页面要如实显示）
    sample_years: float | None


class ValuationSummaryOut(BaseModel):
    """核心指数估值总览。"""

    as_of: date | None
    #: 分位窗口（自然日）。页面要如实写「近 N 年」，别写成「历史分位」
    window_days: int
    #: A 股估值温度 = 各核心指数 PE 分位的中位数（0-100）
    market_pct: float | None
    market_tone: str | None
    items: list[IndexValuationItem]


class ValuationPointOut(BaseModel):
    day: date
    pe_ttm: float | None
    pb: float | None


class ValuationSeriesOut(BaseModel):
    code: str
    name: str
    window_days: int
    points: list[ValuationPointOut]


class AdvanceDeclineBucket(BaseModel):
    """涨跌分布的一档。区间按「左开右闭」，与前端柱子的顺序一致。"""

    label: str
    lower: float | None
    upper: float | None
    count: int


class AdvanceDeclineOut(BaseModel):
    """全 A 涨跌分布（按当日涨跌幅分档 + 平均/中位数）。"""

    trade_date: date
    total: int
    up: int
    down: int
    flat: int
    avg_pct: float | None
    median_pct: float | None
    buckets: list[AdvanceDeclineBucket]


class RpsRowOut(BaseModel):
    """RPS 榜的一行：区间涨幅 + 它在全市场里的分位 + 当天的形态/标签。"""

    code: str
    name: str | None
    close: float | None
    pct_chg: float | None
    #: 区间涨幅（%，用日涨跌幅复利），None = 窗口内可用天数不足
    ret50: float | None
    ret120: float | None
    ret250: float | None
    #: 横截面分位（0-100，中位秩）
    rps50: float | None
    rps120: float | None
    rps250: float | None
    #: 当天命中的**突破类**形态中文名（只列 `BREAKOUT_KEYS`）
    hits: list[str] = []
    #: `一线红` / `三线红` / `掉队`
    tags: list[str] = []
    #: 收盘距近 250 日最高收盘的百分比（≤ 0）
    off_high_pct: float | None = None
    #: 行业末段
    industry: str | None = None
    #: 量价因子分（0~100，仅 `order=factor` 时计算）
    factor_score: float | None = None
    #: 入选原因（任务书 §5.4）：每项一个 dict，只给事实值和是否通过
    reasons: list[dict] = []


class IndustryCountOut(BaseModel):
    """强势行业的一档：一级行业名 + 只数。"""

    industry: str
    count: int


class RpsOut(BaseModel):
    trade_date: date | None
    rows: list[RpsRowOut]
    #: 返回行里各一级行业的只数，取前 5
    industry_top: list[IndustryCountOut] = []
    #: 评估口径："full_market" = 全市场完整筛选 / "top_n" = 强度前 N 只筛选
    selection_scope: str = "full_market"
    #: top_n 模式下的 N 值（full_market 时为 None）
    selection_cap: int | None = None
    #: 进入最终截断前的候选数（语义透明化）
    evaluated_count: int | None = None


class FirstBoardRowOut(BaseModel):
    """首板一进二候选的一行。金额单位：元（前端自己换算成亿）。"""

    code: str
    name: str | None
    pct_chg: float | None
    price: float | None
    first_seal_time: str | None
    last_seal_time: str | None
    open_times: int | None
    float_mv: float | None
    amount: float | None
    turnover: float | None
    seal_amount: float | None
    #: 封单额 ÷ 流通市值（%），越大封得越厚
    seal_ratio: float | None
    #: 封单额 ÷ 当日成交额（%）：成交额很小的板，封单占比再高也可能没承接
    seal_to_amount: float | None
    industry: str | None
    #: 当日同题材（精选板块）涨停家数最多的那个板块，以及它的家数
    theme: str | None
    theme_count: int
    #: D 之前 10 个交易日涨停次数（0 = 真首板）
    recent_limit_ups: int
    #: 涨停当天的封板形态：`一字` / `T字` / None
    board_shape: str | None
    #: 在 `theme` 里按首封时间的排名（1 = 该题材最早封板），分母是 `theme_count`
    theme_rank: int | None
    #: 第二热题材（悬停显示）
    theme2: str | None
    theme2_count: int
    #: 综合排序分（0~100）＝题材家数 / 封单比 / 首封早晚的当日候选内分位加权
    score: float
    #: 量价因子分（0~100，仅 `order=factor` 时计算）：rev20 / illiq20 / amp20 的池内分位加权
    factor_score: float | None = None


class FirstBoardOut(BaseModel):
    trade_date: date | None
    #: 本次实际使用的筛选条件（金额单位：亿），页面照原样展示，避免条件漂移
    conditions: dict
    rows: list[FirstBoardRowOut]


class FirstBoardTrackDayOut(BaseModel):
    """首板次日验证的一天。收益都是**百分数**（1.23 表示 +1.23%）。

    口径（2026-10-28 用户拍板）：`open_premium_mean` = T+1 开盘 ÷ T 日收盘 − 1；
    `close_ret_mean` = T+1 收盘 ÷ **T+1 开盘** − 1（买入价是 T+1 开盘）。
    """

    trade_date: date
    next_date: date | None
    candidates: int
    promoted: int
    open_premium_mean: float | None
    close_ret_mean: float | None
    #: 一字涨停买不进 / 次日没有日线（停牌或未采）
    unbuyable: int
    no_quote: int
    #: `ok` = 已验证；`pending` = 次日日线还没到
    status: str


class FirstBoardTrackOut(BaseModel):
    """首板候选的次日表现汇总（按当前筛选条件滚动统计）。"""

    trade_date: date | None
    conditions: dict
    #: 已验证 / 待验证的天数
    verified_days: int
    pending_days: int
    #: 样本 = 有次日日线、且买得到的候选
    samples: int
    candidates: int
    promoted_rate: float | None
    open_premium_mean: float | None
    open_premium_median: float | None
    close_ret_mean: float | None
    close_ret_median: float | None
    big_loss_rate: float | None
    limit_down_rate: float | None
    unbuyable_rate: float | None
    no_quote: int
    days: list[FirstBoardTrackDayOut]


class RpsTrackDayOut(BaseModel):
    trade_date: date
    picks: int
    ret1: float | None
    ret5: float | None
    excess1: float | None
    excess5: float | None
    status: str


class RpsTrackStatOut(BaseModel):
    #: 参与统计的天数（`rps_daily` 只存跑过的日子，可能少于请求的 days）
    days: int
    #: 平均收益 / 平均超额（%）
    mean: float | None
    excess: float | None


class RpsTrackOut(BaseModel):
    """RPS 榜前 N 只的 1 / 5 日表现（与形态跟踪同一套等权基准）。"""

    trade_date: date | None
    days: int
    verified_days: int
    samples: int
    ret1: RpsTrackStatOut
    ret5: RpsTrackStatOut
    rows: list[RpsTrackDayOut]


class SectorRpsRowOut(BaseModel):
    """板块强度榜的一行。涨幅与分位都是**板块指数**口径（不是个股平均）。"""

    code: str
    name: str | None
    ret5: float | None
    ret20: float | None
    rps5: float | None
    rps20: float | None
    member_count: int | None
    leader_name: str | None
    leader_pct_chg: float | None
    net_inflow: float | None


class SectorMemberRowOut(BaseModel):
    """板块成分股的一行。行情取自成分快照（开盘红口径），不是现算日线。"""

    code: str
    name: str | None
    close: float | None
    pct_chg: float | None
    amount: float | None
    turnover: float | None
    #: 开盘红精选板块（该股最近一次涨停挂的题材），与 `industry` 不是一套分类
    sectors: list[str] = []
    #: 同花顺三级行业路径（`电子-半导体-集成电路Ⅲ`）
    industry: str | None = None


class SectorMembersOut(BaseModel):
    """点开 RPS 榜里的板块时看到的成分股名单。"""

    #: 实际取到快照的那一天。`sector_member` 只有快照、没有历史回补，
    #: 点一个很旧的日期会回落到最近一次，**必须把日期回给页面**，否则会误读成当天的名单。
    trade_date: date | None
    sector_code: str
    rows: list[SectorMemberRowOut] = []


class SectorRpsOut(BaseModel):
    trade_date: date | None
    #: `kph_selected` 精选板块 / `kph_industry` 行业，**两个口径不可混比**
    taxonomy: str
    rows: list[SectorRpsRowOut]


class SectorTrackDayOut(BaseModel):
    trade_date: date
    accepted: int
    ret5: float | None
    excess5: float | None
    ret20: float | None
    excess20: float | None
    status: str


class SectorTrackStatOut(BaseModel):
    samples: int
    mean: float | None
    excess: float | None


class SectorTrackOut(BaseModel):
    """板块动量延续性：买 RPS 最高的几个板块 vs 全部板块平均。"""

    trade_date: date | None
    days: int
    verified_days: int
    top: int
    ret5: SectorTrackStatOut
    ret20: SectorTrackStatOut
    rows: list[SectorTrackDayOut]


class SectorStockSectorOut(BaseModel):
    """被选中的板块本身（页面要显示「用的是哪几个板块」）。"""

    code: str
    name: str | None
    rps20: float
    pct_chg: float | None
    member_count: int | None


class SectorStockRowOut(BaseModel):
    """板块 → 个股候选的一行。⚠️ 这组候选历史超额为负，只作研究视图。"""

    code: str
    name: str | None
    sector_code: str
    sector_name: str | None
    rps20: float
    sector_pct_chg: float | None
    pct_chg: float | None
    factor_score: float | None


class SectorStockOut(BaseModel):
    trade_date: date | None
    conditions: dict
    sectors: list[SectorStockSectorOut]
    rows: list[SectorStockRowOut]


class SectorStockTrackDayOut(BaseModel):
    trade_date: date
    picks: int
    ret1: float | None
    excess1: float | None
    status: str


class SectorStockTrackStatOut(BaseModel):
    """次日收益的汇总（`big_loss` = 收益 ≤ −5% 的样本占比）。"""

    days: int
    mean: float | None
    median: float | None
    up_pct: float | None
    big_loss: float | None
    excess: float | None


class SectorStockTrackOut(BaseModel):
    """近 N 日「板块 → 个股」候选的次日验证（与形态跟踪同一份等权基准）。"""

    trade_date: date | None
    conditions: dict
    verified_days: int
    samples: int
    ret1: SectorStockTrackStatOut
    rows: list[SectorStockTrackDayOut]


class CbScreenRowOut(BaseModel):
    """可转债筛选结果的一行（转债 + 正股 + 派生指标 + 标签）。"""

    bond_code: str
    bond_name: str | None = None
    stock_code: str | None = None
    stock_name: str | None = None
    close: float | None = None
    pct_chg: float | None = None
    #: 转股溢价率（%）
    premium_pct: float | None = None
    #: 双低 = 现价 + 转股溢价率
    double_low: float | None = None
    conv_value: float | None = None
    conv_price: float | None = None
    #: 到期 YTM（%）；票息没补齐时为 None，**不是 0**
    ytm_pct: float | None = None
    remain_size: float | None = None
    issue_size: float | None = None
    years_left: float | None = None
    rating: str | None = None
    #: 成交额（元）
    amount: float | None = None
    #: 换手率（%）
    turnover: float | None = None
    stock_close: float | None = None
    stock_pct_chg: float | None = None
    redeem_count: int | None = None
    revise_count: int | None = None
    resale_count: int | None = None
    #: 强赎计数是否精确（页面否则显示「≥n」）
    redeem_complete: bool = False
    #: 下修计数是否精确
    revise_complete: bool = False
    redeem_status: str | None = None
    last_trade_date: date | None = None
    #: 状态标签（已公告强赎 / 承诺不强赎 / 强赎临近 / 下修临近）
    labels: list[str] = []
    #: 风险标签（正股 ST / 正股 < 2 元 / 评级 ≤ A+ …）。只提示，不默认剔除
    risks: list[str] = []
    #: 只有 `t0` 预设会算分
    score: float | None = None


class CbScreenOut(BaseModel):
    """可转债筛选。

    `filters` 是**实际生效**的条件（预设展开 + 用户覆盖），原样回给页面 ——
    页面要能显示「这一屏到底按什么筛的」。
    """

    as_of: date | None
    filters: dict
    total: int
    items: list[CbScreenRowOut] = []
    #: 当天快照的行情来源。不是 `sina+em+jsl` 就说明走了兜底，页面要提示
    source: str | None = None


class CbRadarRowOut(BaseModel):
    """强赎雷达的一行。"""

    bond_code: str
    bond_name: str | None = None
    stock_code: str | None = None
    stock_name: str | None = None
    close: float | None = None
    premium_pct: float | None = None
    redeem_status: str | None = None
    last_trade_date: date | None = None
    #: 距最后交易日的自然日数（负数 = 已过）
    days_left: int | None = None
    redeem_count: int = 0
    redeem_complete: bool = False


class CbRadarOut(BaseModel):
    """强赎雷达：已公告的按最后交易日升序，临近的按计数降序。"""

    as_of: date | None
    items: list[CbRadarRowOut] = []


class EtfRowOut(BaseModel):
    """ETF 筛选结果的一行（2026-10-31 加）。"""

    code: str
    name: str | None = None
    category: str
    fund_type: str | None = None
    t0: bool = False
    close: float | None = None
    pct_chg: float | None = None
    ret5: float | None = None
    ret20: float | None = None
    ret60: float | None = None
    ret120: float | None = None
    rps20: float | None = None
    rps60: float | None = None
    rps120: float | None = None
    ma20: float | None = None
    ma60: float | None = None
    drawdown: float | None = None
    volatility: float | None = None
    #: 规模（亿）= 份额 × 收盘价；份额缺失时为 None
    scale: float | None = None
    amount: float | None = None
    avg_amount: float | None = None
    flow5: float | None = None
    flow20: float | None = None
    #: 20 日净申赎 ÷ 规模（%）
    flow20_ratio: float | None = None
    same_count: int = 1
    new_high: bool = False
    labels: list[str] = []
    risks: list[str] = []


class EtfScreenOut(BaseModel):
    """ETF 筛选：`filters` 是实际生效的条件（预设展开 + 用户覆盖）。"""

    as_of: date | None
    filters: dict
    total: int
    items: list[EtfRowOut] = []


class EtfPointOut(BaseModel):
    """单只 ETF 走势的一个点（价格 + 份额）。"""

    trade_date: date
    close: float | None = None
    pct_chg: float | None = None
    shares: float | None = None


class EtfPeerOut(BaseModel):
    """同指数（`norm_name` 相同）的其它只。"""

    code: str
    name: str | None = None
    scale: float | None = None
    ret60: float | None = None
    rps60: float | None = None
    avg_amount: float | None = None


class EtfDetailOut(BaseModel):
    as_of: date | None
    row: EtfRowOut
    series: list[EtfPointOut] = []
    peers: list[EtfPeerOut] = []


class EtfCategoryOut(BaseModel):
    """行业强弱一览的一行。"""

    category: str
    count: int
    rps60_median: float | None = None
    flow20: float | None = None


class EtfTrackPickOut(BaseModel):
    """验证面板一天里选中的一只（持有期收益，%）。"""

    code: str
    name: str | None = None
    ret: float | None = None


class EtfTrackDayOut(BaseModel):
    """一个信号日的验证结果：`entry_date` 收盘买入，`exit_date` 收盘卖出。"""

    trade_date: date
    entry_date: date | None = None
    exit_date: date | None = None
    ret: float | None = None
    hs300_ret: float | None = None
    universe_ret: float | None = None
    excess_hs300: float | None = None
    excess_universe: float | None = None
    picks: list[EtfTrackPickOut] = []


class EtfTrackCurveOut(BaseModel):
    """累计收益曲线的一个点（%，逐日复利）。"""

    trade_date: date
    strategy: float | None = None
    hs300: float | None = None
    universe: float | None = None


class EtfTrackStatOut(BaseModel):
    samples: int = 0
    mean: float | None = None
    median: float | None = None
    win_rate: float | None = None
    total: float | None = None
    best: float | None = None
    worst: float | None = None


class EtfTrackStatsOut(BaseModel):
    strategy: EtfTrackStatOut
    hs300: EtfTrackStatOut
    universe: EtfTrackStatOut


class EtfTrackOut(BaseModel):
    """次日验证：策略 / 510300 / 去重后全体等权三条线。"""

    preset: str
    top: int
    hold: int
    days: int
    as_of: date | None = None
    note: str | None = None
    stats: EtfTrackStatsOut
    curve: list[EtfTrackCurveOut] = []
    rows: list[EtfTrackDayOut] = []


class EtfRelatedOut(BaseModel):
    """个股 / 板块 → 相关 ETF 的代表只（ETF-5）。

    个股按**一级行业表**（`etf_category.classify_industry`）归类，板块名按 ETF
    名称词典；`category` 要原样显示 —— 它是粗口径对应，不是严格行业映射。
    """

    industry: str | None = None
    category: str
    items: list[EtfRowOut] = []


class CbStockBondOut(BaseModel):
    """个股页「存续转债」卡片的一行（最近一次盘后快照）。"""

    bond_code: str
    bond_name: str | None = None
    close: float | None = None
    pct_chg: float | None = None
    premium_pct: float | None = None
    conv_value: float | None = None
    redeem_status: str | None = None
    last_trade_date: date | None = None
    #: 一句话状态（已公告强赎 / 已满足强赎条件 / 承诺不强赎 / 强赎临近 n/m）
    state: str | None = None


class CbPointOut(BaseModel):
    """单券走势的一个点（盘后快照）。"""

    trade_date: date
    close: float | None = None
    conv_value: float | None = None
    premium_pct: float | None = None
    ytm_pct: float | None = None


class CbDetailOut(BaseModel):
    """单券详情：条款摘要 + 最近一份快照 + 走势序列。

    没有事件表（`cb_event` 未做），所以不带事件列表。`as_of` 是这份快照的日期 ——
    转债快照只能当天采，已摘牌 / 当天停牌的券会落到它自己最近的一份。
    """

    as_of: date | None = None
    bond_code: str
    bond_name: str | None = None
    stock_code: str | None = None
    stock_name: str | None = None

    # ---- 条款 ----
    list_date: date | None = None
    maturity_date: date | None = None
    convert_start_date: date | None = None
    issue_size: float | None = None
    rating: str | None = None
    maturity_call_price: float | None = None
    coupon_text: str | None = None
    redeem_trigger_pct: float | None = None
    resale_trigger_pct: float | None = None
    revise_trigger_pct: float | None = None
    #: 非空 = 已到期 / 已强赎完成 / 已摘牌
    delist_date: date | None = None

    # ---- 最近快照 ----
    close: float | None = None
    pct_chg: float | None = None
    high: float | None = None
    low: float | None = None
    amount: float | None = None
    amplitude: float | None = None
    turnover: float | None = None
    stock_close: float | None = None
    stock_pct_chg: float | None = None
    conv_price: float | None = None
    conv_value: float | None = None
    premium_pct: float | None = None
    double_low: float | None = None
    ytm_pct: float | None = None
    remain_size: float | None = None
    years_left: float | None = None
    redeem_status: str | None = None
    redeem_count: int | None = None
    redeem_required: int | None = None
    redeem_complete: bool = False
    revise_count: int | None = None
    revise_complete: bool = False
    resale_count: int | None = None
    last_trade_date: date | None = None
    days_left: int | None = None
    labels: list[str] = []
    risks: list[str] = []
    #: 行情来源；不是 `sina+em+jsl` 说明当天走了兜底
    source: str | None = None

    series: list[CbPointOut] = []




# ----------------------------------------------------------------- 盘前（FEAT-PREMARKET）


class PremarketLimitRowOut(ApiModel):
    """昨日涨停 / 炸板票的今日开盘表现。竞价字段缺失时一律 null。"""

    code: str
    name: str | None = None
    pool_type: str  # 涨停 / 炸板
    consecutive: int | None = None
    prev_close: float | None = None
    prev_high: float | None = None
    auction_price: float | None = None
    #: 竞价涨幅（%）。A 股开盘价 = 竞价成交价，所以它同时也是「今开涨幅」
    auction_pct: float | None = None
    #: 9:31 现价相对昨收（%），看高开之后站没站住
    post_open_pct: float | None = None
    status: str | None = None  # 竞价涨停 / 竞价跌停 / 高开 / 平开 / 低开


class PremarketWudaoRowOut(ApiModel):
    """上一交易日「明天盯 / 明天预案」在今日竞价里的位置。"""

    code: str
    name: str | None = None
    pattern: str
    pattern_name: str
    score: float | None = None
    prev_close: float | None = None
    key_price: float | None = None
    key_label: str
    auction_price: float | None = None
    auction_pct: float | None = None
    #: 竞价价相对关键价的偏离（%）；没有竞价数据时为 null
    vs_key_pct: float | None = None
    above_key: bool = False
    break_state: str | None = None


class PremarketWatchRowOut(ApiModel):
    """自选盘前摘要。`close` 是本地最新一个交易日的收盘（不是实时价）。"""

    code: str
    name: str | None = None
    close: float | None = None
    quote_date: date | None = None
    pct_chg: float | None = None
    auction_pct: float | None = None
    post_open_pct: float | None = None
    tags: list[str] = []


class PremarketSummaryOut(ApiModel):
    trade_date: date
    is_trade_day: bool
    prev_trade_date: date | None = None
    auction_available: bool
    auction_count: int
    auction_result_count: int
    auction_updated_at: datetime | None = None
    note: str | None = None
    limit_up: list[PremarketLimitRowOut] = []
    wudao: list[PremarketWudaoRowOut] = []
    watchlist: list[PremarketWatchRowOut] = []


# ------------------------------------------------------------- 主线（FEAT-THEME-BOARD）


class ThemeLeaderOut(ApiModel):
    """题材里的龙头 / 中军 / 跟风（规则见 `services.theme_board`）。"""

    code: str
    name: str | None = None
    role: str  # 龙头 / 中军 / 跟风
    consecutive: int | None = None
    seal_amount: float | None = None
    total_mv: float | None = None


class ThemeEtfOut(ApiModel):
    """主线旁的相关 ETF（FEAT-ETF-THEME，静态映射见 `services.theme_board.THEME_ETFS`）。"""

    code: str
    name: str | None = None
    #: 当日净申赎（元）。只放真有数的，缺数据时整条不返回
    net: float


class ThemeBoardRowOut(ApiModel):
    concept: str
    rank: int
    prev_rank: int | None = None
    #: 昨日名次 − 今日名次（正数 = 上升）；新晋为 null
    rank_change: int | None = None
    #: 新晋 / 延续（退潮单独放在 `fading`）
    state: str
    limit_up_count: int
    max_consecutive: int | None = None
    pct_chg: float | None = None
    net_inflow: float | None = None
    leaders: list[ThemeLeaderOut] = []
    #: 相关 ETF 净申赎；没有映射或没有份额数据时为空列表
    etfs: list[ThemeEtfOut] = []


class ThemeFadeRowOut(ApiModel):
    concept: str
    prev_rank: int | None = None
    prev_count: int
    pct_chg: float | None = None


class ThemeBoardOut(ApiModel):
    trade_date: date
    prev_trade_date: date | None = None
    #: 当日涨停总数（各题材家数之和可以大于它：一只票可挂多个题材）
    limit_up_total: int
    rows: list[ThemeBoardRowOut] = []
    fading: list[ThemeFadeRowOut] = []
    #: 相关 ETF 用的份额快照日（可能早于 `trade_date`；没有份额数据时为 null）
    etf_date: date | None = None
    note: str | None = None


# --------------------------------------------------- 形态可行动摘要（FEAT-PATTERN-ACTIONABLE）


class PatternActionRow(ApiModel):
    """一个形态的可行动分档。"""

    pattern: str
    name: str
    group: str = ""
    #: 成绩单结论：有效 / 观察 / 噪声 / 样本不足
    verdict: str
    #: 分档：active（仍有效）/ weak（走弱）/ insufficient（样本不足）
    bucket: str
    hits: int = 0
    stocks: int = 0
    #: 10 日超额 / 跑赢率 / 到线率 / 破位率（口径与 `/scorecard` 完全一致）
    excess: float | None = None
    beat_pct: float | None = None
    touch: float | None = None
    stop: float | None = None


class PatternActionSummaryOut(ApiModel):
    start: str | None = None
    cohorts: int
    track_days: int
    rows: list[PatternActionRow] = []
    active: list[str] = []
    weak: list[str] = []
    insufficient: list[str] = []
    note: str | None = None


# ------------------------------------------------- 风险角标（FEAT-RISK-BADGES）


class RiskBadgeOut(ApiModel):
    #: trap（杀猪盘）/ unlock（解禁）/ notice（公告）
    kind: str
    label: str
    #: high / medium / low
    level: str
    detail: str | None = None


class StockRiskBadgesRowOut(ApiModel):
    code: str
    badges: list[RiskBadgeOut] = []


class StockRiskBadgesOut(ApiModel):
    rows: list[StockRiskBadgesRowOut] = []
    note: str | None = None


# --------------------------------------------------------- 持仓（FEAT-POSITIONS）


class PositionIn(ApiModel):
    """一笔手工持仓（= trade_journal 的未平仓记录）。"""

    # 长度上限（2026-11-01 审计 P2-2），同 `WatchlistIn`
    code: str = Field(..., max_length=16)
    name: str | None = Field(None, max_length=64)
    entry_date: date
    entry_price: float
    shares: int | None = None
    position_pct: float | None = None
    note: str | None = Field(None, max_length=20000)
    plan_id: int | None = None


class PositionRow(PositionIn):
    id: int
    #: 本地最新收盘（与自选/盘前同一口径，不联网）
    latest_date: date | None = None
    latest_close: float | None = None
    market_value: float | None = None
    #: 浮盈（有数量才给）；没有现价时全部为 null
    pnl: float | None = None
    pnl_pct: float | None = None


class PositionOut(ApiModel):
    rows: list[PositionRow] = []


# --------------------------------------------------------- 风控（FEAT-RISK-GUARD）


class RiskPrefIn(ApiModel):
    max_position_pct: float | None = None
    max_theme_pct: float | None = None
    heat_consecutive: int = 6
    heat_temperature: int = 80
    strict_mode: bool = False


class RiskConcentrationOut(ApiModel):
    #: position（单票）/ theme（单题材）
    kind: str
    name: str
    code: str | None = None
    pct: float
    limit: float
    text: str


class RiskStatusOut(ApiModel):
    overheat: bool
    strict_mode: bool = False
    triggers: list[str] = []
    concentration: list[RiskConcentrationOut] = []
    message: str
    pref: RiskPrefIn


# --------------------------------------------------- 查票结论快照（FEAT-ANALYSIS-SNAPSHOT）


class AnalysisSnapshotIn(ApiModel):
    # 长度上限（2026-11-01 审计 P2-2）：`payload` 的**体积**在
    # `api/analysis.create_snapshot` 里按序列化后 ≤64KB 校验。
    code: str = Field(..., max_length=16)
    name: str | None = Field(None, max_length=64)
    #: 一句话结论（列表页展示）
    summary: str = Field(..., max_length=2000)
    #: 当时 `/api/analysis/lookup` 的完整返回，点开时整体复原
    payload: dict | None = None


class AnalysisSnapshotOut(ApiModel):
    id: int
    code: str
    name: str | None = None
    summary: str
    payload: dict | None = None
    created_at: datetime


class AnalysisSnapshotListOut(ApiModel):
    rows: list[AnalysisSnapshotOut] = []
