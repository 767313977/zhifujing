import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import * as echarts from 'echarts/core'
import { api, isNoDataError } from '../api/client'
import type {
  EtfRelated,
  FundFlowHistoryOut,
  FundFlowMatrixOut,
  RotationLeader,
  RotationMetric,
  SectorCompare,
  SectorFundFlowOut,
  SectorMembers,
  SectorQuote,
  SectorRanking,
  SectorRotation,
  SectorSeries,
  SectorTaxonomy,
} from '../api/types'
import Alert from '../components/Alert'
import EChart from '../components/EChart'
import type { ChartOption } from '../components/EChart'
import Layout from '../components/Layout'
import Panel from '../components/Panel'
import SectorFlowPanel from '../components/SectorFlowPanel'
import SectorRotationPanel from '../components/SectorRotationPanel'
import { FLOW_SPANS, ROTATION_SPANS } from '../lib/sectorSpans'
import SortTh from '../components/SortTh'
import StockLink from '../components/StockLink'
import QuickResearch from '../components/QuickResearch'
import TableCopyActions from '../components/TableCopyActions'
import ThemeBoardPanel from '../components/ThemeBoardPanel'
import SectorResonance from '../components/SectorResonance'
import ThemeIntersection from '../components/ThemeIntersection'
import {
  AXIS_LABEL,
  AXIS_LINE,
  CHART,
  GRID,
  LEGEND,
  SERIES_PALETTE,
  SPLIT_LINE,
  TOOLTIP,
} from '../lib/chart'
import { fmtAmount, fmtInt, fmtNum, fmtPct, fmtShortDate, toneOf } from '../lib/format'
import { useSort } from '../lib/sort'
import type { SortSpecs } from '../lib/sort'
import type { TableColumn } from '../lib/tableClipboard'
import { rememberStockList } from '../lib/stockNav'
import { useChartThemeVersion } from '../components/ChartFrame'

const TAXONOMIES: { key: SectorTaxonomy; label: string }[] = [
  { key: 'kph_selected', label: '精选板块' },
  { key: 'kph_industry', label: '行业板块' },
]

/**
 * 板块列表的汇总数字。**与顺序无关**，所以点列头排序不会让这几个数变化。
 *
 * `values` 是已经滤掉 null 的涨跌幅 —— 「数据源还没更新」的那些板块不能按 0 计入，
 * 否则平均涨跌幅会被拉低，而它不是真的跌了。
 */
function summaryOf(values: number[], boards: SectorQuote[]) {
  const rising = values.filter((value) => value > 0).length
  const falling = values.filter((value) => value < 0).length
  const average = values.length
    ? values.reduce((sum, value) => sum + value, 0) / values.length
    : null
  const amount = boards.reduce((sum, board) => sum + (board.amount ?? 0), 0)
  const limitUps = boards.reduce((sum, board) => sum + (board.limit_up_count ?? 0), 0)
  return { rising, falling, average, amount: amount || null, limitUps }
}

/** 板块排行各列的排序口径。
 *
 *  换开盘红之后只剩这几列：净流入 / 涨跌家数 / 领涨股在开盘红的板块行里没有可
 *  反解的对应列（见 `sources/kaipanhong.py` 顶部），两个口径都恒为空，所以
 *  那三列已经从表里删掉了 —— 留着一整列「—」只是噪音。 */
const BOARD_SORTS: SortSpecs<SectorQuote> = {
  name: { value: (board) => board.name, first: 'asc' },
  pct_chg: { value: (board) => board.pct_chg },
  limit_up_count: { value: (board) => board.limit_up_count },
  pct_chg_5d: { value: (board) => board.pct_chg_5d },
  amount: { value: (board) => board.amount },
}

/**
 * 对比线数上限，与后端 `COMPARE_LIMIT` 对齐。
 *
 * 这个数必须与后端一致：前端放得比后端宽，用户会先挑满再吃一个 400；
 * 放得比后端窄，后端的能力就白写了。`SERIES_PALETTE` 的颜色数要 ≥ 它，
 * 否则线条会绕回去和前面的同色。
 */
const COMPARE_MAX = 8

/**
 * 资金流多日矩阵每天取几名。与面板里当日榜的 `TOP`（10）对齐 —— 两块表行数一样，
 * 上下对照时才不会一个 10 行、一个 5 行。后端上限 20。
 */
const FLOW_MATRIX_TOP = 10

/**
 * 走势图 / 对比图的窗口档位。板块历史在 2026-09-21 深回补后到了 252 天，
 * 所以这里能开到 250（后端 `CURVE_MAX_DAYS` 与它对齐）。
 */
const CURVE_SPANS = [30, 60, 120, 250]

export default function Sectors() {
  const chartTheme = useChartThemeVersion()
  /**
   * 视图状态挂在 URL 上。
   *
   * 点成分股进个股页再后退时，这一页的组件是**重新挂载**的（不是整页刷新，
   * 但 state 一样会归零）。不写进 URL 的话，回来一律退回「第一个板块 +
   * 最新日期」，前面选的板块就白选了。
   */
  const [params, setParams] = useSearchParams()
  /**
   * 视图：板块（原有四块） / 主线（FEAT-THEME-BOARD）。
   * 在主页面内切换而不是新造路由 —— 用户要求「优先少造路由」。
   */
  const [view, setView] = useState<'boards' | 'themes'>(() =>
    params.get('view') === 'themes' ? 'themes' : 'boards',
  )
  const [taxonomy, setTaxonomy] = useState<SectorTaxonomy>(() =>
    params.get('taxonomy') === 'kph_industry' ? 'kph_industry' : 'kph_selected',
  )
  const [date, setDate] = useState<string | null>(() => params.get('date'))
  const [dates, setDates] = useState<string[]>([])
  const [ranking, setRanking] = useState<SectorRanking | null>(null)
  const [selected, setSelected] = useState<string | null>(() => params.get('code'))
  const [series, setSeries] = useState<SectorSeries | null>(null)
  const [seriesLoading, setSeriesLoading] = useState(false)
  const [seriesError, setSeriesError] = useState<string | null>(null)
  const [members, setMembers] = useState<SectorMembers | null>(null)
  const [membersLoading, setMembersLoading] = useState(false)
  const [compareCodes, setCompareCodes] = useState<string[]>([])
  const [compare, setCompare] = useState<SectorCompare | null>(null)
  const [compareLoading, setCompareLoading] = useState(false)
  const [compareError, setCompareError] = useState<string | null>(null)
  // 轮动矩阵的指标与周期也写进 URL：和上面那些视图状态同理，
  // 点进个股再后退时不该把选好的「强度 / 近 30 日」退回默认值。
  // 默认「强度」= 开盘啦 App 那张板块榜的口径（按成交额排是另一张榜）
  const [rotationMetric, setRotationMetric] = useState<RotationMetric>(() => {
    // URL 可以手改，先校验取值再采信
    const raw = params.get('rot')
    return raw === 'pct_chg' || raw === 'amount' ? raw : 'strength'
  })
  const [rotationDays, setRotationDays] = useState(() => {
    const raw = Number(params.get('rotdays'))
    return ROTATION_SPANS.includes(raw) ? raw : 20
  })
  // 上榜次数折线图的窗口，**与矩阵窗口独立**（矩阵看 20 天、上榜看 50 天是常见用法，
  // 开盘啦那张图也是独立档位）。同样走 URL、同样先校验档位
  const [ladderDays, setLadderDays] = useState(() => {
    const raw = Number(params.get('ladder'))
    return ROTATION_SPANS.includes(raw) ? raw : 20
  })
  const [rotation, setRotation] = useState<SectorRotation | null>(null)
  const [rotationLoading, setRotationLoading] = useState(true)
  /**
   * 「领涨」行的数据：`{交易日: 涨停股}`，取的是**当前选中板块**在各天的涨停股。
   *
   * 原来这一行是「每列各自取当天第 1 名板块」，用户点格子时它不动、看着像坏了
   * （2026-09-22 改）。现在跟着 `selected` 走，所以**单独发一个请求**而不是塞进
   * `rotation`：点一次格子就要重取一次，混在一起会让整个矩阵每点一下都进 loading。
   */
  const [leaders, setLeaders] = useState<Record<string, RotationLeader[]>>({})
  /**
   * 资金流向面板的口径。**与上面的 `taxonomy` 分开存**：两者现在是**同一套**口径
   * （开盘啦精选 / 行业，2026-09-23 统一的），但分开存能让人「上面看精选排行、
   * 下面看行业资金流」。共用一份的话，切一个会连带把另一块也切掉，反而不方便。
   */
  const [flowTaxonomy, setFlowTaxonomy] = useState<SectorTaxonomy>(() =>
    params.get('flow') === 'kph_industry' ? 'kph_industry' : 'kph_selected',
  )
  const [flow, setFlow] = useState<SectorFundFlowOut | null>(null)
  const [flowLoading, setFlowLoading] = useState(true)
  const [flowMatrix, setFlowMatrix] = useState<FundFlowMatrixOut | null>(null)
  const [flowMatrixLoading, setFlowMatrixLoading] = useState(true)
  // 累计曲线与多日矩阵的窗口档位。与「当日排行」共用口径，但窗口独立
  // （同矩阵与上榜图的关系）；这两个多日视图**共用这一个窗口**，见面板里的说明
  const [flowDays, setFlowDays] = useState(() => {
    const raw = Number(params.get('flowdays'))
    return FLOW_SPANS.includes(raw) ? raw : 20
  })
  const [flowHistory, setFlowHistory] = useState<FundFlowHistoryOut | null>(null)
  const [flowHistoryLoading, setFlowHistoryLoading] = useState(true)
  // 走势窗口也写进 URL，理由同上。初值先校验档位：URL 是可以手改的，
  // 塞个 10000 进来后端会直接 400，页面看起来就像坏了
  const [curveDays, setCurveDays] = useState(() => {
    const raw = Number(params.get('curve'))
    return CURVE_SPANS.includes(raw) ? raw : 30
  })
  const [loading, setLoading] = useState(true)
  /**
   * 各区块**自己的**失败原因。
   *
   * 为什么要分开（2026-10-22 体检 #3）：这一页有 6 条请求各自成败，共用一个 `error`
   * 时后到的失败会覆盖先到的（顺序由网络决定），顶部只显示得出一条；而失败的那一块
   * 自己会退回「本地还没有板块历史 / 这一天没有资金流数据」这类空态文案，
   * 把接口故障说成「没有数据」。`error` 只剩「加入对比超过上限」这一句用户操作提示用。
   */
  const [rotationError, setRotationError] = useState<string | null>(null)
  const [flowError, setFlowError] = useState<string | null>(null)
  const [flowHistoryError, setFlowHistoryError] = useState<string | null>(null)
  const [flowMatrixError, setFlowMatrixError] = useState<string | null>(null)
  const [rankingError, setRankingError] = useState<string | null>(null)
  const [membersError, setMembersError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  // 把当前视图写回 URL。用 replace 而不是 push —— 否则每点一个板块都会往
  // 历史里塞一条，想退出这一页得连按十几次返回
  useEffect(() => {
    const next = new URLSearchParams(params)
    if (view === 'boards') next.delete('view')
    else next.set('view', 'themes')
    if (taxonomy === 'kph_selected') next.delete('taxonomy')
    else next.set('taxonomy', taxonomy)
    if (date) next.set('date', date)
    else next.delete('date')
    if (selected) next.set('code', selected)
    else next.delete('code')
    if (rotationMetric === 'strength') next.delete('rot')
    else next.set('rot', rotationMetric)
    if (rotationDays === 20) next.delete('rotdays')
    else next.set('rotdays', String(rotationDays))
    if (ladderDays === 20) next.delete('ladder')
    else next.set('ladder', String(ladderDays))
    if (curveDays === 30) next.delete('curve')
    else next.set('curve', String(curveDays))
    // 资金流面板的口径也是视图状态，同样不该在返回时被重置
    if (flowTaxonomy === 'kph_selected') next.delete('flow')
    else next.set('flow', flowTaxonomy)
    if (flowDays === 20) next.delete('flowdays')
    else next.set('flowdays', String(flowDays))
    if (next.toString() !== params.toString()) setParams(next, { replace: true })
  }, [
    view,
    taxonomy,
    date,
    selected,
    rotationMetric,
    rotationDays,
    ladderDays,
    curveDays,
    flowTaxonomy,
    flowDays,
    params,
    setParams,
  ])

  useEffect(() => {
    api.dates().then(setDates).catch(() => setDates([]))
  }, [])

  useEffect(() => {
    let stale = false
    setRotationLoading(true)
    setRotationError(null)
    api
      // top 固定 10：跟短线侠那页一样，看轮动 10 行足够，再多一屏放不下，
      // 也就没必要做成可选项。
      //
      // days 取**矩阵窗口与上榜窗口里较大的那个**：矩阵只需要 `rotationDays` 列、
      // 折线图只需要 `ladderDays` 列，多要几列不额外花请求（一次返回一个区间的所有
      // 交易日），比按两个窗口各发一次省。多出来的列在组件里切掉。
      .sectorRotation(
        taxonomy,
        { days: Math.max(rotationDays, ladderDays), top: 10, metric: rotationMetric },
        date,
      )
      .then((data) => {
        if (!stale) setRotation(data)
      })
      .catch((err: Error) => {
        // 失败要显式报出来：面板里那句「本地还没有板块历史」是给真的没数据准备的，
        // 拿它顶替错误会被读成「板块历史就是空的」。记在自己这一块的 error 上，
        // 别去覆盖别的区块的（2026-10-22 体检 #3）
        if (!stale) {
          setRotation(null)
          // 404 = 这一天还没有板块历史（非交易日/尚未采集）→ 空态，不报「接口出错」
          setRotationError(isNoDataError(err) ? null : err.message)
        }
      })
      .finally(() => {
        if (!stale) setRotationLoading(false)
      })
    return () => {
      stale = true
    }
  }, [taxonomy, date, rotationDays, ladderDays, rotationMetric])

  // 「领涨」行：跟着选中的板块走（见 `leaders` 的说明）。
  // 窗口用**矩阵窗口**而不是上榜窗口 —— 这一行是矩阵的一部分，列要对齐
  useEffect(() => {
    if (!selected) {
      setLeaders({})
      return
    }
    let stale = false
    api
      .sectorRotationLeaders(taxonomy, { days: rotationDays, code: selected }, date)
      .then((data) => {
        if (stale) return
        setLeaders(
          Object.fromEntries(data.map((item) => [item.trade_date, item.leaders])),
        )
      })
      .catch(() => {
        // 这是次级信息，取不到就留空：**不弹错**。矩阵与详情都还在，
        // 为一行龙头股把整页标红会让人以为板块数据也挂了
        if (!stale) setLeaders({})
      })
    return () => {
      stale = true
    }
  }, [taxonomy, date, rotationDays, selected])

  // 资金流向面板：只跟日期与它自己的口径走。失败照旧显式报错 ——
  // 面板里那句空态是给「这天真的没人采」准备的，拿它顶替错误会被读成「就是没有」
  useEffect(() => {
    let stale = false
    setFlowLoading(true)
    setFlowError(null)
    api
      .sectorFundFlow(flowTaxonomy, date)
      .then((data) => {
        if (!stale) setFlow(data)
      })
      .catch((err: Error) => {
        if (!stale) {
          setFlow(null)
          setFlowError(isNoDataError(err) ? null : err.message)
        }
      })
      .finally(() => {
        if (!stale) setFlowLoading(false)
      })
    return () => {
      stale = true
    }
  }, [flowTaxonomy, date])

  // 累计曲线：与「当日排行」同口径、同日期，但窗口独立
  useEffect(() => {
    let stale = false
    setFlowHistoryLoading(true)
    setFlowHistoryError(null)
    api
      .sectorFundFlowHistory(flowTaxonomy, { days: flowDays }, date)
      .then((data) => {
        if (!stale) setFlowHistory(data)
      })
      .catch((err: Error) => {
        if (!stale) {
          setFlowHistory(null)
          setFlowHistoryError(isNoDataError(err) ? null : err.message)
        }
      })
      .finally(() => {
        if (!stale) setFlowHistoryLoading(false)
      })
    return () => {
      stale = true
    }
  }, [flowTaxonomy, flowDays, date])

  // 多日矩阵：与累计曲线**共用同一个窗口**（面板头部那一个档位），但取数方式不同
  // （那边按板块累加、这边按天排名），所以是独立请求
  useEffect(() => {
    let stale = false
    setFlowMatrixLoading(true)
    setFlowMatrixError(null)
    api
      .sectorFundFlowMatrix(
        flowTaxonomy,
        { days: flowDays, top: FLOW_MATRIX_TOP },
        date,
      )
      .then((data) => {
        if (!stale) setFlowMatrix(data)
      })
      .catch((err: Error) => {
        if (!stale) {
          setFlowMatrix(null)
          setFlowMatrixError(isNoDataError(err) ? null : err.message)
        }
      })
      .finally(() => {
        if (!stale) setFlowMatrixLoading(false)
      })
    return () => {
      stale = true
    }
  }, [flowTaxonomy, flowDays, date])

  useEffect(() => {
    let stale = false
    setLoading(true)
    setRankingError(null)
    api
      .sectorRanking(taxonomy, date)
      .then((data) => {
        if (stale) return
        setRanking(data)
        // 默认选中榜首，右侧详情不至于空着。URL 里带了 code 就不动它 ——
        // 否则从个股页后退回来会被强行改回第一个板块
        setSelected((current) => current ?? data.boards[0]?.code ?? null)
      })
      .catch((err: Error) => {
        if (stale) return
        setRanking(null)
        setSelected(null)
        setRankingError(isNoDataError(err) ? null : err.message)
      })
      .finally(() => {
        if (!stale) setLoading(false)
      })
    // 快速切换「精选/行业」或日期时，慢的旧请求可能后返回、用旧数据覆盖新数据，
    // 所以这里和下面 series/members/compare 一样加 stale 守卫
    return () => {
      stale = true
    }
  }, [taxonomy, date])

  useEffect(() => {
    if (!selected) {
      setSeries(null)
      setSeriesLoading(false)
      setSeriesError(null)
      return
    }
    let stale = false
    setSeriesLoading(true)
    setSeriesError(null)
    api
      // 带上所选日期：图与板块排行必须看的是同一天，否则选了历史日期时
      // 「表是那天的、图却到今天」，两个数字对不上还找不到原因
      .sectorSeries(selected, curveDays, date)
      .then((data) => {
        if (!stale) setSeries(data)
      })
      .catch((err: Error) => {
        // 失败要显式写出来。面板里默认那句「暂无历史数据」是给「这个板块
        // 本来就没几天数据」准备的，拿它顶替错误会被读成「数据源没给数据」
        if (!stale) {
          setSeries(null)
          setSeriesError(isNoDataError(err) ? null : err.message)
        }
      })
      .finally(() => {
        if (!stale) setSeriesLoading(false)
      })
    return () => {
      stale = true
    }
  }, [selected, date, curveDays])

  useEffect(() => {
    if (!selected) {
      setMembers(null)
      setMembersError(null)
      return
    }
    let stale = false
    setMembersLoading(true)
    setMembers(null)
    setMembersError(null)
    api
      .sectorMembers(selected, date)
      .then((data) => {
        if (!stale) setMembers(data)
      })
      .catch((err: Error) => {
        // 记在这一块自己的 error 上：成员股那格的口径是「该板块暂无成分股数据」，
        // 拿它顶替错误会被读成「这个板块真的没有成分股」（2026-10-22 体检 #3）
        if (!stale) setMembersError(isNoDataError(err) ? null : err.message)
      })
      .finally(() => {
        if (!stale) setMembersLoading(false)
      })
    return () => {
      stale = true
    }
  }, [selected, date])

  useEffect(() => {
    if (compareCodes.length === 0) {
      setCompare(null)
      setCompareLoading(false)
      setCompareError(null)
      return
    }
    let stale = false
    setCompareLoading(true)
    setCompareError(null)
    api
      .sectorCompare(compareCodes, curveDays, date)
      .then((data) => {
        if (!stale) setCompare(data)
      })
      .catch((err: Error) => {
        if (!stale) {
          setCompare(null)
          setCompareError(isNoDataError(err) ? null : err.message)
        }
      })
      .finally(() => {
        if (!stale) setCompareLoading(false)
      })
    return () => {
      stale = true
    }
  }, [compareCodes, date, curveDays])

  // 排序下沉到 BoardTable（点列头）—— 这里只做「拿到的原始列表」，
  // 下面几个统计量（涨跌家数、成交额合计）都与顺序无关，不受影响
  const boards = ranking?.boards ?? []

  // 板块统计量：涨跌家数、平均涨跌幅、成交额合计。
  // **不 memo**：`boards` 来自 `ranking?.boards ?? []`，ranking 为空时那个 `[]`
  // 每次渲染都是新数组，memo 的依赖永远失效（lint 也会报）。
  // 板块最多 375 个，这几趟遍历不到 0.1ms，直接算更清楚
  const values = boards.map((board) => board.pct_chg).filter((v): v is number => v !== null)
  const summary = summaryOf(values, boards)

  const selectedBoard = boards.find((board) => board.code === selected) ?? null
  const selectedName = selectedBoard?.name ?? null
  const inCompare = selected != null && compareCodes.includes(selected)

  /**
   * 相关 ETF（ETF-5「板块页」那半条）：按板块名套 ETF 名称词典。
   *
   * 只是「名字像」——「光刻机」「固态电池」这类板块名经常归不出来，那时整张卡不出现，
   * 比硬塞一只不相干的 ETF 强。单独取（后端首次要扫一遍全市场，之后 10 分钟缓存）。
   */
  const [relatedEtfs, setRelatedEtfs] = useState<EtfRelated | null>(null)
  useEffect(() => {
    if (!selectedName) {
      setRelatedEtfs(null)
      return
    }
    let stale = false
    api
      .etfRelatedByText(selectedName, 3)
      .then((value) => {
        if (!stale) setRelatedEtfs(value)
      })
      .catch(() => {
        if (!stale) setRelatedEtfs(null)
      })
    return () => {
      stale = true
    }
  }, [selectedName])

  const onSelect = useCallback((code: string) => setSelected(code), [])
  /**
   * 点资金流矩阵的格子。
   *
   * ⚠️ 资金流面板有自己的口径（`flowTaxonomy`），与上面的板块排行（`taxonomy`）是
   * **两套独立状态**。原来跟轮动矩阵共用 `onSelect`，于是两处口径不一致时点一下会把
   * 另一个口径的板块代码塞进 `selected` —— 排行里找不到这只票、明细区空着
   * （2026-10-28 体检）。这里先把页面口径同步成资金流那一套，再选中。
   */
  const onSelectFlow = useCallback(
    (code: string) => {
      // 口径要变就先把对比列表清掉：`compareCodes` 属于另一个分类，跨分类对比
      // 没有意义（与 `switchTaxonomy` 同一个不变量；2026-11-01 修）
      if (flowTaxonomy !== taxonomy) setCompareCodes([])
      setTaxonomy(flowTaxonomy)
      setSelected(code)
    },
    [flowTaxonomy, taxonomy],
  )

  const switchTaxonomy = useCallback((next: SectorTaxonomy) => {
    setTaxonomy(next)
    // 板块代码属于各自的分类，跨分类对比没有意义；选中的板块也要清掉，
    // 否则会停在上一个分类的代码上，右侧显示「点下方板块排行里的板块」
    setCompareCodes([])
    setSelected(null)
  }, [])

  const toggleCompare = useCallback(
    (board: SectorQuote) => {
      if (compareCodes.includes(board.code)) {
        setCompareCodes(compareCodes.filter((code) => code !== board.code))
        return
      }
      if (compareCodes.length >= COMPARE_MAX) {
        setError(`最多同时对比 ${COMPARE_MAX} 个板块`)
        return
      }
      setCompareCodes([...compareCodes, board.code])
    },
    [compareCodes],
  )

  // 缓存两张走势图的 option：否则父组件每次重渲染都造新对象，EChart 的
  // setOption(notMerge) 会整图重建一次（2026-10-10 修）
  const seriesOption = useMemo(
    () => (void chartTheme, series ? buildSeriesOption(series) : null),
    [series, chartTheme],
  )
  const compareOption = useMemo(
    () => (void chartTheme, compare ? buildCompareOption(compare) : null),
    [compare, chartTheme],
  )

  const toolbar = (
    <>
      <div className="flex items-stretch border border-line">
        {[
          { key: 'boards' as const, label: '板块' },
          { key: 'themes' as const, label: '主线' },
        ].map((item) => (
          <button
            key={item.key}
            type="button"
            onClick={() => setView(item.key)}
            className={[
              'px-2.5 py-[3px] text-[13px] transition-colors',
              view === item.key ? 'bg-ink-700 text-fg' : 'text-fg-muted hover:text-fg',
            ].join(' ')}
          >
            {item.label}
          </button>
        ))}
      </div>
      {view === 'boards' && (
        <div className="flex items-stretch border border-line">
          {TAXONOMIES.map((item) => (
            <button
              key={item.key}
              type="button"
              onClick={() => switchTaxonomy(item.key)}
              className={[
                'px-2.5 py-[3px] text-[13px] transition-colors',
                taxonomy === item.key ? 'bg-ink-700 text-fg' : 'text-fg-muted hover:text-fg',
              ].join(' ')}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}
      <Link to="/data-quality" className="text-[12px] text-accent-ink">
        查看数据质量
      </Link>
      <select
        value={date ?? ''}
        onChange={(event) => setDate(event.target.value || null)}
        className="num border border-line bg-ink-900 px-2 py-[3px] text-[13px] text-fg outline-none focus:border-fg-dim"
      >
        <option value="">最新</option>
        {/* 倒序渲染：最近的排最上面。原先是升序，展开后要一路滚到底才够得着昨天 */}
        {[...dates].reverse().map((item) => (
          <option key={item} value={item}>
            {item}
          </option>
        ))}
      </select>
    </>
  )

  return (
    <Layout toolbar={toolbar}>
      {error && <Alert onClose={() => setError(null)}>{error}</Alert>}

      {view === 'boards' && ranking && ranking.missing > 0 && (
        <Alert tone="accent">
          {`${ranking.missing} 个板块当日数据源尚未更新，涨跌幅显示为「—」而不是 0。`}
        </Alert>
      )}

      <div className="space-y-4">
        {view === 'themes' ? (
          <ThemeBoardPanel
            date={date}
            onSelectConcept={(concept) => {
              const board = ranking?.boards.find((item) => item.name === concept)
              if (board) {
                setView('boards')
                setSelected(board.code)
                return
              }
              // 题材名在当前口径里找不到时原来什么都不发生，而按钮 title 说「会跳转」。
              // 题材是「涨停题材」口径的名称，所以在「行业」口径下必然找不到 ——
              // 这时切到题材口径并说明一句，别让点击静默失效（2026-11-01 修）。
              if (taxonomy !== 'kph_selected') {
                switchTaxonomy('kph_selected')
                setView('boards')
                setError(
                  `「${concept}」不在「行业」口径的排行里，已切到「涨停题材」口径，请在排行里选择对应板块`,
                )
              } else {
                setError(`「${concept}」不在今天的涨停题材排行里（可能今天没有对应板块）`)
              }
            }}
          />
        ) : (
          <>
        {rankingError ? (
          // 排行取不到时这一排统计量按 `boards=[]` 算出来全是 0 —— 0 个板块上涨是个
          // 结论，而这里只是没取到。整排换成一句失败说明，别让 0 被当成事实
          //（2026-10-22 体检 #3）
          <div className="flex items-stretch border border-line-soft bg-line-soft">
            <div className="flex-1 bg-ink-900 px-4 py-2.5 text-[13px] text-danger">
              板块统计未取到：{rankingError}
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-stretch gap-px border border-line-soft bg-line-soft">
            <Stat label="板块总数" value={fmtInt(ranking?.total ?? null)} unit="个" />
            <Stat label="上涨板块" value={fmtInt(summary.rising)} unit="个" tone="text-up" />
            <Stat label="下跌板块" value={fmtInt(summary.falling)} unit="个" tone="text-down" />
            <Stat label="平均涨跌幅" value={fmtPct(summary.average)} tone={toneOf(summary.average)} />
            <Stat label="板块汇总成交额（含重复归属）" value={fmtAmount(summary.amount)} />
            <Stat
              label={taxonomy === 'kph_selected' ? '涨停股命中板块' : '口径'}
              value={taxonomy === 'kph_selected' ? fmtInt(summary.limitUps) : '开盘红板块行情'}
              unit={taxonomy === 'kph_selected' ? '次' : undefined}
              muted={taxonomy !== 'kph_selected'}
            />
          </div>
        )}
        {!rankingError && (
          <div className="text-[11px] leading-4 text-fg-dim" data-sector-amount-note>
            板块汇总成交额为所选分类下各板块 amount 简单相加：同一股票可同时属于多个板块，存在重复归属，
            统计范围待核实，不能与沪深两市成交额直接比较（未新增去重业务指标）。
          </div>
        )}

        <Panel
          title="板块轮动"
          meta={
            <span className="num">
              {rotation ? `${rotation.metric_label} · 每天前 ${rotation.top} 名` : '—'}
            </span>
          }
          delay={60}
        >
          <SectorRotationPanel
            data={rotation}
            loading={rotationLoading}
            error={rotationError}
            metric={rotationMetric}
            taxonomy={taxonomy}
            days={rotationDays}
            ladderDays={ladderDays}
            leaders={leaders}
            leaderName={selectedBoard?.name ?? null}
            onMetric={setRotationMetric}
            onDays={setRotationDays}
            onLadderDays={setLadderDays}
            onSelect={onSelect}
          />
        </Panel>

        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_400px]">
          <Panel
            title="板块成分股"
            meta={
              <span className="num">
                {members
                  ? `${members.members.length}${
                      members.member_count ? ` / ${members.member_count}` : ''
                    } 只 · 按涨跌幅降序`
                  : '—'}
              </span>
            }
            delay={40}
          >
            {membersLoading ? (
              <div className="px-4 py-10 text-center text-[14px] text-fg-dim">
                取数中…（该板块第一次打开时要向开盘红现取）
              </div>
            ) : membersError ? (
              // 失败态：与「该板块暂无成分股数据」分开，后者是数据真的没有
              //（2026-10-22 体检 #3）
              <div className="px-4 py-10 text-center text-[14px] text-danger">
                成分股取数失败：{membersError}
                <div className="mt-1 text-[12px] text-fg-dim">这是接口出错，不是「这个板块没有成分股」</div>
              </div>
            ) : members && members.members.length > 0 ? (
              <>
                {/* 有成分股时也要显示 note：**当天名单还没发布**时后端会回落到
                    「最近一天的名单 + 本地的当日行情」，不标出来就会被当成当天的名单
                    （见 api/sector._fallback_members） */}
                {members.note && (
                  <div className="border-b border-line-soft bg-ink-850/60 px-4 py-1.5 text-[12px] leading-relaxed text-fg-dim">
                    {members.note}
                  </div>
                )}
                <MemberTable members={members.members} />
              </>
            ) : (
              <div className="px-4 py-10 text-center text-[14px] text-fg-dim">
                {members?.note
                  ? members.note
                  : selected
                    ? '该板块暂无成分股数据'
                    : '选中板块后显示成分股'}
              </div>
            )}
          </Panel>

          <div className="space-y-4">
            <Panel
              title={selectedBoard?.name ?? '板块详情'}
              meta={
                <span className="num">
                  {selectedBoard ? selectedBoard.code : '点下方板块排行里的板块'}
                </span>
              }
              delay={80}
            >
              {selectedBoard ? (
                <>
                  <div className="grid grid-cols-2 gap-px bg-line-soft">
                    <Cell
                      label="今日涨跌幅"
                      value={fmtPct(selectedBoard.pct_chg)}
                      tone={toneOf(selectedBoard.pct_chg)}
                    />
                    <Cell
                      label="近 5 日"
                      value={fmtPct(selectedBoard.pct_chg_5d)}
                      tone={toneOf(selectedBoard.pct_chg_5d)}
                    />
                    <Cell label="成交额" value={fmtAmount(selectedBoard.amount)} />
                    <Cell
                      label="今日涨停"
                      value={
                        selectedBoard.limit_up_count === null
                          ? '—'
                          : `${fmtInt(selectedBoard.limit_up_count)} 只`
                      }
                      tone={selectedBoard.limit_up_count ? 'text-up' : undefined}
                    />
                  </div>
                  <div className="flex items-center justify-between gap-2 border-t border-line-soft px-3 py-2">
                    <span className="text-[13px] text-fg-dim">
                      {taxonomy === 'kph_selected'
                        ? '涨停数按「个股 → 开盘红精选板块」归属统计（来自涨停天梯）'
                        : '行业口径没有涨停归属（涨停天梯只给精选板块）'}
                    </span>
                    <button
                      type="button"
                      onClick={() => toggleCompare(selectedBoard)}
                      className={[
                        'shrink-0 border px-2 py-[3px] text-[13px] transition-colors',
                        inCompare
                          ? 'border-accent/50 text-accent'
                          : 'border-line text-fg-muted hover:text-fg',
                      ].join(' ')}
                    >
                      {inCompare ? '✓ 已在对比' : '＋ 加入对比'}
                    </button>
                  </div>
                </>
              ) : (
                <div className="px-4 py-10 text-center text-[14px] text-fg-dim">
                  点下方板块排行里的板块查看详情
                </div>
              )}
            </Panel>

            {relatedEtfs && relatedEtfs.items.length > 0 && (
              <Panel
                title="相关 ETF"
                meta={
                  <span className="num text-fg-dim">
                    {relatedEtfs.category} · 盘后
                  </span>
                }
                delay={90}
              >
                <div className="divide-y divide-line-soft">
                  {relatedEtfs.items.map((row) => (
                    <div
                      key={row.code}
                      className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 text-[13px]"
                    >
                      <span className="text-fg">{row.name ?? row.code}</span>
                      <span className="num text-fg-dim">{row.code}</span>
                      <span className={`num ${toneOf(row.ret20)}`}>
                        20 日 {fmtPct(row.ret20, 1)}
                      </span>
                      <span className="num text-fg-dim">RPS60 {fmtNum(row.rps60, 0)}</span>
                      <span className={`num ${toneOf(row.flow20)}`}>
                        净申赎 {fmtAmount(row.flow20)}
                      </span>
                    </div>
                  ))}
                </div>
                <p className="border-t border-line-soft px-4 py-2 text-[12px] leading-relaxed text-fg-dim">
                  按板块名「{selectedBoard?.name}」套 ETF 名称词典归到「{relatedEtfs.category}」——
                  只是名字像，<span className="text-fg-muted">成分股与该 ETF 的持仓不一定一致</span>。
                  完整筛选见
                  <Link to="/etf" className="ml-1 text-accent hover:underline">
                    ETF 页
                  </Link>
                  。
                </p>
              </Panel>
            )}

            <Panel
              title="板块近期表现"
              meta={
                <span className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1">
                  <span className="num">
                    {series ? `${series.dates.length} 个交易日` : '—'}
                  </span>
                  {/* 走势窗口**从顶栏挪到这里**（2026-09-21）。它只管下面这两张走势图，
                      和「口径 / 日期」那种全局切换不是一类东西；留在顶栏的结果是
                      1280px 下导航被挤到只显示 7/9 项（账见设计文档 8.33）。
                      仍然只保留**这一个**控件：对比图那边只显示当前窗口值。
                      给两处各配一个选择器的话，改了上面那个下面跟着变，反而像坏了。 */}
                  <select
                    value={curveDays}
                    onChange={(event) => setCurveDays(Number(event.target.value))}
                    className="num border border-line bg-ink-900 px-2 py-[2px] text-[13px] text-fg outline-none focus:border-fg-dim"
                    title="走势图与对比图共用的窗口长度"
                  >
                    {CURVE_SPANS.map((span) => (
                      <option key={span} value={span}>
                        走势 {span} 日
                      </option>
                    ))}
                  </select>
                </span>
              }
              delay={120}
            >
              {seriesLoading ? (
                <div className="px-4 py-10 text-center text-[14px] text-fg-dim">加载中…</div>
              ) : seriesError ? (
                <div className="px-4 py-10 text-center text-[14px] text-danger">
                  {seriesError}
                </div>
              ) : series && series.dates.length > 0 ? (
                <div className="px-2 pt-2">
                  {seriesOption && <EChart option={seriesOption} height={220} />}
                </div>
              ) : (
                <div className="px-4 py-10 text-center text-[14px] text-fg-dim">
                  暂无历史数据，可在「数据管理」里回补板块历史
                </div>
              )}
            </Panel>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          <Panel
            title={taxonomy === 'kph_selected' ? '精选板块排行' : '行业板块排行'}
            meta={
              <span className="num">
                {loading ? '加载中…' : rankingError ? '—' : `${boards.length} 个 · 点列头排序`}
              </span>
            }
            delay={160}
          >
            {loading ? (
              <div className="px-4 py-10 text-center text-[14px] text-fg-dim">加载中…</div>
            ) : rankingError ? (
              // 失败态：与「暂无板块数据，请先执行采集」分开（2026-10-22 体检 #3）
              <div className="px-4 py-10 text-center text-[14px] text-danger">
                板块排行取数失败：{rankingError}
                <div className="mt-1 text-[12px] text-fg-dim">
                  这是接口出错，不是「库里没有板块数据」；右侧详情与下方资金流不受影响
                </div>
              </div>
            ) : boards.length === 0 ? (
              <div className="px-4 py-10 text-center text-[14px] text-fg-dim">
                暂无板块数据，请先在「数据管理」中执行采集
              </div>
            ) : (
              <BoardTable
                // key 挂 taxonomy：切换精选/行业时整块重建，
                // 否则会带着上一类的排序列过来（比如按「净流入」排精选，
                // 而精选没有这个字段，整列会沉底，看起来像没排）
                key={taxonomy}
                boards={boards}
                withLimitUp={taxonomy === 'kph_selected'}
                selected={selected}
                compareCodes={compareCodes}
                onSelect={onSelect}
              />
            )}
          </Panel>

          <Panel
            title="多板块强弱对比"
            meta={
              <span className="num">
                {compareCodes.length > 0
                  ? // 只显示当前窗口、不在这儿放第二个选择器：它与上面走势图共用同一个值，
                    // 放两个的话改一个另一个跟着变，用起来像坏了
                    `${compareCodes.length} 条 · 起点归一为 100 · 窗口 ${curveDays} 日`
                  : '用上方「板块详情」的「＋ 加入对比」'}
              </span>
            }
            delay={200}
          >
            {compareLoading ? (
              <div className="px-4 py-10 text-center text-[14px] text-fg-dim">加载中…</div>
            ) : compareError ? (
              <div className="px-4 py-10 text-center text-[14px] text-danger">
                {compareError}
              </div>
            ) : compare && compare.series.length > 0 ? (
              <div className="px-2 pt-2">
                {compareOption && <EChart option={compareOption} height={280} />}
                <div className="flex flex-wrap gap-1.5 px-2 pb-2 pt-1">
                  {compare.series.map((item) => (
                    <button
                      key={item.code}
                      type="button"
                      onClick={() =>
                        setCompareCodes((current) =>
                          current.filter((code) => code !== item.code),
                        )
                      }
                      className="border border-line px-2 py-[2px] text-[13px] text-fg-muted transition-colors hover:border-danger/40 hover:text-fg"
                    >
                      {item.name} ✕
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="px-4 py-10 text-center text-[14px] text-fg-dim">
                选中的板块走势叠在一张图上比较强弱，
                纵轴是「起点 = 100」的净值，只反映相对强弱
              </div>
            )}
          </Panel>
        </div>

        {/* 放最后一块、整行宽：2026-09-23 之前它是**另一种口径**（同花顺概念 / 行业），
            与上面的开盘红板块对不上，所以单独占一行、谁也不挨着，免得被读成
            「同一个板块的两组数」。口径统一到开盘啦之后仍然整行宽 ——
            它自己就是「两张条形图并排 + 一张多日矩阵 + 一条累计曲线」，半栏放不下 */}
        <Panel
          title="板块资金流向"
          meta={
            <span className="num">
              {flowLoading ? '加载中…' : `${flow?.taxonomy_label ?? ''} · 单位亿元`}
            </span>
          }
          delay={200}
        >
          <SectorFlowPanel
            data={flow}
            loading={flowLoading}
            error={flowError}
            matrix={flowMatrix}
            matrixLoading={flowMatrixLoading}
            matrixError={flowMatrixError}
            history={flowHistory}
            historyLoading={flowHistoryLoading}
            historyError={flowHistoryError}
            historyDays={flowDays}
            onHistoryDays={setFlowDays}
            taxonomy={flowTaxonomy}
            onTaxonomy={setFlowTaxonomy}
            // 点矩阵格子 = 选中板块；口径要跟着资金流那一套走（见 `onSelectFlow`）
            onSelect={onSelectFlow}
            // 页面当前看的交易日：优先用 URL / 选择器上的 `date`，没选时用排行
            // 解析出来的那天（两者通常一致，但首屏刚进时 `date` 还是 null）
            pageDate={date ?? ranking?.trade_date ?? null}
          />
        </Panel>
          </>
        )}

        {/* 题材交叉：整行宽。只读本地 sector_member 快照，不发外部请求。
            页面当前板块清单直接复用排行结果，避免再打一次接口。 */}
        <ThemeIntersection
          boards={ranking?.boards ?? []}
          pageDate={date ?? ranking?.trade_date ?? null}
        />

        {/* 板块主线共振（S4-C）：同样只读本地快照 + 涨停池 + D+1 日线 */}
        <SectorResonance
          boards={ranking?.boards ?? []}
          pageDate={date ?? ranking?.trade_date ?? null}
        />
      </div>
    </Layout>
  )
}

function Stat({
  label,
  value,
  unit,
  tone = 'text-fg',
  muted = false,
}: {
  label: string
  value: string
  unit?: string
  tone?: string
  muted?: boolean
}) {
  return (
    <div className="flex-1 bg-ink-900 px-4 py-2.5">
      <div className="text-[13px] tracking-[0.1em] text-fg-dim">{label}</div>
      <div
        className={`num mt-1 leading-tight ${
          muted ? 'text-[13px] text-fg-muted' : `text-[19px] font-semibold ${tone}`
        }`}
      >
        {value}
        {unit && <span className="ml-1 text-[13px] text-fg-dim">{unit}</span>}
      </div>
    </div>
  )
}

function Cell({
  label,
  value,
  tone = 'text-fg',
}: {
  label: string
  value: string
  tone?: string
}) {
  return (
    <div className="bg-ink-900 px-3 py-2">
      <div className="text-[13px] text-fg-dim">{label}</div>
      <div className={`num mt-0.5 truncate text-[14px] ${tone}`} title={value}>
        {value}
      </div>
    </div>
  )
}

function BoardTable({
  boards,
  withLimitUp,
  selected,
  compareCodes,
  onSelect,
}: {
  boards: SectorQuote[]
  withLimitUp: boolean
  selected: string | null
  compareCodes: string[]
  onSelect: (code: string) => void
}) {
  // 默认按涨跌幅降序 —— 这是「今天什么在涨」最直接的答案，
  // 也与后端返回的顺序一致，所以首屏看到的和以前完全一样
  const [sort, shown] = useSort(boards, BOARD_SORTS, { key: 'pct_chg' })

  return (
    <div className="max-h-[760px] overflow-auto">
      <table className="grid-table">
        <thead>
          <tr>
            <SortTh sortKey="name" align="left" {...sort}>
              板块
            </SortTh>
            <SortTh sortKey="pct_chg" {...sort}>
              涨跌幅
            </SortTh>
            {withLimitUp && (
              <SortTh sortKey="limit_up_count" {...sort}>
                涨停
              </SortTh>
            )}
            <SortTh sortKey="pct_chg_5d" {...sort}>
              近 5 日
            </SortTh>
            <SortTh sortKey="amount" {...sort}>
              成交额
            </SortTh>
          </tr>
        </thead>
        <tbody>
          {shown.map((board) => (
            <tr
              key={board.code}
              onClick={() => onSelect(board.code)}
              className={`cursor-pointer ${selected === board.code ? 'bg-ink-700' : ''}`}
            >
              <td className="!text-left">
                <button
                  type="button"
                  aria-pressed={selected === board.code}
                  onClick={(event) => {
                    event.stopPropagation()
                    onSelect(board.code)
                  }}
                  className="text-left text-fg underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                >
                  {board.name}
                </button>
                {compareCodes.includes(board.code) && (
                  <span className="ml-1.5 text-[12px] text-accent">对比中</span>
                )}
              </td>
              <td>
                <span className={`num ${toneOf(board.pct_chg)}`}>{fmtPct(board.pct_chg)}</span>
              </td>
              {withLimitUp && (
                <td>
                  {/*
                    0 与「取不到」必须分开显示：精选口径下 270 个板块里有 9 成
                    当天就是 0 家涨停（事实），只有拿到 null 才是缺数据。
                    一律画成「—」会把「这个板块今天没有涨停股」读成「不知道」，
                    也跟右边详情卡的「0 只」自相矛盾。
                  */}
                  <span
                    className={`num ${
                      board.limit_up_count ? 'text-up' : 'text-fg-dim'
                    }`}
                  >
                    {board.limit_up_count === null ? '—' : (board.limit_up_count ?? 0)}
                  </span>
                </td>
              )}
              <td>
                <span className={`num ${toneOf(board.pct_chg_5d)}`}>
                  {fmtPct(board.pct_chg_5d)}
                </span>
              </td>
              <td>
                <span className="num text-fg-muted">{fmtAmount(board.amount)}</span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** 板块成分股各列的排序口径。连板为空 = 当天没涨停，按 0 参与比较 */
const MEMBER_SORTS: SortSpecs<SectorMembers['members'][number]> = {
  code: { value: (stock) => stock.code, first: 'asc' },
  name: { value: (stock) => stock.name, first: 'asc' },
  pct_chg: { value: (stock) => stock.pct_chg },
  close: { value: (stock) => stock.close },
  amount: { value: (stock) => stock.amount },
  turnover: { value: (stock) => stock.turnover },
  consecutive: { value: (stock) => stock.consecutive ?? 0 },
}

/** 「复制整表」的列口径：与表头一一对应，取原始值方便在 Excel 里再算 */
const MEMBER_COPY_COLUMNS: TableColumn<SectorMembers['members'][number]>[] = [
  { label: '代码', value: (stock) => stock.code },
  { label: '名称', value: (stock) => stock.name },
  { label: '涨跌幅', value: (stock) => stock.pct_chg },
  { label: '最新价', value: (stock) => stock.close },
  { label: '成交额', value: (stock) => stock.amount },
  { label: '换手率', value: (stock) => stock.turnover },
  { label: '连板', value: (stock) => stock.consecutive },
]

function MemberTable({ members }: { members: SectorMembers['members'] }) {
  // 首屏不排，保持后端顺序（已按涨跌幅降序）；点列头才排
  const [sort, shown] = useSort(members, MEMBER_SORTS, { key: null })

  return (
    <>
      {shown.length > 0 && (
        <div className="flex justify-end px-4 py-1.5">
          <TableCopyActions rows={shown} columns={MEMBER_COPY_COLUMNS} className="ml-3" />
        </div>
      )}
      <div className="max-h-[420px] overflow-auto">
        <table className="grid-table">
          <thead>
            <tr>
              <SortTh sortKey="code" {...sort}>代码</SortTh>
              <SortTh sortKey="name" align="left" {...sort}>名称</SortTh>
              <SortTh sortKey="pct_chg" {...sort}>涨跌幅</SortTh>
              <SortTh sortKey="close" {...sort}>最新价</SortTh>
              <SortTh sortKey="amount" {...sort}>成交额</SortTh>
              <SortTh sortKey="turnover" {...sort}>换手率</SortTh>
              <SortTh sortKey="consecutive" {...sort}>连板</SortTh>
            </tr>
          </thead>
          <tbody>
            {shown.map((stock) => (
              <tr
                key={stock.code}
                onClick={() => {
                  // 点行时把当前板块成分股存下，个股页就能 ← → 前后翻
                  rememberStockList(shown.map((item) => item.code))
                }}
              >
                <td className="!text-left">
                  {/* 代码与名称都是入口：用户读的是名称，只有代码可点的话，
                      点名称会「什么都不发生」，看着就像页面上没有日K可看 */}
                  <StockLink code={stock.code} className="num text-fg-muted">
                    {stock.code}
                  </StockLink>
                </td>
                <td className="!text-left">
                  <StockLink code={stock.code}>{stock.name ?? stock.code}</StockLink>
                  <QuickResearch code={stock.code} />
                </td>
                <td>
                  <span className={`num ${toneOf(stock.pct_chg)}`}>
                    {fmtPct(stock.pct_chg)}
                  </span>
                </td>
                <td>
                  <span className="num">{fmtNum(stock.close, 2)}</span>
                </td>
                <td>
                  <span className="num text-fg-muted">{fmtAmount(stock.amount)}</span>
                </td>
                <td>
                  <span className="num text-fg-muted">
                    {fmtNum(stock.turnover, 2, '%')}
                  </span>
                </td>
                <td>
                  {stock.consecutive ? (
                    <span
                      className={`num ${stock.consecutive >= 3 ? 'text-accent' : 'text-up'}`}
                    >
                      {stock.consecutive} 板
                    </span>
                  ) : (
                    <span className="num text-fg-dim">—</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

/**
 * 板块指数接口只给收盘价，库里存的是逐日涨跌幅，所以详情图用**逐日涨跌幅柱状图**
 * 而不是走势线 —— 从任意起点复利出来的「指数」纵轴没有真实含义，不如直接看每天涨跌。
 */
function buildSeriesOption(series: SectorSeries): ChartOption {
  return {
    grid: { ...GRID, top: 18, bottom: 4 },
    tooltip: {
      ...TOOLTIP,
      trigger: 'axis' as const,
      axisPointer: { type: 'shadow' as const },
      // ECharts 对空值点传给 formatter 的是 '-'，不是 null，都要归成占位符
      formatter: (params: unknown) => {
        const items = params as { dataIndex: number }[]
        const index = items?.[0]?.dataIndex ?? 0
        const pct = series.pct_chg[index]
        const amount = series.amount[index]
        return [
          `${echarts.format.encodeHTML(String(series.dates[index] ?? ''))}`,
          `涨跌幅 ${pct == null ? '—' : fmtPct(pct)}`,
          `成交额 ${amount == null ? '—' : fmtAmount(amount)}`,
        ].join('<br/>')
      },
    },
    xAxis: {
      type: 'category' as const,
      data: series.dates.map(fmtShortDate),
      axisLabel: { ...AXIS_LABEL, interval: Math.ceil(series.dates.length / 8) },
      axisLine: AXIS_LINE,
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value' as const,
      axisLabel: { ...AXIS_LABEL, formatter: '{value}%' },
      splitLine: SPLIT_LINE,
      axisLine: { show: false },
    },
    series: [
      {
        type: 'bar' as const,
        name: '涨跌幅',
        barMaxWidth: 16,
        data: series.pct_chg.map((value) => ({
          value,
          itemStyle: { color: value != null && value < 0 ? CHART.down : CHART.up },
        })),
      },
    ],
  }
}

/** 对比图：多条净值曲线。纵轴只能看相对强弱，所以 tooltip 直接给相对起点的涨跌幅。 */
function buildCompareOption(data: SectorCompare): ChartOption {
  const series = data.series.map((item, index) => {
    const color = SERIES_PALETTE[index % SERIES_PALETTE.length]
    return {
      type: 'line' as const,
      name: item.name,
      data: item.values,
      symbol: 'none',
      // 缺值不插值：链路断开比连出一条假线诚实
      connectNulls: false,
      lineStyle: { width: 1.6, color },
      itemStyle: { color },
    }
  })

  return {
    grid: { ...GRID, top: 44, bottom: 4 },
    legend: { ...LEGEND, top: 2, data: series.map((item) => item.name) },
    tooltip: {
      ...TOOLTIP,
      trigger: 'axis' as const,
      axisPointer: { type: 'line' as const, lineStyle: { color: CHART.fgDim, type: 'dashed' as const } },
      formatter: (params: unknown) => {
        const items = params as { dataIndex: number; seriesName: string; value?: unknown; marker?: string }[]
        if (!items?.length) return ''
        const lines = items.map((item) => {
          const value = typeof item.value === 'number' ? item.value : null
          // seriesName 是板块名（外部数据），marker 是 ECharts 自己生成的色块 HTML，
          // 只转义前者
          return `${item.marker ?? ''}${echarts.format.encodeHTML(item.seriesName ?? '')} ${
            value == null ? '—' : fmtPct(value - data.base)
          }`
        })
        return [
          `${echarts.format.encodeHTML(String(data.dates[items[0].dataIndex] ?? ''))}`,
          ...lines,
        ].join('<br/>')
      },
    },
    xAxis: {
      type: 'category' as const,
      data: data.dates.map(fmtShortDate),
      axisLabel: { ...AXIS_LABEL, interval: Math.ceil(data.dates.length / 8) },
      axisLine: AXIS_LINE,
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value' as const,
      scale: true,
      axisLabel: AXIS_LABEL,
      splitLine: SPLIT_LINE,
      axisLine: { show: false },
    },
    series,
  }
}
