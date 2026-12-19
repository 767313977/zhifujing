import type {
  AdminStatus,
  AdvanceDecline,
  AnomalyMap,
  AuctionAnomaly,
  AuctionAnomalyQuery,
  AuctionBoards,
  AuctionList,
  AuctionQuery,
  Breadth,
  CbDetail,
  CbRadar,
  CbScreen,
  CbScreenQuery,
  CbStockBond,
  ChipDistribution,
  EtfCategoryRow,
  EtfDetail,
  EtfScreen,
  EtfScreenQuery,
  EtfTrack,
  EtfRelated,
  DdeBoard,
  DdeOrder,
  Erp,
  EtfFlowBoard,
  FirstBoardBoard,
  FirstBoardTrack,
  FundFlowHistoryOut,
  FundFlowMatrixOut,
  EtfFlowOrder,
  EtfIndustryBoard,
  EtfNetFlow,
  FearGreed,
  FqMode,
  FundFlowOverview,
  FundsSeries,
  FuturesSeries,
  FuturesBasis,
  IndexHistory,
  IndustryBreadth,
  IndustryStocks,
  InstitutionBoard,
  InstitutionOrder,
  Invite,
  KPeriod,
  LadderBoard,
  LimitPool,
  LimitThemes,
  LhbItem,
  LhbSeatDetail,
  LhbSeatHistory,
  MarginTemp,
  MarketOverview,
  Me,
  Member,
  NhNl,
  Northbound,
  Obv,
  PoolType,
  QualityOverview,
  QualityTimeline,
  SectorResonance,
  Workbench,
  PatternCount,
  PatternHitsPage,
  PatternMeta,
  PatternScorecardOut,
  PatternActionSummary,
  PatternSummary,
  PatternTrack,
  PatternTrackDetail,
  PlanExecuteIn,
  PlanExecuteOut,
  PlanFromSignalIn,
  PlanFromSignalOut,
  PlanStats,
  PoolStandingOut,
  PositionIn,
  PositionOut,
  PositionRow,
  PremarketSummary,
  PromotionFunnel,
  PromotionFunnelDates,
  PromotionSeries,
  RelayTemp,
  ReviewNote,
  NoteSummary,
  RiskPref,
  RiskStatus,
  StockRiskBadges,
  ThemeBoard,
  RotationLeaderDay,
  RotationMetric,
  RpsBoard,
  RpsTrack,
  SectorCompare,
  SectorRpsBoard,
  SectorRpsMembers,
  SectorStockBoard,
  SectorStockTrack,
  SectorTrack,
  SectorFundFlowOut,
  SectorHeat,
  SectorMembers,
  SectorRanking,
  SectorRotation,
  SectorSeries,
  SectorTaxonomy,
  ThemeSearch,
  Sentiment,
  SentimentNextDay,
  SentimentNextDayQuery,
  JournalReasonSuggestion,
  AnalysisSnapshot,
  StockAnalysis,
  StockDailyRow,
  StockDde,
  StockLimitRecord,
  StockNews,
  StockNotices,
  StockProfile,
  StockReports,
  StockResearchContext,
  StockThemes,
  StockUnlocks,
  TradeJournalIn,
  TradeJournalOut,
  TradeJournalRow,
  TradePlanIn,
  TradePlanOut,
  TradePlanRow,
  TradePlanSuggestionsOut,
  TradeStatsOut,
  TradeTIn,
  TrapCheck,
  ValuationSeries,
  ValuationSummary,
  Volatility,
  WatchlistRow,
  ResearchTrendOut,
  ResearchLowStartOut,
  ResearchSectorOut,
  ResearchStrategy,
} from './types'

const BASE = '/api'

/**
 * 默认请求超时（毫秒）。**必须要有超时**：`fetch` 本身不会超时，弱网下一条请求挂住
 * 就是**永久等待** —— 页面停在「请稍候…」或空白页，用户只能自己刷新（2026-10-10 修）。
 */
const DEFAULT_TIMEOUT_MS = 30_000

/**
 * 长任务的超时（10 分钟）。与线上 nginx 的 `proxy_read_timeout 600s` 对齐 —— 超过它
 * nginx 也会先掐，给到同一个上限就够。用在**真的会跑很久**的三个接口上：
 * 历史回补、自选同步、单只同步（后两个要按年的跨度去问 iFinD）。
 */
const LONG_TIMEOUT_MS = 600_000

/**
 * 「确认登录态」用的超时，单独给一个**更短**的值。
 *
 * 这一步挡在**整页渲染之前**（见 `lib/auth.tsx` 的 RequireAuth：没确认完就渲染一个
 * 空白 div），所以这里等 30 秒 = 白屏 30 秒。10 秒足够一个正常请求跑完，
 * 超了就当「没登录」去登录页，比干等强。
 */
const AUTH_CHECK_TIMEOUT_MS = 10_000

/**
 * 收到 401 时发的自定义事件。定义在这里（而不是 lib/auth.tsx）是为了**避免循环导入**：
 * auth.tsx 要用 api，而这个事件要用在 api 里 —— 只能有一个方向。
 */
export const UNAUTHORIZED_EVENT = 'fupan:unauthorized'

/**
 * 自选股增删后发的事件。`WatchlistProvider` 收到就重拉一次名单，
 * 于是全站 `StockLink` 上的 ★ 不用刷新页面就能跟着变。
 *
 * 放在 api 层而不是各个页面里：增删自选的入口不止一个（个股页、自选页），
 * 漏掉任何一处都会让别的页面显示过期的高亮。
 */
export const WATCHLIST_CHANGED_EVENT = 'fupan:watchlist-changed'

function notifyWatchlistChanged() {
  window.dispatchEvent(new Event(WATCHLIST_CHANGED_EVENT))
}

/**
 * 带 HTTP 状态码的错误（2026-10-22 加）。
 *
 * 为什么要它：增强读数那几个接口（恐贪 / 宽度 / ERP…）在库里还没有数据时
 * 后端就返回 **404**，那是正常的「暂无数据」；而 500 / 超时才是真的出错。
 * 只拿 `Error.message` 分不出来 —— 404 的 detail 也写着「暂无数据」。
 */
export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

/**
 * 这个错误是不是「暂无数据」而不是「接口出错」（2026-10-23 加）。
 *
 * 后端对「库里还没有这条数据 / 这个交易日没有数据」的接口返回 **404**，那是正常空态；
 * 页面应该渲染「暂无数据」，只有 5xx / 超时 / 断网才显示「接口出错」。全站统一走这个
 * 判据，免得每个页面各写一份 `err.status === 404`（也避免有人拿 message 猜）。
 */
export function isNoDataError(err: unknown): boolean {
  return err instanceof ApiError && err.status === 404
}

/** `request` 的额外开关。 */
interface RequestOptions {
  /**
   * 401 时**不派发**全站 `UNAUTHORIZED_EVENT`（2026-10-28 复查）。
   *
   * 只该给启动时那次 `/auth/me` 用：它是「我登录了吗」的探测，不是「会话在使用中失效」。
   * 原来它和普通请求走同一条路 —— 401 先派发事件、`AuthProvider` 立刻 `setMe(null)`,
   * 于是**用户在慢网下先完成登录、这次探测晚到的 401 又把人踢回登录页**。
   * 探测自己的 catch 里已经处理了「没登录」，不需要再触发全站登出。
   */
  silent401?: boolean
}

/* ------------------------------------------------------------------
 * V5.4 H：并发只读 GET 的在途请求共享（dedupe）。
 *
 * 只对**已由后端源码确认只读、无副作用**且参数完全相同的并发读取共享同一个
 * 在途 Promise；不引入跨请求缓存：
 * - 请求 settle（成功/失败）立刻从表中移除 → 失败不长期缓存，下次/手动刷新重新请求；
 * - key 带 `authEpoch`：登录、登出、重登、换账号（见 lib/auth.tsx 的 resetAuthScope）
 *   都会自增代次，旧会话的迟到响应不会污染新会话；
 * - 未列入白名单的路径（尤其任何可能触发外部取数/写库的 GET）保持原行为。
 * ------------------------------------------------------------------ */
const IN_FLIGHT_SAFE_GET_PATTERNS: RegExp[] = [
  /^\/watchlist$/,
  /^\/note\/summary\?/,
  /^\/stock\/risk-badges\?/,
]

/** 身份切换事件名：由 lib/auth.tsx 派发，避免本模块与该文件形成循环依赖（也便于测试 mock client）。 */
export const AUTH_SCOPE_EVENT = 'fupan:auth-scope-reset'

let authEpoch = 0
const inFlightReads = new Map<string, Promise<unknown>>()

/** 身份代次切换（登录 / 登出 / 401 / 跨标签页同步）时更新；旧在途请求不再被新会话复用。 */
export function resetAuthScope(): void {
  authEpoch += 1
}

if (typeof window !== 'undefined') {
  window.addEventListener(AUTH_SCOPE_EVENT, () => resetAuthScope())
}

/** 仅供测试/诊断：当前在途共享请求数。 */
export function inFlightReadCount(): number {
  return inFlightReads.size
}

function dedupeKeyFor(path: string, init?: RequestInit): string | null {
  const method = (init?.method ?? 'GET').toUpperCase()
  if (method !== 'GET') return null
  if (!IN_FLIGHT_SAFE_GET_PATTERNS.some((pattern) => pattern.test(path))) return null
  return `${authEpoch}:${path}`
}

function request<T>(
  path: string,
  init?: RequestInit,
  timeoutMs = DEFAULT_TIMEOUT_MS,
  options: RequestOptions = {},
): Promise<T> {
  const key = dedupeKeyFor(path, init)
  if (!key) return requestRaw<T>(path, init, timeoutMs, options)
  const existing = inFlightReads.get(key)
  if (existing) return existing as Promise<T>
  const task = requestRaw<T>(path, init, timeoutMs, options)
  inFlightReads.set(key, task as Promise<unknown>)
  const cleanup = () => {
    if (inFlightReads.get(key) === (task as Promise<unknown>)) inFlightReads.delete(key)
  }
  task.then(cleanup, cleanup)
  return task
}

async function requestRaw<T>(
  path: string,
  init?: RequestInit,
  timeoutMs = DEFAULT_TIMEOUT_MS,
  options: RequestOptions = {},
): Promise<T> {
  // 为什么手写 AbortController、不用更短的 `AbortSignal.timeout()`：后者要
  // Chrome 103+ / Safari 16.4+，而本站会在手机套壳浏览器（微信 / QQ / 夸克）里打开，
  // 手写这几行到处都能跑。
  const controller = new AbortController()
  // 区分「超时」与「调用方主动取消」：两者都会让 fetch 抛 AbortError，但只有前者
  // 该被翻成「超时」给用户看。
  let timedOut = false
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)
  // 合并调用方的 signal 那段代码已删（2026-10-22 体检）：全站没有一个调用方传 signal
  // （切票 / 卸载都是靠页面内的 `seqRef` 丢过期响应），留着只是一段永远不执行的死代码。
  try {
    // `credentials: 'same-origin'`：登录态在 HttpOnly cookie 里，不带它就等于没登录。
    // 同源请求浏览器默认也会带，但显式写出来 —— 将来若改成跨域部署，这里不会静默失效。
    const response = await fetch(`${BASE}${path}`, {
      credentials: 'same-origin',
      ...init,
      signal: controller.signal,
    })
    if (!response.ok) {
      // 后端把可读原因放在 detail 里（如「暂无数据，请先执行采集」）。
      // HTTP/2 下 statusText 恒为空，只拼状态码会显示成「504 」这种半截文案，所以空时
      // 兜底成「HTTP 504」（2026-10-10 用户看到的就是「504 」）。
      let detail = response.statusText
        ? `${response.status} ${response.statusText}`
        : `HTTP ${response.status}`
      try {
        const body = (await response.json()) as { detail?: unknown }
        const fromDetail = formatDetail(body.detail)
        if (fromDetail) detail = fromDetail
      } catch {
        // 响应不是 JSON，保留状态文本
      }
      if (response.status === 401) {
        // 会话**在使用中**失效（闲置过期 / 在别处改了密码 / 被停用）时，页面早就渲染出来了，
        // RequireAuth 不会再跑。靠这个事件让 AuthProvider 清掉用户，下一次渲染自动跳登录页。
        // （这里不再抛专门的错误类型：没有调用方按类型分支，跳转全靠上面这个事件。）
        // ⚠️ 启动时那次 `/auth/me` 传 `silent401`：它是「登没登录」的探测，它自己的
        // catch 已经把「没登录」处理掉了；再派发事件会把「刚登录成功、探测才返回」的
        // 用户清掉（2026-10-28 复查）。
        if (!options.silent401) {
          window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
        }
        throw new ApiError(detail, response.status)
      }
      throw new ApiError(detail, response.status)
    }
    // 读**响应体**也要在超时保护内：`fetch` resolve 只代表收到了响应头，弱网下 body
    // 传到一半卡住时 `response.json()` 会一直挂着，页面永远「加载中」。所以这里不提前
    // `clearTimeout`，等 body 读完由 finally 一起清（2026-10-10 修）。
    //
    // ⚠️ 2xx 但**不是 JSON** 的响应也要翻成人话（2026-10-28 体检）：反代/网关出错时
    // 可能回 200 + 一段 HTML，`response.json()` 抛的 `SyntaxError` 既不是 DOMException
    // 也不是 TypeError，会被原样 rethrow，页面直接把
    // `Unexpected token '<', "<!doctype "...` 印给用户，而且它不再是 `ApiError`
    //（`isNoDataError` 与状态码判断全部失效）。
    try {
      return (await response.json()) as T
    } catch {
      throw new ApiError(
        `接口返回的不是 JSON（可能被网关改写）：${path}`,
        response.status,
      )
    }
  } catch (err) {
    // 这里接住的是**没拿到响应**的失败：超时 / 连接被重置 / 断网 / DNS 失败。
    // 不接的话浏览器把它抛成 `TypeError: Failed to fetch` 直接显示在页面上
    //（2026-10-10 用户看到的就是这句）—— 对着英文原文没法判断该做什么，而且看着像
    // 服务器在超时，实际是**请求根本没走完**。所以翻成人话，并带上出错的接口名。
    if (err instanceof DOMException && err.name === 'AbortError') {
      // 调用方主动取消（切票 / 卸载）时原样抛出，交给上层按「这次请求不再需要」处理，
      // 别谎报成超时。
      if (!timedOut) throw err
      throw new Error(`请求超时（${timeoutMs / 1000} 秒无响应）：${path}`)
    }
    if (err instanceof TypeError) {
      throw new Error(`网络中断或超时，请重试：${path}`)
    }
    throw err
  } finally {
    clearTimeout(timer)
  }
}

/**
 * 把后端的 `detail` 拼成给人看的文案。
 *
 * - 字符串：原样返回（业务错误都是这种，如「暂无数据，请先执行采集」）。
 * - 数组：FastAPI 422 校验错误的形态，每项是 `{loc, msg, type}`。直接 `String()` 会
 *   显示成 `[object Object]`（2026-10-10 用户看到的就是这个），所以把 `loc` 与 `msg` 拼起来。
 * - 其它：返回 null，让调用方退回状态码文案。
 */
function formatDetail(detail: unknown): string | null {
  if (typeof detail === 'string' && detail) return detail
  if (Array.isArray(detail)) {
    const lines = detail
      .map((item) => {
        if (typeof item === 'string') return item
        if (item && typeof item === 'object') {
          const { loc, msg } = item as { loc?: unknown; msg?: unknown }
          // loc 形如 ['body', 'username']，去掉来源前缀（body/query/path）只留下字段名
          const where = Array.isArray(loc)
            ? loc
                .filter((part) => part !== 'body' && part !== 'query' && part !== 'path')
                .join('.')
            : ''
          return [where, typeof msg === 'string' ? msg : ''].filter(Boolean).join('：')
        }
        return ''
      })
      .filter(Boolean)
    if (lines.length > 0) return lines.join('；')
  }
  return null
}

/** POST / PUT / PATCH 带 JSON body。抽出来只为少写三行样板。 */
function send<T>(
  method: 'POST' | 'PUT' | 'PATCH',
  path: string,
  body?: unknown,
  timeoutMs?: number,
): Promise<T> {
  return request<T>(
    path,
    {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    },
    timeoutMs,
  )
}

function withDate(path: string, date?: string | null): string {
  if (!date) return path
  // 路径自带查询串时要用 & 接，否则第二个参数会被并进前一个参数值里
  return `${path}${path.includes('?') ? '&' : '?'}date=${date}`
}

export const api = {
  overview: (date?: string | null) =>
    request<MarketOverview>(withDate('/market/overview', date)),

  sentimentSeries: (days = 60) =>
    request<Sentiment[]>(`/market/sentiment?days=${days}`),

  /**
   * 情绪环境 × 次日表现（S1-B）：D 日分组 → D+1 实际日线。
   * 只读本地库；D+1 未到齐的日期由后端标 PENDING，`avg_pct` 为 null（不是 0）。
   */
  sentimentNextDay: (options: SentimentNextDayQuery = {}) => {
    const q = new URLSearchParams()
    q.set('days', String(options.days ?? 60))
    if (options.group) q.set('group', options.group)
    if (options.metric) q.set('metric', options.metric)
    if (options.includePending != null) {
      q.set('include_pending', options.includePending ? 'true' : 'false')
    }
    if (options.date) q.set('date', options.date)
    return request<SentimentNextDay>(`/sentiment/next-day?${q.toString()}`)
  },

  /**
   * S4-C：板块主线共振（只读本地库，会员成员 × 连板梯队 × D+1 描述统计）。
   * AND 缺板块 → UNVERIFIABLE；D+1 未到齐 → PENDING（不写 0%）。
   */
  sectorResonance: (params: {
    sectorCodes: string[]
    mode?: 'AND' | 'OR'
    market?: 'all' | 'sh' | 'sz' | 'bj'
    date?: string | null
    limit?: number
    offset?: number
  }) => {
    const q = new URLSearchParams()
    q.set('sector_codes', params.sectorCodes.join(','))
    q.set('mode', params.mode ?? 'AND')
    q.set('market', params.market ?? 'all')
    q.set('limit', String(params.limit ?? 100))
    q.set('offset', String(params.offset ?? 0))
    if (params.date) q.set('date', params.date)
    return request<SectorResonance>(`/sectors/resonance?${q.toString()}`)
  },

  /**
   * S4-B：盘后数据可信度控制台（只读诊断）。
   * 不补采、不修库；缺口原因见每个 item 的 `reason_codes`。
   */
  qualityOverview: (date?: string | null, days = 30) => {
    const q = new URLSearchParams()
    q.set('days', String(days))
    if (date) q.set('date', date)
    return request<QualityOverview>(`/quality/overview?${q.toString()}`)
  },

  qualityTimeline: (source: string, days = 120) =>
    request<QualityTimeline>(
      `/quality/timeline?source=${encodeURIComponent(source)}&days=${days}`,
    ),

  // 盘后主线研究工作台（S5-C）：只读聚合，不触发采集
  workbench: (params: {
    date?: string | null
    sectorCodes?: string | null
    mode?: string
    market?: string
    view?: string
    limit?: number
    offset?: number
    stock?: string | null
  }) => {
    const q = new URLSearchParams()
    if (params.date) q.set('date', params.date)
    if (params.sectorCodes) q.set('sector_codes', params.sectorCodes)
    q.set('mode', params.mode ?? 'AND')
    q.set('market', params.market ?? 'all')
    q.set('view', params.view ?? 'overview')
    q.set('limit', String(params.limit ?? 50))
    q.set('offset', String(params.offset ?? 0))
    if (params.stock) q.set('stock', params.stock)
    return request<Workbench>(`/research/workbench?${q.toString()}`)
  },

  // 上限 250（后端 le=250）。不传就只有 60 天，日期下拉能往回翻多远全看这个值
  dates: (days = 250) => request<string[]>(`/market/dates?days=${days}`),

  indexHistory: (days = 120) =>
    request<IndexHistory>(`/market/index-history?days=${days}`),

  // 恐贪指数曲线。下限 20 天由后端把关（它是「一年分位」的合成值，几天看不出形态）。
  // 默认取 250：与后端的分位窗口等长，图上才能看出完整的一轮情绪摆动（底部有缩放条）
  fearGreed: (days = 250) => request<FearGreed>(`/market/fear-greed?days=${days}`),

  // 市场宽度温度计曲线。默认 250 天 ≈ 一年：年线上方占比这种慢变量要一年才看得出周期
  breadth: (days = 250) => request<Breadth>(`/market/breadth?days=${days}`),

  // 短线接力温度曲线。默认与恐贪同长（120 ≈ 半年）
  relayTemp: (days = 120) => request<RelayTemp>(`/market/relay-temp?days=${days}`),

  // 期指年化基差曲线。默认 250 天 ≈ 一年：贴水的季节性（分红季、对冲需求）要一年才完整
  futuresBasis: (days = 250) =>
    request<FuturesBasis>(`/market/futures-basis?days=${days}`),

  // ERP 股债性价比曲线。默认 250：与后端分位窗口等长，股债性价比看的就是年度周期
  erp: (days = 250) => request<Erp>(`/market/erp?days=${days}`),

  // NH-NL 新高新低扩散曲线。默认 250 ≈ 一年：顶底背离要一段完整趋势才看得出
  nhNl: (days = 250) => request<NhNl>(`/market/nh-nl?days=${days}`),

  // 量能潮 OBV 曲线。默认 250：与后端成交额分位窗口等长，量能潮汐是年度尺度
  obv: (days = 250) => request<Obv>(`/market/obv?days=${days}`),

  // ETF 净申赎曲线。默认 250 ≈ 一年：份额的申赎潮与指数周期对齐
  etfNetFlow: (days = 250) => request<EtfNetFlow>(`/market/etf-net-subscription?days=${days}`),

  // 两融杠杆温度曲线。默认 250 ≈ 一年（与 margin_daily 的深度相称）
  marginTemp: (days = 250) => request<MarginTemp>(`/market/margin-temp?days=${days}`),

  // 行业宽度（当日横截面，无参数 —— 逐日算时间序列太慢，见后端端点说明）
  industryBreadth: () => request<IndustryBreadth>('/market/industry-breadth'),

  // 北向活跃度曲线。默认 250 ≈ 一年（与 hsgt_daily 的深度相称）
  northboundActivity: (days = 250) =>
    request<Northbound>(`/market/northbound-activity?days=${days}`),

  // 中国波指（QVIX）曲线。默认 250 ≈ 一年（与分位窗口等长）
  volatility: (days = 250) => request<Volatility>(`/market/volatility?days=${days}`),

  limitPool: (type: PoolType, date?: string | null) =>
    request<LimitPool>(
      date ? `/limit/pool?type=${type}&date=${date}` : `/limit/pool?type=${type}`,
    ),

  lhb: (date?: string | null) => request<LhbItem[]>(withDate('/lhb', date)),

  /** 某只票某日的买卖前五席位（本地已采集的明细，不触发外部请求） */
  lhbSeats: (date: string, code: string) =>
    request<LhbSeatDetail>(
      `/lhb/seats?date=${encodeURIComponent(date)}&code=${encodeURIComponent(code)}`,
    ),

  /** 按营业部名反查近期上榜过的个股 */
  lhbSeatHistory: (seatName: string, days = 90) =>
    request<LhbSeatHistory>(
      `/lhb/seats/history?seat_name=${encodeURIComponent(seatName)}&days=${days}`,
    ),

  sectorRanking: (taxonomy: SectorTaxonomy, date?: string | null) =>
    request<SectorRanking>(
      withDate(`/sectors/ranking?taxonomy=${taxonomy}`, date),
    ),

  sectorSeries: (code: string, days = 30, date?: string | null) =>
    request<SectorSeries>(
      withDate(`/sectors/series?code=${encodeURIComponent(code)}&days=${days}`, date),
    ),

  sectorCompare: (codes: string[], days = 30, date?: string | null) =>
    request<SectorCompare>(
      withDate(
        `/sectors/compare?codes=${encodeURIComponent(codes.join(','))}&days=${days}`,
        date,
      ),
    ),

  sectorMembers: (code: string, date?: string | null) =>
    request<SectorMembers>(
      withDate(`/sectors/members?code=${encodeURIComponent(code)}`, date),
    ),

  /**
   * 题材 AND / OR 交叉检索（只读本地成员快照）。
   *
   * `asOf` 缺省表示用最近一个快照日；显式传日期时后端只向过去解析，
   * 不会拿未来快照顶替，`is_exact_date` 会说明是否精确命中。
   */
  themeSearch: (params: {
    sectorCodes: string[]
    mode: 'AND' | 'OR'
    market: 'all' | 'sh' | 'sz' | 'bj'
    asOf?: string | null
    limit?: number
    offset?: number
  }) => {
    const query = new URLSearchParams()
    query.set('sector_codes', params.sectorCodes.join(','))
    query.set('mode', params.mode)
    query.set('market', params.market)
    if (params.asOf) query.set('as_of', params.asOf)
    query.set('limit', String(params.limit ?? 100))
    query.set('offset', String(params.offset ?? 0))
    return request<ThemeSearch>(`/sectors/theme-search?${query.toString()}`)
  },

  sectorHeat: (date?: string | null) => request<SectorHeat>(withDate('/sectors/heat', date)),

  sectorRotation: (
    taxonomy: SectorTaxonomy,
    options: { days: number; top: number; metric: RotationMetric },
    date?: string | null,
  ) =>
    request<SectorRotation>(
      withDate(
        `/sectors/rotation?taxonomy=${taxonomy}&days=${options.days}` +
          `&top=${options.top}&metric=${options.metric}`,
        date,
      ),
    ),

  /**
   * 矩阵「领涨」行的数据：**选中板块**在最近 N 天的涨停股。
   *
   * 与 `sectorRotation` 分开取：这一行点一次格子换一次，而矩阵本身不变 ——
   * 合在一个请求里的话，每点一下整个面板都会进 loading（那里面板整块变「加载中…」）。
   */
  sectorRotationLeaders: (
    taxonomy: SectorTaxonomy,
    options: { days: number; code: string },
    date?: string | null,
  ) =>
    request<RotationLeaderDay[]>(
      withDate(
        `/sectors/rotation/leaders?taxonomy=${taxonomy}&days=${options.days}` +
          `&code=${encodeURIComponent(options.code)}`,
        date,
      ),
    ),

  /**
   * 板块资金流向（**开盘啦口径**：精选 / 行业，与板块页同一套名字）。
   *
   * 净流入 = 该板块**成分股的主力净流入之和**（本项目自己算的口径，见后端
   * `jobs/collect_board_flow.py`），单位亿元。与开盘啦 App 里它自己的板块资金流
   * 不保证相等；`in_amount` / `out_amount` 恒为空。
   */
  sectorFundFlow: (taxonomy: SectorTaxonomy, date?: string | null) =>
    request<SectorFundFlowOut>(
      withDate(`/sectors/fund-flow?taxonomy=${taxonomy}`, date),
    ),

  /**
   * 各板块的**近 N 日累计净流入**曲线（与 `sectorFundFlow` 同一份数据，后端按日累加）。
   *
   * 与 `sectorFundFlow` 分开取：那个是「那一天的排行」，这个要跨多天，
   * 窗口档位也是独立的。
   */
  sectorFundFlowHistory: (
    taxonomy: SectorTaxonomy,
    options: { days: number },
    date?: string | null,
  ) =>
    request<FundFlowHistoryOut>(
      withDate(
        `/sectors/fund-flow/history?taxonomy=${taxonomy}&days=${options.days}`,
        date,
      ),
    ),

  /**
   * 资金流多日矩阵（与轮动矩阵同一套版式）：列是交易日、行是当日净流入第 N 名。
   *
   * `days` 与累计曲线**共用同一个窗口档位**（都是「近 N 日」）—— 页面上只放一个
   * 选择器，两处一起变；数据量很小，分两个请求取是因为矩阵要按天排名、曲线要按
   * 板块累加，后端的取数方式不同。
   */
  sectorFundFlowMatrix: (
    taxonomy: SectorTaxonomy,
    options: { days: number; top: number },
    date?: string | null,
  ) =>
    request<FundFlowMatrixOut>(
      withDate(
        `/sectors/fund-flow/matrix?taxonomy=${taxonomy}` +
          `&days=${options.days}&top=${options.top}`,
        date,
      ),
    ),

  limitThemes: (date?: string | null) =>
    request<LimitThemes>(withDate('/limit/themes', date)),

  promotion: (days = 15) =>
    request<PromotionSeries>(`/limit/promotion?days=${days}`),

  /**
   * 晋级漏斗：昨日各连板档 → 今日「晋级 / 炸板 / 失败 / 不可验证」。
   *
   * 与 `promotion` 的区别：旧接口只给 promoted/base；这里把质量证据单独拆开，
   * `legacy_rate` 与 `verified_rate` 是两个字段，不能混用。
   */
  promotionFunnel: (
    date?: string | null,
    levels = '1,2,3,4',
    includeStocks = true,
  ) =>
    request<PromotionFunnel>(
      withDate(
        `/limit/promotion-funnel?levels=${encodeURIComponent(levels)}` +
          `&include_stocks=${includeStocks ? 'true' : 'false'}`,
        date,
      ),
    ),

  /** 漏斗可用日期摘要（不携带逐券行）。 */
  promotionFunnelDates: (days = 255) =>
    request<PromotionFunnelDates>(`/limit/promotion-funnel/dates?days=${days}`),

  /**
   * 涨停股票池：按**昨日**连板档分组，看每一档今天晋级 / 失败的情况。
   *
   * 与 `limitPool` 的分工：那个答「今天涨停的是谁」，这个答「昨天那批票今天怎么样了」——
   * 行内**同时**含今日涨停（晋级）与今日炸板（失败），正是它的价值。`date` 缺省取最新交易日。
   */
  ladderBoard: (date?: string) =>
    request<LadderBoard>(date ? `/limit/ladder-board?date=${date}` : '/limit/ladder-board'),

  /**
   * 竞价强度主表（集合竞价，`/api/auction`）。
   *
   * 缺省取**最新有竞价数据的一天**、按**竞价金额降序**。区间筛选含端点，金额单位是**元**。
   * `limit` 上限 1000（后端 le=1000）。
   */
  auctionList: (options: AuctionQuery = {}) => {
    const q = new URLSearchParams()
    if (options.date) q.set('date', options.date)
    if (options.sort) q.set('sort', options.sort)
    if (options.order) q.set('order', options.order)
    if (options.minPct != null) q.set('min_pct', String(options.minPct))
    if (options.maxPct != null) q.set('max_pct', String(options.maxPct))
    if (options.minAmount != null) q.set('min_amount', String(options.minAmount))
    if (options.maxAmount != null) q.set('max_amount', String(options.maxAmount))
    if (options.minRatio != null) q.set('min_ratio', String(options.minRatio))
    if (options.maxRatio != null) q.set('max_ratio', String(options.maxRatio))
    if (options.minTurnover != null) q.set('min_turnover', String(options.minTurnover))
    if (options.maxTurnover != null) q.set('max_turnover', String(options.maxTurnover))
    if (options.minBoards != null) q.set('min_boards', String(options.minBoards))
    if (options.industry) q.set('industry', options.industry)
    if (options.limit != null) q.set('limit', String(options.limit))
    return request<AuctionList>(`/auction?${q.toString()}`)
  },

  /**
   * 板块竞价强度：按**同花顺行业（最后一级）**聚合当日竞价数据
   * （只数 / 平均竞价涨幅 / 总竞价额 / 竞价涨停家数）。
   */
  auctionBoards: (date?: string | null, limit = 20) =>
    request<AuctionBoards>(withDate(`/auction/boards?limit=${limit}`, date)),

  /**
   * 竞价异动：昨日涨停 / 炸板 / 断板与全部竞价记录的 9:25→9:31 表现。
   * 只读本地库；缺 0926 或 0931 时对应字段为 null，不用 0 代替。
   */
  auctionAnomaly: (options: AuctionAnomalyQuery = {}) => {
    const q = new URLSearchParams()
    if (options.date) q.set('date', options.date)
    if (options.group) q.set('group', options.group)
    if (options.sort) q.set('sort', options.sort)
    if (options.order) q.set('order', options.order)
    if (options.limit != null) q.set('limit', String(options.limit))
    return request<AuctionAnomaly>(`/auction/anomaly?${q.toString()}`)
  },

  /**
   * 个股异动图谱：最近 `days` 个交易日里的涨停 / 涨停炸板 / 中大阳线异动，
   * 按同花顺行业末段分组。**整块一次取回，筛选/搜索都在前端内存里做**，不再发请求。
   *
   * 数据全部来自本站库（涨停池 + 本地日线），不联网、不花配额；口径见后端
   * `api/anomaly_map.py`。
   */
  anomalyMap: (days = 22) => request<AnomalyMap>(`/anomaly-map?days=${days}`),

  /**
   * 某个板块（同花顺行业末段名）在某交易日的全部个股 —— 异动页点「板块」的下钻。
   * `date` 不传就取库里最新一天。
   */
  anomalyIndustry: (sector: string, date?: string | null) =>
    request<IndustryStocks>(
      withDate(`/anomaly-map/industry?sector=${encodeURIComponent(sector)}`, date),
    ),

  watchlist: () => request<WatchlistRow[]>('/watchlist'),

  addWatchlist: (code: string, name?: string) =>
    // 后端 POST /watchlist 返回的是完整 WatchlistRow（含 latest_date/close/pct_chg），
    // 不是只有基础字段的 WatchlistItem —— 类型写错会在将来读返回值时给错结论
    request<WatchlistRow>('/watchlist', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code, name }),
    }).then((row) => {
      notifyWatchlistChanged()
      return row
    }),

  removeWatchlist: (code: string) =>
    request<{ ok: boolean }>(`/watchlist/${encodeURIComponent(code)}`, {
      method: 'DELETE',
    }).then((result) => {
      notifyWatchlistChanged()
      return result
    }),

  updateWatchlistNote: (code: string, note: string) =>
    request<WatchlistRow>(`/watchlist/${encodeURIComponent(code)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      // code 在路径里：后端的 PATCH 只收可改字段（WatchlistPatchIn，2026-11-04）
      body: JSON.stringify({ note }),
    }),

  syncWatchlist: (days = 250) =>
    request<{ rows: number }>(`/watchlist/sync?days=${days}`, { method: 'POST' }, LONG_TIMEOUT_MS),

  stockProfile: (code: string) =>
    request<StockProfile>(`/stock/${encodeURIComponent(code)}`),

  /**
   * 个股 K 线。
   *
   * `period` 只影响**后端怎么聚合**（周/月是本地日线重采样出来的，不额外取数）；
   * `days` 是「取多少根日线来聚合」—— 周/月要看长周期，所以要传得比日线大得多。
   * `fq` 是复权方式（三档），`volAdjust` 让成交量跟着同一比例缩放 —— 两者都只影响
   * 价格 / 量，**涨跌停标记始终按原始价判**（后端在复权之前算好、按交易日挂回来）。
   */
  stockDaily: (
    code: string,
    options: { days?: number; fq?: FqMode; volAdjust?: boolean; period?: KPeriod } = {},
  ) => {
    const { days = 120, fq = 'none', volAdjust = false, period = 'day' } = options
    const vol = volAdjust ? '&vol_adjust=1' : ''
    return request<StockDailyRow[]>(
      `/stock/${encodeURIComponent(code)}/daily?days=${days}&period=${period}&fq=${fq}${vol}`,
    )
  },

  stockThemes: (code: string) =>
    request<StockThemes>(`/stock/${encodeURIComponent(code)}/themes`),

  /**
   * S3-C：个股在观察日的「已知 / 未知 / D+1 后验」依据（只读本地库）。
   * `asOf` 缺省时后端用最近交易日；非交易日会 400。
   */
  stockResearchContext: (code: string, asOf?: string | null) => {
    const path = `/stock/${encodeURIComponent(code)}/research-context`
    // 后端参数名是 `as_of`，不能用通用的 `withDate`（它拼的是 `date=`）
    return request<StockResearchContext>(
      asOf ? `${path}?as_of=${encodeURIComponent(asOf)}` : path,
    )
  },

  /**
   * 个股的 **DDE 与主力净流入**（iFinD 口径，日频，单位元）。
   *
   * `days` 是「最近 N 个交易日」（后端 5~100，默认 60）。这两个指标只有 iFinD 有。
   * V5.4 收尾（D06）：函数签名默认值保持冻结（接口契约检查器要求），
   * 个股页默认加载与手动刷新路径显式传 `live=false`（URL 带 live=0）只读本地库，
   * 不触发现取 iFinD（付费配额）与落库写入；后端 `live` 默认值亦保持 true 不变。
   */
  stockDde: (code: string, days = 60, live = true) =>
    request<StockDde>(
      `/stock/${encodeURIComponent(code)}/dde?days=${days}${live ? '' : '&live=0'}`,
    ),

  /** 个股最近的涨停 / 炸板记录（只读本地 limit_pool，不补数）。 */
  stockLimitHistory: (code: string, limit = 60) =>
    request<StockLimitRecord[]>(
      `/stock/${encodeURIComponent(code)}/limit-history?limit=${limit}`,
    ),

  /** 个股最近的龙虎榜记录（只读本地 lhb）。 */
  stockLhb: (code: string, limit = 60) =>
    request<LhbItem[]>(`/stock/${encodeURIComponent(code)}/lhb?limit=${limit}`),

  /**
   * 个股筹码分布（CYQ）：获利比例 / 平均成本 / 70% 与 90% 成本区间 / 筹码峰。
   *
   * 后端**本地计算、零外部请求**（按换手率衰减推演，见 `services/chip.py`）；
   * `days` 是回看的交易日数（后端 60~500，默认 250）。
   */
  stockChips: (code: string, days = 250) =>
    request<ChipDistribution>(`/stock/${encodeURIComponent(code)}/chips?days=${days}`),

  /**
   * 杀猪盘体检：10 个信号，结构化证据优先、新闻只作辅助。
   *
   * `unknown`（数据不足）不投票 —— 页面要把它显示成「未判断」，不能说成安全。
   * `context` 是用户补充的背景（"朋友推荐" / "群里说的" / "老师带单"）；
   * 命中触发词时后端**只上调等级、不改评分**。
   */
  stockTrap: (code: string, context = '') =>
    request<TrapCheck>(
      `/stock/${encodeURIComponent(code)}/trap` +
        (context ? `?context=${encodeURIComponent(context)}` : ''),
    ),

  /**
   * 个股新闻（**东财口径**，按发布时间倒序）。
   *
   * 后端有 **10 分钟进程内缓存**（`NEWS_TTL_SEC=600`），命中缓存不访问东财；
   * 取不到时 `rows` 为空、`note` 说明原因 —— 别把两者混成「这只票没有新闻」。
   * `hidden` 是「只在正文里提到代码」的名单类稿件的条数（有标题命中时被筛掉），
   * 页面上要标出来，别静默丢。
   */
  stockNews: (code: string, limit = 20) =>
    request<StockNews>(`/stock/${encodeURIComponent(code)}/news?limit=${limit}`),

  /**
   * 个股公告（东财数据中心，最近 180 天）。后端带 6 小时落库缓存。
   *
   * `note` 是「取不到 / 真没有」的说明，`stale=true` 表示给的是上次缓存 ——
   * 页面照常显示其它内容，不要把这一块当整页失败。
   */
  stockNotices: (code: string, limit = 10) =>
    request<StockNotices>(`/stock/${encodeURIComponent(code)}/notices?limit=${limit}`),

  /** 机构研报（东财数据中心，缓存 1 天）。`forecast` 是盈利预测，不是目标价。 */
  stockReports: (code: string, limit = 10) =>
    request<StockReports>(`/stock/${encodeURIComponent(code)}/reports?limit=${limit}`),

  /** 未来限售解禁（东财数据中心，缓存 1 天）。比例字段是小数（0.05 = 5%）。 */
  stockUnlock: (code: string, limit = 10) =>
    request<StockUnlocks>(`/stock/${encodeURIComponent(code)}/unlock?limit=${limit}`),

  // --- 交易日志（2026-10-18 清单 #1）---
  /** 全部交易（含收益 / 回撤 / 持有天数 / 止损执行，按买入日倒序）。 */
  journalTrades: () => request<TradeJournalOut>('/journal'),

  createTrade: (payload: TradeJournalIn) =>
    request<TradeJournalRow>('/journal', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updateTrade: (id: number, payload: TradeJournalIn) =>
    request<TradeJournalRow>(`/journal/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteTrade: (id: number) =>
    request<{ ok: boolean }>(`/journal/${id}`, { method: 'DELETE' }),

  // --- 做 T（2026-10-21 做 T 记录需求）---
  /** 给一笔底仓记一次做 T，返回更新后的整行（含 `t_ops`）。 */
  createTradeT: (tradeId: number, payload: TradeTIn) =>
    request<TradeJournalRow>(`/journal/${tradeId}/t`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updateTradeT: (tId: number, payload: TradeTIn) =>
    request<TradeJournalRow>(`/journal/t/${tId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteTradeT: (tId: number) =>
    request<{ ok: boolean }>(`/journal/t/${tId}`, { method: 'DELETE' }),

  /** 按理由 / 情绪档位 / 板块的自成绩单（只统计已平仓）。 */
  journalStats: () => request<TradeStatsOut>('/journal/stats'),

  /**
   * 按「代码 + 买入日」回溯当天命中的形态与题材（填理由用）。
   *
   * 只读库：那天没跑形态扫描、或该票当天没命中，两个列表都是空的 —— 调用方据此
   * 提示「当天没有可比对的记录」，不要自己编一个理由。
   */
  journalSuggest: (code: string, date: string) =>
    request<JournalReasonSuggestion>(
      `/journal/suggest?code=${encodeURIComponent(code)}&date=${encodeURIComponent(date)}`,
    ),

  // --- 次日计划（2026-10-18 清单 #2）---
  plans: (planDate?: string) =>
    request<TradePlanOut>(
      `/plans${planDate ? `?date=${encodeURIComponent(planDate)}` : ''}`,
    ),

  /** 自选股 + 当日形态命中，带 key_levels 里的买点 / 放弃位。 */
  planSuggestions: () => request<TradePlanSuggestionsOut>('/plans/suggestions'),

  createPlan: (payload: TradePlanIn) =>
    request<TradePlanRow>('/plans', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updatePlan: (id: number, payload: TradePlanIn) =>
    request<TradePlanRow>(`/plans/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deletePlan: (id: number) =>
    request<{ ok: boolean }>(`/plans/${id}`, { method: 'DELETE' }),

  /** 从形态 / 悟道名单一键生成明日计划（FEAT-PLAN-LOOP）。 */
  planFromSignal: (payload: PlanFromSignalIn) =>
    request<PlanFromSignalOut>('/plans/from-signal', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  /** 回填实际买入价：写/更新一笔关联交易日志。 */
  executePlan: (id: number, payload: PlanExecuteIn) =>
    request<PlanExecuteOut>(`/plans/${id}/execute`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  /** 手动改计划状态；`status=null` 交回自动同步。 */
  setPlanStatus: (id: number, status: string | null) =>
    request<TradePlanRow>(`/plans/${id}/status`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    }),

  /** 区间执行质量（默认最近 30 天）。 */
  planStats: (from?: string | null, to?: string | null) => {
    const query = new URLSearchParams()
    if (from) query.set('from', from)
    if (to) query.set('to', to)
    const suffix = query.toString()
    return request<PlanStats>(`/plans/stats${suffix ? `?${suffix}` : ''}`)
  },

  /**
   * 个股分析：把「代码 / 名称 / 拼音首字母」解析成结论（阶段判定 + 旁证）。
   *
   * 解析不出或匹配到多只时后端返回 400，`detail` 就是给用户看的那句话
   * （如「「平安」匹配到多只：…，请输入完整代码」）—— 直接显示，不用自己拼文案。
   */
  analysisLookup: (q: string) =>
    request<StockAnalysis>(`/analysis/lookup?q=${encodeURIComponent(q)}`),

  /**
   * 查票结论快照（FEAT-ANALYSIS-SNAPSHOT）：保存 / 我的历史 / 删除。
   *
   * `payload` 传整份 `StockAnalysis`：点开历史时原样复原结论卡，不再重新分析
   * —— 快照的意义就是「我当时看到的是什么」。
   */
  analysisSnapshots: (params?: { code?: string; limit?: number }) => {
    const search = new URLSearchParams()
    if (params?.code) search.set('code', params.code)
    if (params?.limit) search.set('limit', String(params.limit))
    const suffix = search.toString()
    return request<{ rows: AnalysisSnapshot[] }>(
      `/analysis/snapshots${suffix ? `?${suffix}` : ''}`,
    )
  },

  saveAnalysisSnapshot: (body: {
    code: string
    name?: string | null
    summary: string
    payload?: StockAnalysis | null
  }) => send<AnalysisSnapshot>('POST', '/analysis/snapshots', body),

  deleteAnalysisSnapshot: (id: number) =>
    request<void>(`/analysis/snapshots/${id}`, { method: 'DELETE' }),

  /**
   * 名称 / 拼音首字母 / 代码 → `{code, name}`（**只查股票池、不算行情**）。
   *
   * 交易日志的「名称」框失焦时用：先写名字，代码自动带出。解析规则与
   * `analysisLookup` 同一套；解析不出/多解时后端 400，调用方按「没解析出来」静默处理
   * —— 名称本来也可以手填，不该为它弹红条。
   */
  stockResolve: (q: string) =>
    request<{ code: string; name: string | null }>(
      `/analysis/resolve?q=${encodeURIComponent(q)}`,
    ),

  /**
   * 悟道六池的「成绩单」：收益（1/3/5/10 日）+ 到线率 + 破位率。
   *
   * 与 `patternTrack` 的分工：那个问「全形态混合的评分前 50 只后来怎么样」，
   * 这个问「**这个池子**后来怎么样」—— 几百只的安静型池子进不了前 50，只能按池子算。
   * ⚠️ 统计起点是 2026-10-08（池子的候选范围定稿那天），样本会随每天扫描慢慢攒。
   *
   * **当前前端无界面调用（保留后端契约）**：`/api/patterns/standing` 后端仍在，
   * 但站内已没有页面展示这张成绩单，保留此方法与类型只为不漏掉接口。
   */
  poolStanding: (cohorts = 30, trackDays = 10, lineDays = 5) =>
    request<PoolStandingOut>(
      `/patterns/standing?cohorts=${cohorts}&track_days=${trackDays}&line_days=${lineDays}`,
    ),

  /**
   * 注册表里**每个形态**的线上滚动成绩单：1/3/5/10 日超额 + 胜率 + 结论。
   *
   * 与 `patternTrack` 的分工：那个看「全形态混合的评分前 50 只」，这个看
   * 「**单个形态**值不值得留」。同一 (形态, 代码) 按 `dedupDays` 个交易日去重，
   * 与回测脚本同口径；到线率 / 破位率只对真写了关键位的形态有值。
   */
  patternScorecard: (cohorts = 30, trackDays = 10, lineDays = 5, dedupDays = 20) =>
    request<PatternScorecardOut>(
      `/patterns/scorecard?cohorts=${cohorts}&track_days=${trackDays}` +
        `&line_days=${lineDays}&dedup_days=${dedupDays}`,
    ),

  // --- 形态选股 ---
  patternCatalog: () => request<PatternMeta[]>('/patterns/catalog'),

  /**
   * 命中列表。`patterns` 传了就只看这些形态（**可多选，取交集** —— 只返回同时满足
   * 全部所选形态的票）、且**不再按 50 截断**（后端会把它们全部返回，评分与排序也换成
   * 所选形态里的最高分）；不传则是「全市场按评分取前 limit 只」。
   *
   * 多选靠**重复的 query 参数**传（`?pattern=a&pattern=b`）—— 与后端的
   * `list[str]` 入参对应；用逗号拼成一个值会被后端当成一个「未知形态」而 400。
   */
  patternHits: (
    date?: string | null,
    minScore = 0,
    limit = 50,
    patterns?: string[] | null,
    days = 1,
    phases?: string[] | null,
    order: 'score' | 'factor' = 'score',
  ) => {
    const pick = (patterns ?? [])
      .filter(Boolean)
      .map((key) => `&pattern=${encodeURIComponent(key)}`)
      .join('')
    // days > 1 = 窗口模式：后端把窗口内同一只票的重复命中合并成一条（首次那天为日期）。
    // 只传 1 时不带这个参数，行为与以前完全一致
    const win = days > 1 ? `&days=${days}` : ''
    // 阶段判定筛选（可多选，后端取并集）：sample=明天盯 / start=明天预案。
    // 传了它以后端是「先算全量命中的阶段、再筛、最后截 limit」—— 所以筛选范围是全市场命中，
    // 不是已经截好的这 50 只（理由见后端 `/hits` 的 docstring）
    const ph = (phases ?? [])
      .filter(Boolean)
      .map((key) => `&phase=${encodeURIComponent(key)}`)
      .join('')
    // 排序开关：默认值不写进 query，URL 与加参数前完全一致
    const ord = order === 'factor' ? '&order=factor' : ''
    return request<PatternHitsPage>(
      withDate(
        `/patterns/hits?min_score=${minScore}&limit=${limit}${pick}${win}${ph}${ord}`,
        date,
      ),
    )
  },

  patternSummary: (date?: string | null) => request<PatternSummary>(
    withDate('/patterns/summary', date),
  ),

  /**
   * chip 徽标的「再加上它会剩多少只」。
   *
   * `patterns` 是**当前已选**的形态：后端对每个候选形态返回「已选 ∪ 这个」的交集
   * 只数（没选形态时＝各自的全市场家数）。与 `/hits` 共用同一套交集定义，所以
   * 徽标上的数字和点进去看到的行数天然一致。
   *
   * ⚠️ `days` 必须与 `/hits` 传一致（2026-10-14 补）：窗口模式下列表是**窗口口径**
   * （同一只票去重、交集放宽成「窗口内先后命中过」），徽标还按单日算的话，
   * 数字和行数就对不上了。
   */
  patternPreview: (
    date?: string | null,
    minScore = 0,
    patterns?: string[] | null,
    days = 1,
    phases?: string[] | null,
  ) => {
    const pick = (patterns ?? [])
      .filter(Boolean)
      .map((key) => `&pattern=${encodeURIComponent(key)}`)
      .join('')
    const win = days > 1 ? `&days=${days}` : ''
    // 阶段筛选也要传（2026-10-28 体检）：徽标必须与 `/hits` 同口径，否则选了阶段之后
    // 徽标还显示全市场家数、点进去只剩几只
    const ph = (phases ?? [])
      .filter(Boolean)
      .map((key) => `&phase=${encodeURIComponent(key)}`)
      .join('')
    return request<PatternCount[]>(
      withDate(`/patterns/preview?min_score=${minScore}${pick}${win}${ph}`, date),
    )
  },

  /**
   * 每个筛选日的「评分前 `top` 只」在其后 `trackDays` 个交易日里的走势。
   *
   * `cohorts` 是**最近多少个有命中记录的交易日**（每个日子 = 一个循环，不是自然日）。
   */
  patternTrack: (cohorts = 30, top = 50, trackDays = 30) =>
    request<PatternTrack>(
      `/patterns/track?cohorts=${cohorts}&top=${top}&track_days=${trackDays}`,
    ),

  /**
   * 某个循环选中的票的**逐日明细**（哪 50 只、之后每个交易日各涨跌多少）。
   *
   * 每列是**当天的涨跌幅**，不是累计。入选口径与 `patternTrack` 完全一致。
   */
  patternTrackDetail: (date: string, top = 50, trackDays = 30) =>
    request<PatternTrackDetail>(
      `/patterns/track/detail?date=${date}&top=${top}&track_days=${trackDays}`,
    ),

  syncStock: (code: string, days = 250) =>
    request<{ rows: number }>(
      `/stock/${encodeURIComponent(code)}/sync?days=${days}`,
      { method: 'POST' },
      LONG_TIMEOUT_MS,
    ),

  /**
   * 全 A 涨跌分布（区间家数 + 平均/中位数）。缺省 = 库里最新交易日。
   */
  // 后端支持 trade_date 参数（缺省=最新个股日线日）；R5 盘后终端按复盘日传入，避免历史回放混用最新快照。
  advanceDecline: (date?: string | null) =>
    request<AdvanceDecline>(
      date
        ? `/market/advance-decline?trade_date=${encodeURIComponent(date)}`
        : '/market/advance-decline',
    ),

  /**
   * 首板次日验证：参数与首板候选**完全一致**（后端就是调同一份实现），所以页面上的
   * 筛选条件一改，这条汇总就跟着变 —— 这是定阈值的依据。
   * `top>0` 时只统计排序后的前 N 只（`order` 才有意义）；`top=0` = 全部候选。
   */
  firstBoardTrack: (params: {
    before?: string
    minFloatMv?: number
    maxFloatMv?: number
    minAmount?: number
    minThemes?: number
    minSealRatio?: number
    onlyTrueFirstBoard?: boolean
    days?: number
    order?: 'board' | 'factor'
    top?: number
  } = {}) => {
    const query = new URLSearchParams({
      before: params.before ?? '140000',
      min_float_mv: String(params.minFloatMv ?? 20),
      max_float_mv: String(params.maxFloatMv ?? 300),
      min_amount: String(params.minAmount ?? 3),
      min_themes: String(params.minThemes ?? 3),
      min_seal_ratio: String(params.minSealRatio ?? 0),
      only_true_first_board: String(params.onlyTrueFirstBoard ?? false),
      days: String(params.days ?? 20),
      order: params.order ?? 'board',
      top: String(params.top ?? 0),
    })
    return request<FirstBoardTrack>(`/pools/first-board/track?${query.toString()}`)
  },

  /** RPS 榜前 N 只的 1 / 5 日表现（与形态跟踪同一套等权基准） */
  rpsTrack: (params: {
    mode?: 'dual' | 'line_red' | 'all'
    minRps?: number
    top?: number
    days?: number
    breakoutOnly?: boolean
    trendTemplate?: boolean
    order?: 'strength' | 'factor'
  } = {}) => {
    const query = new URLSearchParams({
      mode: params.mode ?? 'all',
      min_rps: String(params.minRps ?? 0),
      top: String(params.top ?? 50),
      days: String(params.days ?? 20),
      breakout_only: String(params.breakoutOnly ?? false),
      trend_template: String(params.trendTemplate ?? false),
      order: params.order ?? 'strength',
    })
    // `order=factor` 要算近 20 天全池的因子分（首次十几秒），用长超时
    return request<RpsTrack>(
      `/pools/rps/track?${query.toString()}`,
      undefined,
      LONG_TIMEOUT_MS,
    )
  },

  /** 板块强度榜（板块指数口径；`taxonomy` 两个口径不可混比） */
  sectorRps: (taxonomy: 'kph_selected' | 'kph_industry', limit = 30) =>
    request<SectorRpsBoard>(
      `/pools/sector-rps?taxonomy=${taxonomy}&limit=${limit}`,
    ),

  /** 板块成分股（点开 RPS 榜的板块名）：取该板块最近一次快照，成分没有历史回补 */
  sectorRpsMembers: (code: string, date?: string | null) =>
    request<SectorRpsMembers>(
      withDate(`/pools/sector-rps/members?code=${encodeURIComponent(code)}`, date),
    ),

  /** 板块动量延续性：最强 top 个板块之后 5 / 20 日的表现与超额 */
  sectorRpsTrack: (
    taxonomy: 'kph_selected' | 'kph_industry',
    top = 5,
    days = 20,
  ) =>
    request<SectorTrack>(
      `/pools/sector-rps/track?taxonomy=${taxonomy}&top=${top}&days=${days}`,
    ),

  /**
   * 板块强度 → 个股候选。
   *
   * ⚠️ 历史超额为负（强势档 −0.17%、弱势档 +0.11%，但 59 天样本且未扣费用）——
   * 这是研究视图，不是买入推荐。`scope=weak` 是同一套检验的反向对照。
   */
  sectorStock: (params: {
    taxonomy?: 'kph_selected' | 'kph_industry'
    scope?: 'strong' | 'weak'
    order?: 'gain' | 'factor'
    sectors?: number
    perSector?: number
  } = {}) => {
    const query = new URLSearchParams({
      taxonomy: params.taxonomy ?? 'kph_selected',
      scope: params.scope ?? 'strong',
      order: params.order ?? 'gain',
      sectors: String(params.sectors ?? 3),
      per_sector: String(params.perSector ?? 3),
    })
    return request<SectorStockBoard>(`/pools/sector-stock?${query.toString()}`)
  },

  /** 近 N 日「板块 → 个股」候选的次日验证（与形态跟踪同一份等权基准） */
  sectorStockTrack: (params: {
    taxonomy?: 'kph_selected' | 'kph_industry'
    scope?: 'strong' | 'weak'
    order?: 'gain' | 'factor'
    sectors?: number
    perSector?: number
    days?: number
  } = {}) => {
    const query = new URLSearchParams({
      taxonomy: params.taxonomy ?? 'kph_selected',
      scope: params.scope ?? 'strong',
      order: params.order ?? 'gain',
      sectors: String(params.sectors ?? 3),
      per_sector: String(params.perSector ?? 3),
      days: String(params.days ?? 20),
    })
    // 每天都要重算板块 RPS + 成分股，20 天首次会慢
    return request<SectorStockTrack>(
      `/pools/sector-stock/track?${query.toString()}`,
      undefined,
      LONG_TIMEOUT_MS,
    )
  },

  /**
   * RPS 相对强度榜（盘后）。
   *
   * `mode`：`dual` 双高（RPS50≥90 且 RPS120≥85，回测里唯一有效的用法）/
   * `line_red` 一线红 / `all` 按 RPS250 排（旧口径）。
   */
  rpsBoard: (params: {
    mode?: 'dual' | 'line_red' | 'all'
    minRps?: number
    limit?: number
    breakoutOnly?: boolean
    trendTemplate?: boolean
    order?: 'strength' | 'factor'
  } = {}) => {
    const query = new URLSearchParams({
      mode: params.mode ?? 'all',
      min_rps: String(params.minRps ?? 0),
      limit: String(params.limit ?? 100),
      breakout_only: String(params.breakoutOnly ?? false),
      trend_template: String(params.trendTemplate ?? false),
      order: params.order ?? 'strength',
    })
    // 「趋势模板 + 因子分」首次要对全池跑一遍模板（约 23 秒），用长超时
    return request<RpsBoard>(
      `/pools/rps?${query.toString()}`,
      undefined,
      LONG_TIMEOUT_MS,
    )
  },

  /**
   * 首板一进二候选（盘后）。金额参数单位是**亿**，与后端接口一致。
   */
  firstBoard: (params: {
    before?: string
    minFloatMv?: number
    maxFloatMv?: number
    minAmount?: number
    minThemes?: number
    minSealRatio?: number
    onlyTrueFirstBoard?: boolean
    order?: 'board' | 'factor'
    limit?: number
  } = {}) => {
    const query = new URLSearchParams({
      before: params.before ?? '140000',
      min_float_mv: String(params.minFloatMv ?? 20),
      max_float_mv: String(params.maxFloatMv ?? 300),
      min_amount: String(params.minAmount ?? 3),
      min_themes: String(params.minThemes ?? 3),
      min_seal_ratio: String(params.minSealRatio ?? 0),
      only_true_first_board: String(params.onlyTrueFirstBoard ?? false),
      order: params.order ?? 'board',
      limit: String(params.limit ?? 50),
    })
    return request<FirstBoardBoard>(`/pools/first-board?${query.toString()}`)
  },

  /** 核心指数估值分位总览（PE/PB 近 10 年，周频采样）。 */
  valuation: () => request<ValuationSummary>('/valuation'),

  /** 单个指数的近 10 年 PE/PB 序列。清单外的代码返回 404。 */
  valuationSeries: (code: string) =>
    request<ValuationSeries>(`/valuation/${encodeURIComponent(code)}`),

  /** 可转债筛选（预设 + 覆盖条件；不传日期 = 最近一次快照）。 */
  cbScreen: (params: CbScreenQuery = {}) => {
    const query = new URLSearchParams()
    for (const [key, value] of Object.entries(params)) {
      if (value === null || value === undefined || value === '') continue
      query.set(key, String(value))
    }
    const text = query.toString()
    return request<CbScreen>(`/cb/screen${text ? `?${text}` : ''}`)
  },

  /** 强赎雷达：已公告 / 临近 / 承诺不强赎。 */
  cbRadar: (date?: string | null) => request<CbRadar>(withDate('/cb/radar', date)),

  /** 某只正股存续的转债（个股页小卡片；最近一次盘后快照）。 */
  cbByStock: (code: string) =>
    request<CbStockBond[]>(`/cb/by-stock/${encodeURIComponent(code)}`),

  /** 单券详情：条款摘要 + 最近一份快照 + 走势序列。 */
  cbDetail: (code: string, days = 250) =>
    request<CbDetail>(`/cb/${encodeURIComponent(code)}?days=${days}`),

  /** ETF 筛选（预设 + 覆盖条件；不传日期 = 最近一份日线）。 */
  etfScreen: (params: EtfScreenQuery = {}) => {
    const query = new URLSearchParams()
    for (const [key, value] of Object.entries(params)) {
      if (value === null || value === undefined || value === '') continue
      query.set(key, String(value))
    }
    const text = query.toString()
    return request<EtfScreen>(`/etf/screen${text ? `?${text}` : ''}`)
  },

  /** 行业强弱一览：每类的 RPS60 中位数与 20 日净申赎。 */
  etfCategories: (date?: string | null) =>
    request<EtfCategoryRow[]>(withDate('/etf/categories', date)),

  /** 单只 ETF 详情：指标 + 250 日走势 + 同类。 */
  etfDetail: (code: string, date?: string | null) =>
    request<EtfDetail>(withDate(`/etf/${encodeURIComponent(code)}`, date)),

  /**
   * 次日验证：近 `days` 天每天按预设选前 `top` 只，次日收盘起持有 `hold` 天。
   * 后端按「参数 + 最新日线日 + 最新份额日」缓存 10 分钟，换参数才会重算。
   */
  etfTrack: (preset = 'momentum', top = 5, hold = 5, days = 120) =>
    request<EtfTrack>(`/etf/track?preset=${preset}&top=${top}&hold=${hold}&days=${days}`),

  /** 个股 → 相关 ETF：按同花顺行业套 ETF 名称词典，返回该分类的代表只。 */
  etfRelated: (code: string, limit = 5) =>
    request<EtfRelated>(`/etf/related?code=${encodeURIComponent(code)}&limit=${limit}`),

  /** 板块 / 行业名 → 相关 ETF（按 ETF 名称词典归类）。 */
  etfRelatedByText: (text: string, limit = 3) =>
    request<EtfRelated>(`/etf/related?text=${encodeURIComponent(text)}&limit=${limit}`),

  note: (date: string) => request<ReviewNote>(`/note/${date}`),

  saveNote: (
    date: string,
    payload: {
      market_view: string | null
      next_plan: string | null
      mainlines: string[]
      mistake_tags: string[]
      good_tags: string[]
      watch_points: string | null
      plan_ids: number[]
    },
  ) =>
    request<ReviewNote>(`/note/${date}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  /** 某月笔记标签统计（FEAT-JOURNAL-STRUCT）。 */
  noteSummary: (month: string) =>
    request<NoteSummary>(`/note/summary?month=${encodeURIComponent(month)}`),

  adminStatus: () => request<AdminStatus>('/admin/status'),

  // 这里原来有个 `collect`（POST /admin/collect）。**2026-09-28 删掉**：采集是
  // 「点一下就白跑一轮（约 50 次 iFinD 调用）」的操作，用户要求禁止手动采集，
  // 后端那个接口也一并删了。要强制重采就重启服务（启动补采会补跑）。

  backfill: (start: string, end?: string) =>
    request<{ days: number; failed_steps: number }>(
      `/admin/backfill?start=${start}${end ? `&end=${end}` : ''}`,
      { method: 'POST' },
      LONG_TIMEOUT_MS,
    ),

  // --- 资金面 ---
  fundsOverview: (date?: string | null) =>
    request<FundFlowOverview>(withDate('/funds/overview', date)),

  fundsSeries: (days = 60, date?: string | null) =>
    request<FundsSeries>(withDate(`/funds/series?days=${days}`, date)),

  /** 期指前 20 净空的走势（4 个品种 + 合计）。数据从 2026-10-16 才开始采。 */
  fundsFuturesSeries: (days = 60, date?: string | null) =>
    request<FuturesSeries>(withDate(`/funds/futures-series?days=${days}`, date)),

  fundsEtf: (order: EtfFlowOrder = 'inflow', limit = 30, date?: string | null) =>
    request<EtfFlowBoard>(withDate(`/funds/etf?limit=${limit}&order=${order}`, date)),

  fundsEtfIndustry: (order: EtfFlowOrder = 'inflow', limit = 30, date?: string | null) =>
    request<EtfIndustryBoard>(withDate(`/funds/etf-industry?limit=${limit}&order=${order}`, date)),

  fundsInstitutions: (
    order: InstitutionOrder = 'net',
    limit = 30,
    date?: string | null,
  ) => request<InstitutionBoard>(withDate(`/funds/institutions?limit=${limit}&order=${order}`, date)),

  // DDE 榜。数据来自每天采集链末尾的全市场扫描，打开页面不花任何配额
  fundsDde: (order: DdeOrder = 'inflow', limit = 30, date?: string | null) =>
    request<DdeBoard>(withDate(`/funds/dde?limit=${limit}&order=${order}`, date)),

  // --- 登录与会员（设计见文档 §8.69）---

  /**
   * 「我是谁」。未登录时**不派发** `UNAUTHORIZED_EVENT`（`silent401`）—— 这个探测
   * 的失败由 `AuthProvider` 自己的 catch 处理（清 `me`、结束 `checking`，`RequireAuth`
   * 随即跳登录页）。派发全局事件反而有害：慢网下用户先登录成功、这次探测晚到的 401
   * 会把刚登录的人清掉（2026-10-28 复查）。
   *
   * ⚠️ 用**更短**的超时（`AUTH_CHECK_TIMEOUT_MS`）：它挡在整页渲染之前，
   * 干等多久就是白屏多久（2026-10-10 修）。
   */
  authMe: () =>
    request<Me>('/auth/me', undefined, AUTH_CHECK_TIMEOUT_MS, { silent401: true }),

  login: (username: string, password: string) =>
    send<Me>('POST', '/auth/login', { username, password }),

  /** 注册成功即登录（后端直接种 cookie），所以不需要再调一次 login。 */
  register: (inviteCode: string, username: string, password: string) =>
    send<Me>('POST', '/auth/register', {
      invite_code: inviteCode,
      username,
      password,
    }),

  logout: () => send<{ ok: boolean }>('POST', '/auth/logout'),

  /** 改密码会把**其它**设备的会话全部踢掉，当前这个保留。 */
  changePassword: (oldPassword: string, newPassword: string) =>
    send<Me>('PUT', '/auth/password', {
      old_password: oldPassword,
      new_password: newPassword,
    }),

  // --- 管理员：邀请码与会员 ---

  invites: () => request<Invite[]>('/admin/invites'),

  createInvites: (note: string, count = 1) =>
    send<Invite[]>('POST', '/admin/invites', { note, count }),

  /** 只对**没用过**的邀请码生效；用过的后端会拒绝（会失去来源记录）。 */
  deleteInvite: (code: string) =>
    request<{ ok: boolean }>(`/admin/invites/${encodeURIComponent(code)}`, {
      method: 'DELETE',
    }),

  members: () => request<Member[]>('/admin/users'),

  resetMemberPassword: (id: number, newPassword: string) =>
    send<{ ok: boolean; kicked_sessions: number }>(
      'POST',
      `/admin/users/${id}/reset-password`,
      { new_password: newPassword },
    ),

  setMemberDisabled: (id: number, disabled: boolean) =>
    send<{ ok: boolean; kicked_sessions: number }>(
      'POST',
      `/admin/users/${id}/disabled`,
      { disabled },
    ),

  /** 盘前聚合（FEAT-PREMARKET）：纯读库，竞价来自 9:15–9:31 的采样。 */
  premarketSummary: (date?: string | null) =>
    request<PremarketSummary>(withDate('/premarket/summary', date)),

  /** 今日主线看板（FEAT-THEME-BOARD）：纯聚合涨停池 + 精选板块 + 板块日线。 */
  themeBoard: (date?: string | null) =>
    request<ThemeBoard>(withDate('/themes/board', date)),

  /** 形态可行动摘要（FEAT-PATTERN-ACTIONABLE）：复用成绩单，只分档。 */
  patternActionSummary: () =>
    request<PatternActionSummary>('/patterns/action-summary'),

  /** 批量风险角标（FEAT-RISK-BADGES）：只读缓存，最多 50 个代码。 */
  riskBadges: (codes: string[]) =>
    request<StockRiskBadges>(
      `/stock/risk-badges?codes=${encodeURIComponent(codes.join(','))}`,
    ),

  /** 持仓（FEAT-POSITIONS）：未平仓记录 + 本地最新收盘。 */
  positions: () => request<PositionOut>('/positions'),

  createPosition: (payload: PositionIn) =>
    request<PositionRow>('/positions', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updatePosition: (id: number, payload: PositionIn) =>
    request<PositionRow>(`/positions/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deletePosition: (id: number) =>
    request<{ ok: boolean }>(`/positions/${id}`, { method: 'DELETE' }),

  /** 从计划转入持仓（成本取实际价，没回填就用计划买点）。 */
  positionFromPlan: (planId: number) =>
    request<PositionRow>(`/positions/from-plan/${planId}`, { method: 'POST' }),

  /** 风控偏好与状态（FEAT-RISK-GUARD）：只提示，不阻止操作。 */
  riskPref: () => request<RiskPref>('/risk/pref'),

  saveRiskPref: (payload: RiskPref) =>
    request<RiskPref>('/risk/pref', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  riskStatus: () => request<RiskStatus>('/risk/status'),
}

/** P0.2 研究接口：只读；研究指标 ≠ 已验证策略。 */
export const researchApi = {
  meta: () => request<Record<string, ResearchStrategy>>('/research/meta'),

  trend: (params: {
    date?: string | null
    minRps60?: number
    minTrendDays?: number
    limit?: number
    excludeSt?: boolean
    excludeBse?: boolean
  } = {}) => {
    const q = new URLSearchParams()
    if (params.date) q.set('date', params.date)
    q.set('min_rps60', String(params.minRps60 ?? 60))
    q.set('min_trend_days', String(params.minTrendDays ?? 5))
    q.set('limit', String(params.limit ?? 100))
    q.set('exclude_st', String(params.excludeSt ?? true))
    q.set('exclude_bse', String(params.excludeBse ?? true))
    return request<ResearchTrendOut>(`/research/trend?${q.toString()}`)
  },

  lowStart: (params: {
    date?: string | null
    limit?: number
    maxPosition?: number
    minPlatformDays?: number
    maxPlatformHeight?: number
    maxVolContraction?: number
  } = {}) => {
    const q = new URLSearchParams()
    if (params.date) q.set('date', params.date)
    q.set('limit', String(params.limit ?? 100))
    q.set('max_position', String(params.maxPosition ?? 40))
    q.set('min_platform_days', String(params.minPlatformDays ?? 15))
    q.set('max_platform_height', String(params.maxPlatformHeight ?? 18))
    q.set('max_vol_contraction', String(params.maxVolContraction ?? 0.9))
    return request<ResearchLowStartOut>(`/research/low-start?${q.toString()}`)
  },

  sectorState: (params: {
    date?: string | null
    taxonomy?: string
    limit?: number
    allowFallback?: boolean
  } = {}) => {
    const q = new URLSearchParams()
    if (params.date) q.set('date', params.date)
    q.set('taxonomy', params.taxonomy ?? 'kph_selected')
    q.set('limit', String(params.limit ?? 100))
    q.set('allow_fallback', String(params.allowFallback ?? true))
    return request<ResearchSectorOut>(`/research/sector-state?${q.toString()}`)
  },
}
