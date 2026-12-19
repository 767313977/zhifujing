import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, researchApi } from '../api/client'
import type {
  AdvanceDecline,
  LimitPool,
  MarketOverview,
  ResearchTrendOut,
  ReviewNote,
  RpsBoard,
  SectorRanking,
  SectorQuote,
  SectorRotation,
  WatchlistRow,
} from '../api/types'
import AdjustMenu from '../components/AdjustMenu'
import { useChartThemeVersion } from '../components/ChartFrame'
import KLineChart from '../components/KLineChart'
import QuickResearch from '../components/QuickResearch'
import Segmented from '../components/Segmented'
import StockLink from '../components/StockLink'
import { useAuth } from '../lib/authContext'
import { CHART, withAlpha } from '../lib/chart'
import { fmtAmount, fmtInt, fmtNum, fmtPct, fmtShortDate } from '../lib/format'
import { K_VIEWS, clearReadonlyKlineSession, fqLabel, useKLine } from '../lib/klinePeriod'
import { useStockResearch } from '../lib/stockResearchContext'
import { useTheme } from '../lib/themeContext'
import { useWatchlist } from '../lib/watchlistContext'

const LAYOUT_KEY = 'fupan.r5.terminal.layout.v1'
const RECENT_KEY = 'fupan.r5.terminal.recent.v1'

type WorkspaceKey = 'overview' | 'heatmap' | 'kline' | 'trend' | 'sector' | 'history'
/** 趋势工作区展示分类：只过滤已返回行，不重评、不改顺序、不改请求上限 */
type TrendClassFilter = 'all' | '技术特征符合' | '条件未满足' | '当前条件失效' | '数据不足'
type PanelId = 'overview' | 'breadth' | 'heatmap' | 'kline' | 'trend' | 'rotation' | 'risk' | 'note' | 'bottom'
type BottomTab = 'watchlist' | 'trend' | 'all' | 'history'
type Density = 'compact' | 'standard'

const WORKSPACES: { key: WorkspaceKey; label: string; hint: string }[] = [
  { key: 'overview', label: '总览', hint: '市场总览 + 宽度 + 热力图 + K线 + 候选' },
  { key: 'heatmap', label: '热力图', hint: '全量板块热力图（等面积 / 成交额面积 / 清单）' },
  { key: 'kline', label: 'K线研究', hint: '个股 K 线与候选联动（只读，不自动补历史）' },
  { key: 'trend', label: '趋势候选', hint: '现有趋势算法输出（原顺序，不重评）' },
  { key: 'sector', label: '板块轮动', hint: '板块轮动矩阵 + 全量热力图' },
  { key: 'history', label: '历史回放', hint: '历史交易日复盘（按复盘日校验各响应日期）' },
]
const PANELS: { id: PanelId; label: string }[] = [
  { id: 'overview', label: '市场总览' },
  { id: 'breadth', label: '涨跌分布' },
  { id: 'heatmap', label: '板块热力图' },
  { id: 'kline', label: 'K线研究工作区' },
  { id: 'trend', label: '趋势候选' },
  { id: 'rotation', label: '板块轮动' },
  { id: 'risk', label: '风险观察' },
  { id: 'note', label: '盘后研究笔记' },
  { id: 'bottom', label: '底部研究表格' },
]
const LEFT_NAV = [
  { to: '/', label: '今日复盘' },
  { to: '/premarket', label: '盘前' },
  { to: '/limit-up', label: '涨停复盘' },
  { to: '/sectors', label: '板块题材' },
  { to: '/patterns', label: '形态选股' },
  { to: '/research/workbench', label: '研究工作台' },
  { to: '/research', label: '研究' },
  { to: '/watchlist', label: '自选股' },
  { to: '/plans', label: '明日计划' },
  { to: '/journal', label: '交易日志' },
]

interface LayoutPrefs {
  hidden: PanelId[]
  collapsed: Partial<Record<PanelId, boolean>>
  leftCollapsed: boolean
  rightCollapsed: boolean
  density: Density
}

const DEFAULT_LAYOUT: LayoutPrefs = {
  hidden: [],
  collapsed: {},
  leftCollapsed: false,
  rightCollapsed: false,
  density: 'compact',
}

function loadLayout(): LayoutPrefs {
  try {
    const raw = localStorage.getItem(LAYOUT_KEY)
    if (!raw) return DEFAULT_LAYOUT
    const parsed = JSON.parse(raw) as Partial<LayoutPrefs>
    const hidden = Array.isArray(parsed.hidden)
      ? parsed.hidden.filter((id): id is PanelId => PANELS.some((item) => item.id === id))
      : []
    const collapsed =
      parsed.collapsed && typeof parsed.collapsed === 'object'
        ? (parsed.collapsed as Partial<Record<PanelId, boolean>>)
        : {}
    return {
      hidden,
      collapsed,
      leftCollapsed: Boolean(parsed.leftCollapsed),
      rightCollapsed: Boolean(parsed.rightCollapsed),
      density: parsed.density === 'standard' ? 'standard' : 'compact',
    }
  } catch {
    return DEFAULT_LAYOUT
  }
}

function loadRecent(): string[] {
  try {
    const raw = localStorage.getItem(RECENT_KEY)
    const parsed = raw ? (JSON.parse(raw) as unknown) : []
    return Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === 'string').slice(0, 6) : []
  } catch {
    return []
  }
}

function isWorkspace(value: string | null): value is WorkspaceKey {
  return WORKSPACES.some((item) => item.key === value)
}

function toneClass(value: number | null | undefined): string {
  if (value == null) return 'text-fg-dim'
  return value > 0 ? 'text-up' : value < 0 ? 'text-down' : 'text-fg-muted'
}

function panelTitle(id: PanelId): string {
  return PANELS.find((item) => item.id === id)?.label ?? id
}

const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/

function isValidIsoDate(value: string | null | undefined): value is string {
  if (!value || !ISO_DATE_RE.test(value)) return false
  const [year, month, day] = value.split('-').map(Number)
  const stamp = new Date(Date.UTC(year, month - 1, day))
  return stamp.getUTCFullYear() === year && stamp.getUTCMonth() === month - 1 && stamp.getUTCDate() === day
}

function normalizeDates(values: unknown): string[] {
  if (!Array.isArray(values)) return []
  const valid = values.filter((item): item is string => typeof item === 'string' && isValidIsoDate(item))
  return Array.from(new Set(valid)).sort()
}

/** 历史交易日按月份分组（仅展示层分组；输入仍为既有 /api/market/dates 结果，新→旧） */
function groupDatesByMonth(days: string[]): { month: string; days: string[] }[] {
  const groups: { month: string; days: string[] }[] = []
  for (const day of days) {
    const month = day.slice(0, 7)
    const last = groups[groups.length - 1]
    if (last && last.month === month) last.days.push(day)
    else groups.push({ month, days: [day] })
  }
  return groups
}

/** 趋势状态仅做统一的展示徽标样式；不改变状态判定、排序或任何评分 */
function trendStateTone(state: string): 'accent' | 'warn' | 'muted' | 'dim' {
  if (state.includes('符合') || state === '启动') return 'accent'
  if (state.includes('未满足')) return 'warn'
  if (state.includes('数据不足') || state.includes('不足') || state === '观察') return 'dim'
  return 'muted'
}

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : '数据不可用'
}

type EnvelopeStatus = 'idle' | 'loading' | 'success' | 'empty' | 'error' | 'mismatch'
interface Envelope<T> {
  status: EnvelopeStatus
  requested: string
  actual: string | null
  payload: T | null
  error: string | null
  detail: string | null
  /** 请求身份（复盘日|模式|重试代次|登录身份）；只有与当前渲染 scope 完全匹配才可展示 */
  scope: string
}

function idleEnvelope<T>(): Envelope<T> {
  return { status: 'idle', requested: '', actual: null, payload: null, error: null, detail: null, scope: '' }
}

function loadingEnvelope<T>(requested: string): Envelope<T> {
  return { status: 'loading', requested, actual: null, payload: null, error: null, detail: null, scope: '' }
}

function errorEnvelope<T>(requested: string, error: string): Envelope<T> {
  return { status: 'error', requested, actual: null, payload: null, error, detail: null, scope: '' }
}

function mismatchEnvelope<T>(requested: string, actual: string | null, label: string): Envelope<T> {
  return {
    status: 'mismatch',
    requested,
    actual,
    payload: null,
    error: null,
    detail: `${label}数据日期 ${actual ?? '未知'} 与复盘日 ${requested} 不一致，已停止展示`,
    scope: '',
  }
}

function successEnvelope<T>(requested: string, actual: string, payload: T, detail: string | null = null): Envelope<T> {
  return { status: 'success', requested, actual, payload, error: null, detail, scope: '' }
}

function emptyEnvelope<T>(requested: string, actual: string, payload: T | null = null, detail: string | null = null): Envelope<T> {
  return { status: 'empty', requested, actual, payload, error: null, detail, scope: '' }
}

/** 把校验结果绑定到发起它的请求身份（日期|模式|重试代次|身份）。 */
function stampEnvelope<T>(env: Envelope<T>, scope: string): Envelope<T> {
  return { ...env, scope }
}

/**
 * 渲染期隔离：只有与当前目标（scope + 复盘日）完全匹配的 envelope 才允许展示。
 * 切换日期/模式/重试/身份后的**首个 commit** 直接返回 loading（不依赖 passive effect 清理），
 * 因此旧 payload 不可能在新日期标题下渲染一帧。
 */
function gateEnvelope<T>(env: Envelope<T>, scope: string, reviewDate: string): Envelope<T> {
  if (!scope || !reviewDate) return idleEnvelope<T>()
  if (env.scope !== scope || env.requested !== reviewDate) return loadingEnvelope<T>(reviewDate)
  return env
}

// ---------------------------------------------------------------- 日期校验（所有面板独立 fail closed）

function validateOverview(payload: MarketOverview | null | undefined, requested: string): Envelope<MarketOverview> {
  if (!payload) return emptyEnvelope<MarketOverview>(requested, requested)
  const actual = isValidIsoDate(payload.trade_date) ? payload.trade_date : null
  if (actual !== requested) return mismatchEnvelope<MarketOverview>(requested, actual, '市场总览')
  const sentiment = payload.sentiment
  if (sentiment) {
    if (!isValidIsoDate(sentiment.trade_date)) return mismatchEnvelope<MarketOverview>(requested, null, '市场总览情绪字段')
    if (sentiment.trade_date !== requested) return mismatchEnvelope<MarketOverview>(requested, sentiment.trade_date, '市场总览情绪字段')
  }
  for (const item of payload.indexes ?? []) {
    const rawDate = (item as unknown as { trade_date?: unknown }).trade_date
    if (typeof rawDate === 'string' && rawDate !== requested) {
      return mismatchEnvelope<MarketOverview>(requested, rawDate, '市场总览指数字段')
    }
  }
  return successEnvelope(requested, requested, payload)
}

function validateBreadth(payload: AdvanceDecline | null | undefined, requested: string): Envelope<AdvanceDecline> {
  if (!payload) return emptyEnvelope<AdvanceDecline>(requested, requested)
  const actual = isValidIsoDate(payload.trade_date) ? payload.trade_date : null
  if (actual !== requested) return mismatchEnvelope<AdvanceDecline>(requested, actual, '涨跌分布')
  if ((payload.total ?? 0) === 0 && (payload.buckets ?? []).length === 0) {
    return emptyEnvelope(requested, requested, payload)
  }
  return successEnvelope(requested, requested, payload)
}

function validateRanking(payload: SectorRanking | null | undefined, requested: string): Envelope<SectorRanking> {
  if (!payload) return emptyEnvelope<SectorRanking>(requested, requested)
  const actual = isValidIsoDate(payload.trade_date) ? payload.trade_date : null
  if (actual !== requested) return mismatchEnvelope<SectorRanking>(requested, actual, '板块热力图')
  if ((payload.boards ?? []).length === 0) return emptyEnvelope(requested, requested, payload)
  return successEnvelope(requested, requested, payload)
}

function validateRotation(payload: SectorRotation | null | undefined, requested: string): Envelope<SectorRotation> {
  if (!payload) return emptyEnvelope<SectorRotation>(requested, requested)
  const columns = payload.columns
  if (!Array.isArray(columns)) return mismatchEnvelope<SectorRotation>(requested, null, '板块轮动')
  const originalCount = columns.length
  if (originalCount === 0) return emptyEnvelope(requested, requested, payload)
  const kept: SectorRotation['columns'] = []
  let futureCount = 0
  for (const column of columns) {
    if (!column || !isValidIsoDate(column.trade_date)) {
      return mismatchEnvelope<SectorRotation>(requested, null, '板块轮动（列缺有效交易日）')
    }
    if (column.trade_date > requested) {
      futureCount += 1
      continue
    }
    kept.push(column)
  }
  if (kept.length === 0) {
    return mismatchEnvelope<SectorRotation>(requested, columns[0]?.trade_date ?? null, '板块轮动（返回列均晚于复盘日）')
  }
  const actual = kept[0]?.trade_date ?? requested
  const detail = futureCount > 0 ? `已隐藏 ${futureCount} 个晚于复盘日的列` : null
  return successEnvelope(requested, actual, { ...payload, columns: kept }, detail)
}

function validateTrend(payload: ResearchTrendOut | null | undefined, requested: string): Envelope<ResearchTrendOut> {
  if (!payload) return emptyEnvelope<ResearchTrendOut>(requested, requested)
  const actual = isValidIsoDate(payload.trade_date) ? payload.trade_date : null
  if (actual !== requested) return mismatchEnvelope<ResearchTrendOut>(requested, actual, '趋势候选')
  for (const row of payload.rows ?? []) {
    const rowDate = row.trade_date
    if (!isValidIsoDate(rowDate) || rowDate !== requested) {
      return mismatchEnvelope<ResearchTrendOut>(requested, typeof rowDate === 'string' && isValidIsoDate(rowDate) ? rowDate : null, '趋势候选行')
    }
  }
  if ((payload.rows ?? []).length === 0) return emptyEnvelope(requested, requested, payload)
  return successEnvelope(requested, requested, payload)
}

function validatePool(payload: LimitPool | null | undefined, requested: string, label: string): Envelope<LimitPool> {
  if (!payload) return emptyEnvelope<LimitPool>(requested, requested)
  const actual = isValidIsoDate(payload.trade_date) ? payload.trade_date : null
  if (actual !== requested) return mismatchEnvelope<LimitPool>(requested, actual, label)
  if ((payload.stocks ?? []).length === 0) return emptyEnvelope(requested, requested, payload)
  return successEnvelope(requested, requested, payload)
}

function validateNote(payload: ReviewNote | null | undefined, requested: string): Envelope<ReviewNote> {
  if (payload == null) return emptyEnvelope<ReviewNote>(requested, requested)
  const actual = isValidIsoDate(payload.trade_date) ? payload.trade_date : null
  if (actual !== requested) return mismatchEnvelope<ReviewNote>(requested, actual, '盘后研究笔记')
  const noContent =
    !payload.updated_at &&
    !payload.market_view &&
    !payload.next_plan &&
    !payload.watch_points &&
    (payload.mainlines ?? []).length === 0 &&
    (payload.mistake_tags ?? []).length === 0 &&
    (payload.good_tags ?? []).length === 0
  if (noContent) return emptyEnvelope(requested, requested, payload)
  return successEnvelope(requested, requested, payload)
}

function validateRps(payload: RpsBoard | null | undefined, requested: string): Envelope<RpsBoard> {
  if (!payload) return emptyEnvelope<RpsBoard>(requested, requested)
  const actual = isValidIsoDate(payload.trade_date ?? '') ? payload.trade_date : null
  if (actual !== requested) {
    return {
      status: 'mismatch',
      requested,
      actual,
      payload: null,
      error: null,
      detail: `全市场 RPS 返回日期 ${actual ?? '未知'} 与复盘日 ${requested} 不一致，已停止展示`,
      scope: '',
    }
  }
  if ((payload.rows ?? []).length === 0) return emptyEnvelope(requested, requested, payload)
  return successEnvelope(requested, requested, payload)
}

// ---------------------------------------------------------------- 日期解析（Bootstrap）

type ReviewMode = 'booting' | 'ready' | 'invalid-format' | 'unsupported-date' | 'unknown-date-list' | 'unknown'
interface DateResolution {
  mode: ReviewMode
  reviewDate: string
  reviewConfirmed: boolean
  latestConfirmed: boolean
  latestKnown: string
  rawDate: string
  message: string | null
  prevValidDate: string | null
}

interface DatesState {
  status: 'loading' | 'ready' | 'error'
  list: string[]
  error: string | null
  /** 该状态对应的请求身份；新代次在 effect 写入前按 loading 处理，避免旧列表冒充新结果 */
  key: string
}

interface LatestOverviewState {
  status: 'idle' | 'loading' | 'ready' | 'error'
  data: MarketOverview | null
  error: string | null
  /** 该状态对应的请求身份；显式刷新后旧确认状态立即失效，不再触发 RPS/面板旧日期取数 */
  key: string
}

/**
 * 启动请求缓存条目（每个请求身份一条）：保存真正完成的缓存与仍在途的 Promise。
 * 组件 effect 只是“订阅者”：重新挂载/StrictMode 双 setup 可复用同一在途请求，
 * 取消订阅不会把当前 key 永久标记完成，也不会让前代迟到响应覆盖后来结果。
 */
interface DatesRequestEntry {
  key: string
  promise: Promise<string[]>
  status: 'loading' | 'ready' | 'error'
  list: string[]
  error: string | null
}

interface OverviewRequestEntry {
  key: string
  promise: Promise<MarketOverview>
  status: 'loading' | 'ready' | 'error'
  data: MarketOverview | null
  error: string | null
}

// ---------------------------------------------------------------- 热力图（全量可达 + 排序/筛选 + 成交额面积 + 清单）

type HeatMode = 'equal' | 'amount' | 'list'
type HeatSort = 'pct_desc' | 'pct_asc' | 'amount_desc' | 'amount_asc'
type HeatFilter = 'all' | 'up' | 'down' | 'flat' | 'missing'

function heatFilterMatch(board: SectorQuote, filter: HeatFilter): boolean {
  if (filter === 'all') return true
  if (filter === 'missing') return board.pct_chg == null
  if (filter === 'flat') return board.pct_chg != null && board.pct_chg === 0
  if (filter === 'up') return board.pct_chg != null && board.pct_chg > 0
  return board.pct_chg != null && board.pct_chg < 0
}

function heatSortCompare(a: SectorQuote, b: SectorQuote, sort: HeatSort): number {
  const isPct = sort === 'pct_desc' || sort === 'pct_asc'
  const av = isPct ? a.pct_chg : a.amount
  const bv = isPct ? b.pct_chg : b.amount
  const aMissing = av == null
  const bMissing = bv == null
  if (aMissing && bMissing) return 0
  if (aMissing) return 1
  if (bMissing) return -1
  if (av === bv) return 0
  if (sort === 'pct_desc' || sort === 'amount_desc') return bv! - av!
  return av! - bv!
}

interface TreemapRect {
  code: string
  x: number
  y: number
  w: number
  h: number
}

function layoutTreemap(
  items: { code: string; value: number }[],
  x: number,
  y: number,
  w: number,
  h: number,
  out: Map<string, TreemapRect>,
): void {
  if (items.length === 0) return
  if (items.length === 1) {
    out.set(items[0].code, { code: items[0].code, x, y, w, h })
    return
  }
  const total = items.reduce((sum, item) => sum + item.value, 0)
  if (total <= 0) {
    out.set(items[0].code, { code: items[0].code, x, y, w, h })
    return
  }
  let acc = 0
  let splitIndex = 1
  for (let i = 0; i < items.length - 1; i += 1) {
    acc += items[i].value
    splitIndex = i + 1
    if (acc >= total / 2) break
  }
  const left = items.slice(0, splitIndex)
  const right = items.slice(splitIndex)
  const leftTotal = left.reduce((sum, item) => sum + item.value, 0)
  if (w >= h) {
    const leftWidth = w * (leftTotal / total)
    layoutTreemap(left, x, y, leftWidth, h, out)
    layoutTreemap(right, x + leftWidth, y, w - leftWidth, h, out)
  } else {
    const leftHeight = h * (leftTotal / total)
    layoutTreemap(left, x, y, w, leftHeight, out)
    layoutTreemap(right, x, y + leftHeight, w, h - leftHeight, out)
  }
}

function boardColors(board: SectorQuote): { base: string; bg: string; text: string } {
  const pct = board.pct_chg
  if (pct == null) return { base: CHART.fgDim, bg: withAlpha(CHART.fgDim, 0.10), text: 'text-fg-dim' }
  if (pct > 0) {
    const strength = Math.min(1, Math.abs(pct) / 6)
    return { base: CHART.up, bg: withAlpha(CHART.up, 0.16 + strength * 0.28), text: 'text-up' }
  }
  if (pct < 0) {
    const strength = Math.min(1, Math.abs(pct) / 6)
    return { base: CHART.down, bg: withAlpha(CHART.down, 0.16 + strength * 0.28), text: 'text-down' }
  }
  return { base: CHART.fgMuted, bg: withAlpha(CHART.fgMuted, 0.18), text: 'text-fg-muted' }
}

// ---------------------------------------------------------------- 面板外壳 / K线面板

function TerminalPanel({
  id,
  title,
  meta,
  collapsed,
  onToggle,
  className = '',
  children,
}: {
  id: PanelId
  title: string
  meta?: ReactNode
  collapsed: boolean
  onToggle: () => void
  className?: string
  children: ReactNode
}) {
  return (
    <section
      data-terminal-panel={id}
      data-collapsed={collapsed ? 'true' : 'false'}
      className={`min-w-0 border border-line bg-ink-900 ${className}`}
    >
      <div className="flex min-h-[34px] items-center gap-2 border-b border-line-soft bg-ink-850 px-2.5 py-1">
        <span aria-hidden className="h-3.5 w-[3px] shrink-0 rounded-full bg-accent" />
        <h2 className="truncate text-[12px] font-semibold tracking-[0.02em] text-fg">{title}</h2>
        {meta != null && <span className="num ml-auto truncate text-[10.5px] text-fg-dim">{meta}</span>}
        <button
          type="button"
          aria-label={collapsed ? `展开${title}` : `折叠${title}`}
          aria-expanded={!collapsed}
          onClick={onToggle}
          className="ml-1 flex h-5 w-5 shrink-0 items-center justify-center rounded-sm border border-line bg-ink-900/40 text-[10px] text-fg-muted hover:text-fg"
        >
          {collapsed ? '▸' : '▾'}
        </button>
      </div>
      {!collapsed && <div className="min-w-0">{children}</div>}
    </section>
  )
}

function KlinePanel({
  collapsed,
  onToggle,
  code,
  name,
  reviewDate,
  replayMode,
  allowCurrentResearch,
  identityKey,
  reloadSignal,
  tall,
  standard,
  theme,
  chartTheme,
  onExitReplay,
  onRetryLatest,
  className = '',
}: {
  collapsed: boolean
  onToggle: () => void
  code: string
  name: string
  reviewDate: string
  replayMode: boolean
  /** 仅在“已确认最新交易日且非显式历史”的复盘上下文中允许进入当前口径页面/抽屉 */
  allowCurrentResearch: boolean
  identityKey: string
  /** 父级显式全量刷新代次：变化时强制刷新当前 K 线（绕过只读缓存），用于“重试全部面板”真实包含 K 线 */
  reloadSignal: number
  tall: boolean
  standard: boolean
  theme: string
  chartTheme: number
  onExitReplay: () => void
  onRetryLatest: () => void
  className?: string
}) {
  const kline = useKLine(code, { readonly: true, strictLoading: true, sessionKey: identityKey })
  const reloadKline = kline.reload
  const lastReloadSignalRef = useRef(reloadSignal)
  useEffect(() => {
    if (lastReloadSignalRef.current === reloadSignal) return
    lastReloadSignalRef.current = reloadSignal
    reloadKline()
  }, [reloadSignal, reloadKline])
  const visibleBars = useMemo(
    () => kline.bars.filter((bar) => !reviewDate || bar.date <= reviewDate),
    [kline.bars, reviewDate],
  )
  const hiddenCount = Math.max(0, kline.bars.length - visibleBars.length)
  const lastBarDate = visibleBars[visibleBars.length - 1]?.date ?? ''
  const height = tall ? (standard ? 540 : 480) : standard ? 360 : 320
  const title = panelTitle('kline')
  const statusText =
    kline.loading || kline.syncing
      ? '取数中…'
      : `${visibleBars.length} 根 · ${fqLabel(kline.fq)} · 截止 ${lastBarDate || '—'}`
  const viewLabel = K_VIEWS.find((item) => item.key === kline.view)?.label ?? ''
  return (
    <TerminalPanel
      id="kline"
      title={title}
      meta={`${code} · 截止 ${lastBarDate || '—'}`}
      collapsed={collapsed}
      onToggle={onToggle}
      className={className}
    >
      <div className="grid gap-2 p-2.5">
        <div className="min-w-0 max-w-full rounded-sm border border-line-soft bg-ink-850/70 px-2 py-1.5">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5 text-[11px]">
            <div className="flex min-w-0 items-center gap-1.5">
              <span className="num rounded-sm border border-line-soft bg-ink-900 px-1.5 py-0.5 text-[11px] font-semibold text-fg">
                {code}
              </span>
              <span className="truncate text-[12px] font-medium text-fg" title={name}>
                {name && name !== code ? name : '—'}
              </span>
              <span className="num hidden truncate text-[10px] text-fg-dim sm:inline">{statusText}</span>
            </div>
            <span className="ml-auto flex max-w-full flex-wrap items-center justify-end gap-1.5">
              <span className="hidden text-[10px] text-fg-dim md:inline">周期</span>
              <Segmented value={kline.view} items={K_VIEWS} onChange={kline.setView} />
              <AdjustMenu fq={kline.fq} volAdjust={kline.volAdjust} onChange={kline.setFq} onToggleVolume={kline.setVolAdjust} />
              <button
                type="button"
                aria-label="刷新K线"
                title="重新获取当前股票当前周期的 K 线（只读，不补历史）"
                onClick={() => kline.reload()}
                disabled={kline.loading || kline.syncing}
                className="border border-line bg-ink-900 px-1.5 py-[3px] text-[11px] leading-[16px] text-fg-muted transition-colors hover:text-fg focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-50"
              >
                刷新K线
              </button>
            </span>
          </div>
          <div
            data-kline-meta
            className="num mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10px] text-fg-dim"
          >
            <span className="text-fg-muted sm:hidden">{statusText}</span>
            <span className="inline-flex flex-wrap items-center gap-x-1 rounded-sm border border-line-soft bg-ink-900 px-1.5 py-0.5">
              <span>周期 {viewLabel}</span>
              <span>· 复权 {fqLabel(kline.fq)}</span>
              <span>· 截止 {lastBarDate || '—'}</span>
            </span>
            <span className="ml-auto hidden sm:inline">只读收盘历史 K 线 · 不自动补历史</span>
          </div>
        </div>
        {replayMode && kline.view === 'day' && (
          <div className="num text-[10px] leading-4 text-warn">
            历史回放仅展示 {reviewDate} 及之前的 K 线；数据截止 {lastBarDate || '—'}
            {hiddenCount > 0 ? `（已过滤 ${hiddenCount} 根晚于复盘日的日线）` : ''}；复权为当前数据库口径（{fqLabel(kline.fq)}），不承诺当时前复权价格；不自动补历史。
          </div>
        )}
        {replayMode && kline.view !== 'day' && (
          <div className="num text-[10px] leading-4 text-warn">
            历史回放周/月：按当前数据库聚合返回柱最后日期 ≤ {reviewDate} 筛选；周期完整性未验证；复权锚定当前数据库（{fqLabel(kline.fq)}），不承诺当时复权价
            {hiddenCount > 0 ? `（已过滤 ${hiddenCount} 根晚于复盘日的周期柱）` : ''}；不自动补历史数据。
            {visibleBars.length > 0 ? ` 尾柱（${lastBarDate}）可能未完成：数据库聚合柱最后日期不能证明周期已结束（周末/停牌/数据缺口均不可排除）。` : ''}
          </div>
        )}
        {!replayMode && kline.view !== 'day' && visibleBars.length > 0 && (
          <div className="num text-[10px] leading-4 text-warn">
            周/月为当前数据库聚合口径（{fqLabel(kline.fq)}，复权锚定当前数据库）；周期完整性未验证，尾柱（{lastBarDate}）可能未完成（周末/停牌/数据缺口不可排除）。
          </div>
        )}
        {!replayMode && hiddenCount > 0 && (
          <div className="num text-[10px] text-warn">已隐藏 {hiddenCount} 根晚于复盘日的 K 线</div>
        )}
        <div className="zfj-kline-frame min-w-0 p-1.5">
          {kline.error ? (
            <div className="py-5 text-center text-[11px] text-danger">{kline.error}</div>
          ) : kline.loading || kline.syncing ? (
            <div className="flex h-[220px] items-center justify-center text-[11px] text-fg-dim">加载 K 线…</div>
          ) : visibleBars.length === 0 ? (
            <div className="flex h-[220px] items-center justify-center text-[11px] text-fg-dim">
              {reviewDate ? `${reviewDate} 之前没有可用${kline.view === 'day' ? '日线' : '周期柱'}` : '没有可用日线'}
            </div>
          ) : (
            <div className="min-w-0">
              <KLineChart key={`${code}-${chartTheme}-${theme}-${reviewDate}`} bars={visibleBars} height={height} />
            </div>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-sm border border-line-soft bg-ink-850/45 px-2 py-1 text-[10px]">
          {!allowCurrentResearch ? (
            replayMode ? (
              <>
                <span className="text-warn">历史回放：个股详情/分析/研究抽屉为最新口径，已禁止静默跳转</span>
                <Link to={`/stock/${encodeURIComponent(code)}`} className="text-accent-ink hover:underline" data-explicit-leave-context="true">
                  退出历史回放，查看最新个股详情
                </Link>
                <Link to={`/stock-analysis?code=${encodeURIComponent(code)}`} className="text-fg-muted hover:text-fg" data-explicit-leave-context="true">
                  退出历史回放，查看最新个股分析
                </Link>
                <button type="button" onClick={onExitReplay} className="border border-line px-1 text-fg-muted hover:text-fg">
                  清除日期回到最新
                </button>
              </>
            ) : (
              <>
                <span className="text-warn" data-research-blocked="unconfirmed">
                  最新完整交易日未确认：个股详情/分析/研究抽屉为当前最新口径（可能晚于复盘日 {reviewDate}），已禁止静默跳转
                </span>
                <Link to={`/stock/${encodeURIComponent(code)}`} className="text-accent-ink hover:underline" data-explicit-leave-context="true">
                  明确离开当前复盘：查看最新个股详情（非复盘日口径）
                </Link>
                <Link to={`/stock-analysis?code=${encodeURIComponent(code)}`} className="text-fg-muted hover:text-fg" data-explicit-leave-context="true">
                  明确离开当前复盘：查看最新个股分析（非复盘日口径）
                </Link>
                <button type="button" onClick={onRetryLatest} className="border border-line px-1 text-fg-muted hover:text-fg">
                  重新确认最新交易日
                </button>
              </>
            )
          ) : (
            <>
              <Link to={`/stock/${encodeURIComponent(code)}`} className="text-accent-ink hover:underline">
                打开完整个股详情
              </Link>
              <Link to={`/stock-analysis?code=${encodeURIComponent(code)}`} className="text-fg-muted hover:text-fg">
                个股分析
              </Link>
            </>
          )}
          <span className="ml-auto text-fg-dim">仅展示收盘历史 K 线 · 只读</span>
        </div>
      </div>
    </TerminalPanel>
  )
}

// ---------------------------------------------------------------- 主终端组件

interface TerminalEnvelopes {
  overview: Envelope<MarketOverview>
  breadth: Envelope<AdvanceDecline>
  ranking: Envelope<SectorRanking>
  rotation: Envelope<SectorRotation>
  trend: Envelope<ResearchTrendOut>
  riskBroken: Envelope<LimitPool>
  riskDown: Envelope<LimitPool>
  note: Envelope<ReviewNote>
}

function idleEnvelopes(): TerminalEnvelopes {
  return {
    overview: idleEnvelope<MarketOverview>(),
    breadth: idleEnvelope<AdvanceDecline>(),
    ranking: idleEnvelope<SectorRanking>(),
    rotation: idleEnvelope<SectorRotation>(),
    trend: idleEnvelope<ResearchTrendOut>(),
    riskBroken: idleEnvelope<LimitPool>(),
    riskDown: idleEnvelope<LimitPool>(),
    note: idleEnvelope<ReviewNote>(),
  }
}

function gateEnvelopes(source: TerminalEnvelopes, scope: string, reviewDate: string): TerminalEnvelopes {
  return {
    overview: gateEnvelope(source.overview, scope, reviewDate),
    breadth: gateEnvelope(source.breadth, scope, reviewDate),
    ranking: gateEnvelope(source.ranking, scope, reviewDate),
    rotation: gateEnvelope(source.rotation, scope, reviewDate),
    trend: gateEnvelope(source.trend, scope, reviewDate),
    riskBroken: gateEnvelope(source.riskBroken, scope, reviewDate),
    riskDown: gateEnvelope(source.riskDown, scope, reviewDate),
    note: gateEnvelope(source.note, scope, reviewDate),
  }
}

function componentRequestScope(reviewDate: string, replay: boolean, reloadNonce: number, identityKey: string): string {
  return `${reviewDate}|${replay ? 'h' : 'l'}|${reloadNonce}|${identityKey}`
}

interface WatchRowView extends WatchlistRow {
  masked: boolean
  reason: string
  tag: string
}

function resolveWatchRow(
  row: WatchlistRow,
  opts: { reviewDate: string; replayMode: boolean; isConfirmedLatest: boolean },
): WatchRowView {
  const base: WatchRowView = { ...row, masked: true, reason: '', tag: '日期未知' }
  if (!isValidIsoDate(opts.reviewDate)) return { ...base, reason: '复盘交易日未确认，不展示自选快照行情' }
  if (!opts.replayMode && !opts.isConfirmedLatest) {
    return { ...base, reason: '最新交易日未确认，不展示自选快照行情', tag: '最新交易日未确认' }
  }
  if (!isValidIsoDate(row.latest_date ?? undefined)) {
    return { ...base, reason: '自选快照日期缺失或无效，不展示行情', tag: '日期未知' }
  }
  if (row.latest_date! > opts.reviewDate) {
    return { ...base, reason: `自选快照晚于复盘日（${row.latest_date} > ${opts.reviewDate}），不混用`, tag: `晚于复盘日（${row.latest_date}）` }
  }
  if (row.latest_date === opts.reviewDate) {
    return { ...base, masked: false, reason: '快照日期与复盘日一致', tag: row.latest_date! }
  }
  return {
    ...base,
    masked: false,
    reason: `自选快照截至 ${row.latest_date}（早于复盘日 ${opts.reviewDate}），非复盘日当日行情`,
    tag: `${row.latest_date}（早于复盘日）`,
  }
}

export default function AfterMarketTerminal() {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const { theme, toggle } = useTheme()
  const { me, logout } = useAuth()
  const watchlistValue = useWatchlist()
  const watchlistRows = watchlistValue.rows ?? []
  const stockResearch = useStockResearch()
  const researchOpen = Boolean(stockResearch.open)
  const closeStockResearch = stockResearch.closeStockResearch
  const chartTheme = useChartThemeVersion()
  const identityKey = me ? `${me.id}:${me.username}` : 'anon'

  const rawDateParam = params.get('date') ?? ''
  const hasUrlDate = rawDateParam !== ''
  const workspace: WorkspaceKey = isWorkspace(params.get('workspace')) ? (params.get('workspace') as WorkspaceKey) : 'overview'
  const codeParam = params.get('code') ?? ''
  const selectedCode = codeParam || '600000'

  const [layout, setLayout] = useState<LayoutPrefs>(() => loadLayout())
  const [layoutOpen, setLayoutOpen] = useState(false)
  const [recent, setRecent] = useState<string[]>(() => loadRecent())
  const [bottomTab, setBottomTab] = useState<BottomTab>(() => (workspace === 'history' ? 'history' : 'watchlist'))
  const [heatFilter, setHeatFilter] = useState<HeatFilter>('all')
  const [heatSort, setHeatSort] = useState<HeatSort>('pct_desc')
  const [heatMode, setHeatMode] = useState<HeatMode>('equal')
  const [hoverBoard, setHoverBoard] = useState<{ code: string; name: string; pct_chg: number | null; amount: number | null; trade_date: string } | null>(null)
  const [trendClassFilter, setTrendClassFilter] = useState<TrendClassFilter>('all')
  const historyListRef = useRef<HTMLDivElement | null>(null)
  const historyLatestRef = useRef<HTMLDivElement | null>(null)
  const focusLatestAfterExitRef = useRef(false)

  const [bootNonce, setBootNonce] = useState(0)
  const [datesRefreshNonce, setDatesRefreshNonce] = useState(0)
  const [latestNonce, setLatestNonce] = useState(0)
  const [datesStateRaw, setDatesState] = useState<DatesState>({ status: 'loading', list: [], error: null, key: '' })
  const [latestOverviewStateRaw, setLatestOverviewState] = useState<LatestOverviewState>({ status: 'idle', data: null, error: null, key: '' })
  const [rawEnvelopes, setRawEnvelopes] = useState<TerminalEnvelopes>(() => idleEnvelopes())
  const [rpsEnv, setRpsEnv] = useState<Envelope<RpsBoard>>(() => idleEnvelope<RpsBoard>())
  const [reloadNonce, setReloadNonce] = useState(0)
  const [loadInfo, setLoadInfo] = useState<{ scope: string; at: string }>({ scope: '', at: '' })
  const epochRef = useRef(0)
  const datesEntryRef = useRef<DatesRequestEntry | null>(null)
  const latestEntryRef = useRef<OverviewRequestEntry | null>(null)
  const rpsCacheRef = useRef<Record<string, { key: string; env: Envelope<RpsBoard> }>>({})

  const setParam = useCallback(
    (key: string, value: string) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          if (value) next.set(key, value)
          else next.delete(key)
          return next
        },
        { replace: true },
      )
    },
    [setParams],
  )

  useEffect(() => {
    try {
      localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout))
    } catch {
      // 存储不可用时仍允许本次会话内折叠/显隐
    }
  }, [layout])

  useEffect(() => {
    try {
      localStorage.setItem(RECENT_KEY, JSON.stringify(recent))
    } catch {
      // ignore
    }
  }, [recent])

  useEffect(() => {
    if (workspace === 'history') setBottomTab('history')
  }, [workspace])

  // 1) 交易日列表（后端 /api/market/dates 升序返回；统一排序为升序，最新在末尾）
  // 请求按 key 存在 ref 中：StrictMode 双 setup / 日期切换后回到最新可复用同一在途请求或已完成缓存，
  // 取消订阅只影响本订阅者，不会让当前 key 永久停在 loading；显式刷新/重试生成新 key 强制重新验证。
  useEffect(() => {
    const key = `${bootNonce}:${datesRefreshNonce}:${identityKey}`
    let alive = true
    let entry = datesEntryRef.current
    if (!entry || entry.key !== key) {
      const promise = api.dates(250).then((rows) => normalizeDates(rows))
      const created: DatesRequestEntry = { key, promise, status: 'loading', list: [], error: null }
      entry = created
      datesEntryRef.current = created
      promise
        .then((rows) => {
          if (datesEntryRef.current !== created) return
          created.status = 'ready'
          created.list = rows
        })
        .catch((err) => {
          if (datesEntryRef.current !== created) return
          created.status = 'error'
          created.error = errorText(err)
        })
    }
    if (entry.status === 'ready') {
      setDatesState({ status: 'ready', list: entry.list, error: null, key })
    } else if (entry.status === 'error') {
      setDatesState({ status: 'error', list: [], error: entry.error, key })
    } else {
      setDatesState({ status: 'loading', list: [], error: null, key })
      entry.promise.then(
        (rows) => {
          if (alive && datesEntryRef.current === entry) setDatesState({ status: 'ready', list: rows, error: null, key })
        },
        (err) => {
          if (alive && datesEntryRef.current === entry) {
            setDatesState({ status: 'error', list: [], error: errorText(err), key })
          }
        },
      )
    }
    return () => {
      alive = false
    }
  }, [bootNonce, datesRefreshNonce, identityKey])

  // 2) 仅最新视图需要无参 overview 以确认最新完整交易日；显式日期视图不请求无参 overview
  // 同日期重进/StrictMode 复用 entry；显式刷新/重试/身份变化使用新 key 重新取数。
  useEffect(() => {
    if (rawDateParam !== '') return
    const key = `${latestNonce}:${identityKey}`
    let alive = true
    let entry = latestEntryRef.current
    if (!entry || entry.key !== key) {
      const promise = api.overview(null)
      const created: OverviewRequestEntry = { key, promise, status: 'loading', data: null, error: null }
      entry = created
      latestEntryRef.current = created
      promise
        .then((data) => {
          if (latestEntryRef.current !== created) return
          created.status = 'ready'
          created.data = data
        })
        .catch((err) => {
          if (latestEntryRef.current !== created) return
          created.status = 'error'
          created.error = errorText(err)
        })
    }
    if (entry.status === 'ready') {
      setLatestOverviewState({ status: 'ready', data: entry.data, error: null, key })
    } else if (entry.status === 'error') {
      setLatestOverviewState({ status: 'error', data: null, error: entry.error, key })
    } else {
      setLatestOverviewState({ status: 'loading', data: null, error: null, key })
      entry.promise.then(
        (data) => {
          if (alive && latestEntryRef.current === entry) setLatestOverviewState({ status: 'ready', data, error: null, key })
        },
        (err) => {
          if (alive && latestEntryRef.current === entry) {
            setLatestOverviewState({ status: 'error', data: null, error: errorText(err), key })
          }
        },
      )
    }
    return () => {
      alive = false
    }
  }, [rawDateParam, latestNonce, identityKey])

  // 状态与请求身份绑定：显式刷新/重试后，effect 写入新代次前旧状态立即按 loading/idle 处理，
  // 避免旧 latest 确认短暂触发 RPS/面板按旧日期取数（也不让旧列表冒充新结果）。
  const datesStateKey = `${bootNonce}:${datesRefreshNonce}:${identityKey}`
  const latestStateKey = `${latestNonce}:${identityKey}`
  const datesState = useMemo<DatesState>(
    () =>
      datesStateRaw.key === datesStateKey
        ? datesStateRaw
        : { status: 'loading', list: [], error: null, key: datesStateKey },
    [datesStateRaw, datesStateKey],
  )
  const latestOverviewState = useMemo<LatestOverviewState>(
    () =>
      latestOverviewStateRaw.key === latestStateKey
        ? latestOverviewStateRaw
        : { status: 'idle', data: null, error: null, key: latestStateKey },
    [latestOverviewStateRaw, latestStateKey],
  )

  const resolution: DateResolution = useMemo(() => {
    const list = datesState.list
    const lastAvailable = list.length ? list[list.length - 1] : ''
    const booting = (raw: string, prev: string | null = null): DateResolution => ({
      mode: 'booting',
      reviewDate: '',
      reviewConfirmed: false,
      latestConfirmed: false,
      latestKnown: lastAvailable,
      rawDate: raw,
      message: null,
      prevValidDate: prev,
    })
    if (rawDateParam !== '') {
      if (!isValidIsoDate(rawDateParam)) {
        return {
          mode: 'invalid-format',
          reviewDate: '',
          reviewConfirmed: false,
          latestConfirmed: false,
          latestKnown: lastAvailable,
          rawDate: rawDateParam,
          message: `URL 日期格式无效：${rawDateParam}；未请求行情数据。`,
          prevValidDate: null,
        }
      }
      if (datesState.status === 'loading') return booting(rawDateParam)
      if (datesState.status === 'error') {
        return {
          mode: 'unknown-date-list',
          reviewDate: '',
          reviewConfirmed: false,
          latestConfirmed: false,
          latestKnown: '',
          rawDate: rawDateParam,
          message: `交易日列表不可用（${datesState.error ?? '未知错误'}），无法确认所选日期 ${rawDateParam} 是否为交易日；未请求行情数据。`,
          prevValidDate: null,
        }
      }
      if (!list.includes(rawDateParam)) {
        const prev = [...list].reverse().find((day) => day < rawDateParam) ?? null
        return {
          mode: 'unsupported-date',
          reviewDate: '',
          reviewConfirmed: false,
          latestConfirmed: false,
          latestKnown: lastAvailable,
          rawDate: rawDateParam,
          message: `所选日期 ${rawDateParam} 不是可用交易日（非交易日、未来日期或库内无数据），未请求行情数据。`,
          prevValidDate: prev,
        }
      }
      return {
        mode: 'ready',
        reviewDate: rawDateParam,
        reviewConfirmed: true,
        latestConfirmed: false,
        latestKnown: lastAvailable,
        rawDate: rawDateParam,
        message: null,
        prevValidDate: null,
      }
    }

    if (datesState.status === 'loading') return booting('')
    if (latestOverviewState.status === 'idle' || latestOverviewState.status === 'loading') return booting('')
    const ovDate =
      latestOverviewState.status === 'ready' && isValidIsoDate(latestOverviewState.data?.trade_date ?? '')
        ? latestOverviewState.data!.trade_date
        : ''

    if (latestOverviewState.status === 'ready' && ovDate) {
      if (datesState.status === 'ready' && list.length) {
        const confirmed = ovDate === lastAvailable
        return {
          mode: 'ready',
          reviewDate: ovDate,
          reviewConfirmed: list.includes(ovDate),
          latestConfirmed: confirmed && list.includes(ovDate),
          latestKnown: lastAvailable,
          rawDate: '',
          message: confirmed
            ? null
            : `最新完整交易日未确认：交易日列表最新 ${lastAvailable} 与市场总览返回日 ${ovDate} 不一致；当前按 ${ovDate} 复盘，RPS/自选快照不展示。`,
          prevValidDate: null,
        }
      }
      if (datesState.status === 'error') {
        return {
          mode: 'ready',
          reviewDate: ovDate,
          reviewConfirmed: false,
          latestConfirmed: false,
          latestKnown: '',
          rawDate: '',
          message: `最新完整交易日未确认：交易日列表不可用（${datesState.error ?? '未知错误'}）；当前按市场总览返回日 ${ovDate} 复盘，RPS/自选快照不展示。`,
          prevValidDate: null,
        }
      }
      return {
        mode: 'ready',
        reviewDate: ovDate,
        reviewConfirmed: false,
        latestConfirmed: false,
        latestKnown: lastAvailable,
        rawDate: '',
        message: `最新完整交易日未确认：交易日列表为空；当前按市场总览返回日 ${ovDate} 复盘，RPS/自选快照不展示。`,
        prevValidDate: null,
      }
    }
    if (latestOverviewState.status === 'error') {
      if (datesState.status === 'ready' && list.length) {
        return {
          mode: 'ready',
          reviewDate: lastAvailable,
          reviewConfirmed: true,
          latestConfirmed: false,
          latestKnown: lastAvailable,
          rawDate: '',
          message: `最新完整交易日未确认：市场总览最新取数失败（${latestOverviewState.error ?? '未知错误'}）；当前按交易日列表最新 ${lastAvailable} 复盘。`,
          prevValidDate: null,
        }
      }
      return {
        mode: 'unknown',
        reviewDate: '',
        reviewConfirmed: false,
        latestConfirmed: false,
        latestKnown: lastAvailable,
        rawDate: '',
        message: '无法确认最新完整交易日：交易日列表与市场总览均不可用。',
        prevValidDate: null,
      }
    }
    if (datesState.status === 'ready' && list.length) {
      return {
        mode: 'ready',
        reviewDate: lastAvailable,
        reviewConfirmed: true,
        latestConfirmed: false,
        latestKnown: lastAvailable,
        rawDate: '',
        message: `最新完整交易日未确认：市场总览未返回有效交易日；当前按交易日列表最新 ${lastAvailable} 复盘。`,
        prevValidDate: null,
      }
    }
    return {
      mode: 'unknown',
      reviewDate: '',
      reviewConfirmed: false,
      latestConfirmed: false,
      latestKnown: lastAvailable,
      rawDate: '',
      message: '无法确认最新完整交易日：缺少可用交易日与市场总览日期。',
      prevValidDate: null,
    }
  }, [rawDateParam, datesState, latestOverviewState])

  const reviewDate = resolution.mode === 'ready' ? resolution.reviewDate : ''
  const lastAvailableDate = datesState.list.length ? datesState.list[datesState.list.length - 1] : ''
  const isConfirmedLatest =
    resolution.mode === 'ready' && !hasUrlDate && resolution.latestConfirmed && reviewDate === lastAvailableDate
  const replayMode = hasUrlDate && resolution.mode === 'ready'

  // 历史回放：点击「回到最新交易日」后，等 URL 日期清空再把焦点放回选中日摘要卡，
  // 保证键盘/读屏用户切换后的焦点落点可预测（不依赖具体浏览器对 disabled/remount 的处理）。
  useEffect(() => {
    if (!rawDateParam && focusLatestAfterExitRef.current) {
      focusLatestAfterExitRef.current = false
      historyLatestRef.current?.focus()
    }
  }, [rawDateParam, reviewDate])
  // 当前口径研究入口（研究抽屉/个股详情/分析）只在“已确认最新交易日且非显式历史”时开放
  const allowCurrentResearch = isConfirmedLatest
  const scope = reviewDate
    ? componentRequestScope(reviewDate, hasUrlDate, reloadNonce, identityKey)
    : ''
  // 渲染期隔离：只有匹配当前日期/模式/重试代次/身份的数据才能进入可见 DOM
  const envelopes = gateEnvelopes(rawEnvelopes, scope, reviewDate)
  const loadedAt = loadInfo.scope === scope && scope ? loadInfo.at : ''
  const activeHoverBoard = hoverBoard && hoverBoard.trade_date === reviewDate ? hoverBoard : null
  const stockName =
    watchlistRows.find((item) => item.code === selectedCode)?.name ??
    (envelopes.trend.payload?.rows.find((row) => row.code === selectedCode)?.name ?? selectedCode)

  // 3) 面板取数：每个复盘日/模式/重试/身份建立新 epoch 与 scope，旧响应不能覆盖新结果
  useEffect(() => {
    if (resolution.mode !== 'ready' || !resolution.reviewDate) {
      epochRef.current += 1
      setRawEnvelopes(idleEnvelopes())
      return
    }
    const date = resolution.reviewDate
    const dateScope = componentRequestScope(date, hasUrlDate, reloadNonce, identityKey)
    const epoch = ++epochRef.current
    const alive = () => epochRef.current === epoch
    const reuseOverview =
      !hasUrlDate && latestOverviewState.status === 'ready' && latestOverviewState.data?.trade_date === date
    const loadingOrValid = <T,>(env: Envelope<T>) => stampEnvelope(env, dateScope)
    setRawEnvelopes({
      overview: loadingOrValid(
        reuseOverview ? validateOverview(latestOverviewState.data, date) : loadingEnvelope<MarketOverview>(date),
      ),
      breadth: loadingOrValid(loadingEnvelope<AdvanceDecline>(date)),
      ranking: loadingOrValid(loadingEnvelope<SectorRanking>(date)),
      rotation: loadingOrValid(loadingEnvelope<SectorRotation>(date)),
      trend: loadingOrValid(loadingEnvelope<ResearchTrendOut>(date)),
      riskBroken: loadingOrValid(loadingEnvelope<LimitPool>(date)),
      riskDown: loadingOrValid(loadingEnvelope<LimitPool>(date)),
      note: loadingOrValid(loadingEnvelope<ReviewNote>(date)),
    })
    const tasks: Promise<void>[] = []
    const load = <T,>(key: keyof TerminalEnvelopes, task: () => Promise<T>, validate: (payload: T | null | undefined, requested: string) => Envelope<T>) => {
      const run = (async () => {
        try {
          const raw = await task()
          if (!alive()) return
          const env = stampEnvelope(validate(raw, date), dateScope)
          setRawEnvelopes((prev) => ({ ...prev, [key]: env } as TerminalEnvelopes))
        } catch (err) {
          if (!alive()) return
          setRawEnvelopes((prev) => ({
            ...prev,
            [key]: stampEnvelope(errorEnvelope<T>(date, errorText(err)), dateScope),
          } as TerminalEnvelopes))
        }
      })()
      tasks.push(run)
    }
    if (!reuseOverview) load('overview', () => api.overview(date), validateOverview)
    load('breadth', () => api.advanceDecline(date), validateBreadth)
    load('ranking', () => api.sectorRanking('kph_selected', date), validateRanking)
    load('rotation', () => api.sectorRotation('kph_selected', { days: 10, top: 8, metric: 'strength' }, date), validateRotation)
    load('trend', () => researchApi.trend({ date, limit: 80 }), validateTrend)
    load('riskBroken', () => api.limitPool('broken', date), (payload, requested) => validatePool(payload, requested, '炸板池'))
    load('riskDown', () => api.limitPool('down', date), (payload, requested) => validatePool(payload, requested, '跌停池'))
    load('note', () => api.note(date), validateNote)
    Promise.all(tasks).then(() => {
      if (alive()) {
        setLoadInfo({
          scope: dateScope,
          at: new Date().toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' }),
        })
      }
    })
    return () => {
      epochRef.current += 1
    }
  }, [resolution.mode, resolution.reviewDate, hasUrlDate, latestOverviewState.status, latestOverviewState.data, reloadNonce, identityKey])

  // 4) 全市场 RPS：只在已确认与复盘日一致的最新视图加载/展示；其他状态清空展示
  useEffect(() => {
    if (!isConfirmedLatest || !reviewDate) {
      setRpsEnv(idleEnvelope<RpsBoard>())
      return
    }
    const rpsScope = componentRequestScope(reviewDate, false, reloadNonce, identityKey)
    const cacheKey = `${reviewDate}|${reloadNonce}|${identityKey}`
    const cached = rpsCacheRef.current[reviewDate]
    if (cached && cached.key === cacheKey && cached.env.status === 'success') {
      setRpsEnv(stampEnvelope(cached.env, rpsScope))
      return
    }
    let alive = true
    setRpsEnv(stampEnvelope(loadingEnvelope<RpsBoard>(reviewDate), rpsScope))
    api
      .rpsBoard({ limit: 30 })
      .then((board) => {
        if (!alive) return
        const env = validateRps(board, reviewDate)
        const stamped = stampEnvelope(env, rpsScope)
        if (env.status === 'success') rpsCacheRef.current[reviewDate] = { key: cacheKey, env: stamped }
        setRpsEnv(stamped)
      })
      .catch((err) => {
        if (alive) setRpsEnv(stampEnvelope(errorEnvelope<RpsBoard>(reviewDate, errorText(err)), rpsScope))
      })
    return () => {
      alive = false
    }
  }, [isConfirmedLatest, reviewDate, reloadNonce, identityKey])

  // 5) UI 状态
  const toggleHidden = (id: PanelId) => {
    setLayout((prev) => ({
      ...prev,
      hidden: prev.hidden.includes(id) ? prev.hidden.filter((item) => item !== id) : [...prev.hidden, id],
    }))
  }
  const toggleCollapsed = (id: PanelId) => {
    setLayout((prev) => ({ ...prev, collapsed: { ...prev.collapsed, [id]: !prev.collapsed[id] } }))
  }
  const restoreLayout = () => {
    setLayout(DEFAULT_LAYOUT)
    setLayoutOpen(false)
    setParam('workspace', '')
  }
  const selectStock = useCallback(
    (code: string) => {
      setParam('code', code)
      setRecent((prev) => [code, ...prev.filter((item) => item !== code)].slice(0, 6))
    },
    [setParam],
  )
  const retryAll = () => {
    // 显式全量刷新：面板与只读 K 线缓存一起失效；最新视图同时重新验证交易日列表与无参 overview
    // （不能永远复用首个 overview 快照）；历史模式不新增无参 overview 请求。
    clearReadonlyKlineSession()
    setReloadNonce((value) => value + 1)
    if (!hasUrlDate) {
      setLatestNonce((value) => value + 1)
      setDatesRefreshNonce((value) => value + 1)
      void watchlistValue.refresh()
    }
  }
  const retryBootstrap = () => {
    setBootNonce((value) => value + 1)
    setLatestNonce((value) => value + 1)
  }
  const exitReplay = () => setParam('date', '')

  // 切换复盘日/模式/重试/身份时清理热图悬停状态（渲染期另有 activeHoverBoard 门禁，首个 commit 即不显示旧 tooltip）
  useEffect(() => {
    setHoverBoard(null)
  }, [scope])

  // 非“已确认最新且非显式历史”上下文：任何已打开的研究抽屉（含深链 ?stock=）都关闭，
  // 避免在历史/未确认复盘上下文里继续展示当前最新口径侧栏。
  useEffect(() => {
    if (!allowCurrentResearch && researchOpen && typeof closeStockResearch === 'function') {
      closeStockResearch()
    }
  }, [allowCurrentResearch, researchOpen, closeStockResearch])

  // RC-02：终端离场（登出/被守卫卸载/路由离开）后结束只读 K 线会话，清空缓存/在途并递增会话代次，
  // 避免同账户 TTL 内重新登录命中旧缓存。延迟 0ms 执行并在 StrictMode 立即重挂时取消，
  // 防止开发态双 setup 清掉在途请求导致重复 GET。
  const klineSessionClearTimerRef = useRef<number | null>(null)
  useEffect(() => {
    if (klineSessionClearTimerRef.current !== null) {
      window.clearTimeout(klineSessionClearTimerRef.current)
      klineSessionClearTimerRef.current = null
    }
    return () => {
      klineSessionClearTimerRef.current = window.setTimeout(() => {
        klineSessionClearTimerRef.current = null
        clearReadonlyKlineSession()
      }, 0)
    }
  }, [])

  const isCollapsed = (id: PanelId) => Boolean(layout.collapsed[id])
  const isHidden = (id: PanelId) => layout.hidden.includes(id)
  const togglePanel = (id: PanelId) => toggleCollapsed(id)

  const metaOf = (env: Envelope<unknown>, loadingText = '载入中…'): string => {
    if (env.status === 'loading' || env.status === 'idle') return loadingText
    if (env.status === 'error') return '不可用'
    if (env.status === 'mismatch') return `错日（返回 ${env.actual ?? '未知'}）`
    return `数据日 ${env.actual ?? '—'}${env.detail ? ` · ${env.detail}` : ''}`
  }

  const statusBlock = (env: Envelope<unknown>, label: string): ReactNode | null => {
    if (env.status === 'loading' || env.status === 'idle') {
      return (
        <div className="py-4 text-center text-[11px] text-fg-dim">
          正在载入 {env.requested || reviewDate || '—'} {label}…
        </div>
      )
    }
    if (env.status === 'error') {
      return (
        <div className="flex flex-wrap items-center gap-2 border border-danger/40 bg-ink-850 px-2 py-1.5 text-[11px] text-danger">
          <span>
            {label}不可用：{env.error ?? '未知错误'}
          </span>
          <button type="button" onClick={retryAll} className="border border-line px-1.5 text-fg-muted hover:text-fg">
            重试
          </button>
        </div>
      )
    }
    if (env.status === 'mismatch') {
      return (
        <div className="flex flex-wrap items-center gap-2 border border-danger/40 bg-ink-850 px-2 py-1.5 text-[11px] text-danger">
          <span>
            {label}错日：{env.detail ?? `数据日期 ${env.actual ?? '未知'} 与复盘日 ${env.requested} 不一致，已停止展示`}
          </span>
          <button type="button" onClick={retryAll} className="border border-line px-1.5 text-fg-muted hover:text-fg">
            重试
          </button>
        </div>
      )
    }
    return null
  }

  const watchViews = watchlistRows.map((row) =>
    resolveWatchRow(row, { reviewDate, replayMode, isConfirmedLatest }),
  )
  const watchlistLoading = watchlistValue.loading ?? false
  const watchlistError = watchlistValue.error ?? null

  const renderPanel = (id: PanelId, content: ReactNode, meta?: ReactNode, className = '', titleOverride?: string) => {
    if (isHidden(id)) return null
    return (
      <TerminalPanel
        id={id}
        title={titleOverride ?? panelTitle(id)}
        meta={meta}
        collapsed={isCollapsed(id)}
        onToggle={() => togglePanel(id)}
        className={className}
      >
        {content}
      </TerminalPanel>
    )
  }

  const renderKlinePanel = (tall: boolean, className = '') => {
    if (isHidden('kline')) return null
    return (
      <KlinePanel
        collapsed={isCollapsed('kline')}
        onToggle={() => togglePanel('kline')}
        code={selectedCode}
        name={stockName}
        reviewDate={reviewDate}
        replayMode={replayMode}
        allowCurrentResearch={allowCurrentResearch}
        identityKey={identityKey}
        reloadSignal={reloadNonce}
        tall={tall}
        standard={layout.density === 'standard'}
        theme={theme}
        chartTheme={chartTheme}
        onExitReplay={exitReplay}
        onRetryLatest={retryBootstrap}
        className={className}
      />
    )
  }

  const renderOverview = () => {
    const env = envelopes.overview
    const block = statusBlock(env, '市场总览')
    if (block) return <div className="p-2">{block}</div>
    const data = env.payload
    if (!data) {
      return <div className="p-3 text-[11px] text-fg-dim">市场总览数据不可用</div>
    }
    const indexes = data.indexes ?? []
    const sentiment = data.sentiment
    const totalAmount = sentiment?.total_amount ?? null
    let completeness = 'UNKNOWN'
    if (!isConfirmedLatest && !replayMode) {
      completeness = 'UNKNOWN/PARTIAL（最新完整交易日未确认；现有接口不足以确认全部收盘数据完整）'
    } else if (sentiment) {
      completeness = 'PARTIAL（仅有情绪快照字段；现有接口不足以确认全市场收盘数据完整）'
    } else {
      completeness = 'INCOMPLETE（缺少情绪快照字段；无法确认完整）'
    }
    const completenessState = !isConfirmedLatest && !replayMode ? 'UNKNOWN' : sentiment ? 'PARTIAL' : 'INCOMPLETE'
    return (
      <div className="grid gap-2 p-2.5">
        <div className="flex flex-wrap items-center justify-between gap-1 text-[10px] text-fg-dim">
          <span className="inline-flex items-center gap-1.5 tracking-[0.08em] text-fg-muted">
            <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-accent" />
            市场收盘概览 · MARKET CLOSE
          </span>
          <span className="num">交易日 {env.actual ?? '—'}</span>
        </div>
        <div className="grid grid-cols-[repeat(auto-fit,minmax(118px,1fr))] gap-1.5">
          {indexes.slice(0, 5).map((item) => {
            const tone = item.pct_chg == null ? 'bg-line' : item.pct_chg > 0 ? 'bg-up' : item.pct_chg < 0 ? 'bg-down' : 'bg-fg-dim'
            return (
              <div key={item.code} className="relative min-w-0 overflow-hidden rounded-sm border border-line-soft bg-ink-850 px-2 py-1.5">
                <span aria-hidden className={`absolute inset-x-0 top-0 h-[2px] ${tone}`} />
                <div className="flex items-baseline justify-between gap-1">
                  <span className="truncate text-[10.5px] font-medium text-fg-muted">{item.name ?? item.code}</span>
                  <span className="num shrink-0 text-[9px] text-fg-dim">{item.code}</span>
                </div>
                <div className="num mt-0.5 truncate text-[17px] font-semibold leading-5 text-fg">{fmtNum(item.close, 2)}</div>
                <div className="num mt-0.5 flex items-center justify-between gap-1 text-[10px] leading-3">
                  <span className={`truncate font-medium ${toneClass(item.pct_chg)}`}>{fmtPct(item.pct_chg)}</span>
                  <span className="truncate text-fg-dim">{fmtAmount(item.amount)}</span>
                </div>
              </div>
            )
          })}
        </div>
        <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3 min-[1600px]:grid-cols-6">
          <Metric label="成交额" value={fmtAmount(totalAmount)} hint="情绪快照 · 沪深两项指数合计" />
          <Metric label="上涨 / 下跌" value={`${fmtInt(sentiment?.up_count)} / ${fmtInt(sentiment?.down_count)}`} hint="情绪快照 · 乐咕全市场宽度" />
          <Metric label="涨停 / 跌停" value={`${fmtInt(sentiment?.limit_up_count)} / ${fmtInt(sentiment?.limit_down_count)}`} hint="情绪快照 · 收盘" />
          <Metric label="封板率" value={fmtNum(sentiment?.seal_rate, 1, '%')} hint="情绪快照字段" />
          <Metric label="炸板率" value={fmtNum(sentiment?.broken_rate, 1, '%')} hint="情绪快照字段" />
          <Metric label="最高连板" value={fmtNum(sentiment?.max_consecutive, 0)} hint="情绪快照 · 收盘" />
        </div>
        <div
          className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-sm border border-line-soft bg-ink-850/55 px-2 py-1.5 text-[10px] text-fg-dim"
          data-overview-completeness={completenessState}
        >
          <span className="num text-fg-muted">数据日 {env.actual ?? '—'}</span>
          <span className="truncate text-warn">数据完整性：{completeness}</span>
          {data.divergence?.title && <span className="truncate text-fg-muted">结构提示：{data.divergence.title}</span>}
        </div>
        <div
          data-overview-sources
          className="grid gap-1 rounded-sm border border-line-soft bg-ink-850/35 px-2 py-1.5 text-[10px] leading-4 text-fg-dim"
        >
          <div className="flex flex-wrap gap-x-3 gap-y-0.5">
            <span className="text-fg-muted">来源与日期（同屏口径说明）</span>
            <span className="num">指数：IndexDaily 指数日线（{env.actual ?? '—'}，{indexes.length} 条）</span>
            <span>情绪快照：上涨/下跌/成交额/涨停等取自采集写入的 MarketSentiment 快照</span>
          </div>
          <div className="flex flex-wrap gap-x-3 gap-y-0.5">
            <span className="text-ok">可确认：交易日与各响应日期一致、指数行存在、{sentiment ? '情绪快照字段存在' : '缺少情绪快照字段'}</span>
            <span className="text-warn">
              未确认：全市场收盘数据完整性（接口无 completeness/覆盖字段）；情绪快照上涨/下跌（乐咕全市场宽度）与涨跌分布（StockDaily 个股日线现算）口径不同，
              <span className="text-fg-muted">两者不可直接相减</span>
            </span>
          </div>
        </div>
      </div>
    )
  }

  const renderBreadth = () => {
    const env = envelopes.breadth
    const block = statusBlock(env, '涨跌分布')
    if (block) return <div className="p-2">{block}</div>
    const data = env.payload
    if (env.status === 'empty' || !data) {
      return <div className="p-3 text-center text-[11px] text-fg-dim">涨跌分布数据不可用</div>
    }
    const total = data.total > 0 ? data.total : 0
    const upPct = total > 0 ? (data.up / total) * 100 : 0
    const flatPct = total > 0 ? (data.flat / total) * 100 : 0
    const downPct = total > 0 ? (data.down / total) * 100 : 0
    return (
      <div className="grid gap-2 p-2.5">
        <div className="grid grid-cols-3 gap-1.5 text-center">
          <div className="rounded-sm border border-line-soft bg-ink-850 px-1.5 py-1.5">
            <div className="text-[10px] text-fg-dim">上涨</div>
            <div className="num mt-0.5 text-[17px] font-semibold leading-5 text-up">{fmtInt(data.up)}</div>
          </div>
          <div className="rounded-sm border border-line-soft bg-ink-850 px-1.5 py-1.5">
            <div className="text-[10px] text-fg-dim">平盘</div>
            <div className="num mt-0.5 text-[17px] font-semibold leading-5 text-fg-muted">{fmtInt(data.flat)}</div>
          </div>
          <div className="rounded-sm border border-line-soft bg-ink-850 px-1.5 py-1.5">
            <div className="text-[10px] text-fg-dim">下跌</div>
            <div className="num mt-0.5 text-[17px] font-semibold leading-5 text-down">{fmtInt(data.down)}</div>
          </div>
        </div>
        <div className="flex h-2 overflow-hidden rounded-full bg-ink-800" aria-hidden>
          <span style={{ width: `${upPct}%`, backgroundColor: withAlpha(CHART.up, 0.82) }} />
          <span style={{ width: `${flatPct}%`, backgroundColor: withAlpha(CHART.fgMuted, 0.5) }} />
          <span style={{ width: `${downPct}%`, backgroundColor: withAlpha(CHART.down, 0.82) }} />
        </div>
        <div className="grid gap-1">
          {(data.buckets ?? []).map((bucket) => {
            const isUp = (bucket.upper ?? 0) > 0 || bucket.label.includes('涨')
            const isDown = (bucket.lower ?? 0) < 0 || bucket.label.includes('跌')
            const color = isUp && !isDown ? CHART.up : isDown && !isUp ? CHART.down : CHART.fgDim
            const width = data.total > 0 ? Math.max(bucket.count > 0 ? 1 : 0, (bucket.count / data.total) * 100) : 0
            return (
              <div key={bucket.label} className="grid grid-cols-[64px_minmax(0,1fr)_48px] items-center gap-1.5 text-[10px]">
                <span className="truncate text-fg-muted">{bucket.label}</span>
                <div className="h-2 overflow-hidden rounded-sm bg-ink-800">
                  <div className="h-full rounded-sm" style={{ width: `${width}%`, backgroundColor: withAlpha(color, 0.78) }} />
                </div>
                <span className="num text-right text-fg">{fmtInt(bucket.count)}</span>
              </div>
            )
          })}
        </div>
        <div className="num flex flex-wrap gap-x-2.5 gap-y-0.5 rounded-sm border border-line-soft bg-ink-850/55 px-2 py-1 text-[10px] text-fg-dim">
          <span>数据日 {env.actual ?? data.trade_date}</span>
          <span>口径：StockDaily 个股日线现算（仅含当日有真实涨跌幅的股票；停牌无涨跌幅不记平盘）</span>
          <span>平均 {fmtPct(data.avg_pct)}</span>
          <span>中位 {fmtPct(data.median_pct)}</span>
          <span>合计 {fmtInt(data.total)} 只</span>
        </div>
      </div>
    )
  }

  const renderHeatmap = (big: boolean) => {
    const env = envelopes.ranking
    const block = statusBlock(env, '板块热力图')
    if (block) return <div className="p-2">{block}</div>
    const ranking = env.payload
    if (env.status === 'empty' || !ranking || (ranking.boards ?? []).length === 0) {
      return (
        <div className="p-3 text-center text-[11px] text-fg-dim">
          {env.status === 'empty' || ranking ? `数据日 ${env.actual ?? '—'} · 该交易日没有板块数据` : '板块数据不可用'}
        </div>
      )
    }
    const boards = ranking.boards ?? []
    const tradeDate = env.actual ?? ranking.trade_date
    const counts = {
      all: boards.length,
      up: boards.filter((b) => b.pct_chg != null && b.pct_chg > 0).length,
      down: boards.filter((b) => b.pct_chg != null && b.pct_chg < 0).length,
      flat: boards.filter((b) => b.pct_chg != null && b.pct_chg === 0).length,
      missing: boards.filter((b) => b.pct_chg == null).length,
    }
    const filtered = boards.filter((board) => heatFilterMatch(board, heatFilter))
    const sorted = filtered
      .map((board, index) => ({ board, index }))
      .sort((a, b) => heatSortCompare(a.board, b.board, heatSort) || a.index - b.index)
      .map((item) => item.board)
    const hover = (board: SectorQuote) =>
      setHoverBoard({ code: board.code, name: board.name, pct_chg: board.pct_chg, amount: board.amount, trade_date: tradeDate })
    const boardTitle = (board: SectorQuote) =>
      `${board.name} · ${tradeDate} · 涨跌幅 ${fmtPct(board.pct_chg)} · 成交额 ${fmtAmount(board.amount)}`
    const openBoard = (board: SectorQuote) =>
      navigate(`/sectors?date=${encodeURIComponent(tradeDate)}&code=${encodeURIComponent(board.code)}`)
    const renderGridBoard = (board: SectorQuote) => {
      const colors = boardColors(board)
      return (
        <button
          key={board.code}
          type="button"
          role="listitem"
          data-heat-board={board.code}
          title={boardTitle(board)}
          aria-label={`板块 ${board.name} 涨跌幅 ${board.pct_chg == null ? '缺失' : fmtPct(board.pct_chg)} 成交额 ${fmtAmount(board.amount)}`}
          onMouseEnter={() => hover(board)}
          onMouseLeave={() => setHoverBoard(null)}
          onFocus={() => hover(board)}
          onBlur={() => setHoverBoard(null)}
          onClick={() => openBoard(board)}
          style={{ backgroundColor: colors.bg, borderLeft: `3px solid ${colors.base}` }}
          className={`zfj-heat-cell min-w-0 px-2 py-1.5 text-left ${big ? 'min-h-[52px]' : 'min-h-[46px]'}`}
        >
          <div className="truncate text-[11px] font-medium leading-4 text-fg">{board.name}</div>
          <div className="num mt-0.5 flex items-center justify-between gap-1 text-[10px] leading-3">
            <span className={`whitespace-nowrap font-medium ${board.pct_chg == null ? 'text-fg-dim' : colors.text}`}>
              {board.pct_chg == null ? '缺失' : fmtPct(board.pct_chg)}
            </span>
            <span className="whitespace-nowrap text-fg-dim">{board.amount == null ? '—' : fmtAmount(board.amount)}</span>
          </div>
        </button>
      )
    }
    const renderRectBoard = (board: SectorQuote, rect: TreemapRect) => {
      const colors = boardColors(board)
      return (
        <div
          key={board.code}
          className="absolute p-px"
          style={{ left: `${rect.x}%`, top: `${rect.y}%`, width: `${rect.w}%`, height: `${rect.h}%` }}
        >
          <button
            type="button"
            data-heat-board={board.code}
            title={boardTitle(board)}
            aria-label={`板块 ${board.name} 涨跌幅 ${board.pct_chg == null ? '缺失' : fmtPct(board.pct_chg)} 成交额 ${fmtAmount(board.amount)}`}
            onMouseEnter={() => hover(board)}
            onMouseLeave={() => setHoverBoard(null)}
            onFocus={() => hover(board)}
            onBlur={() => setHoverBoard(null)}
            onClick={() => openBoard(board)}
            style={{ backgroundColor: colors.bg, borderColor: colors.base, borderLeftWidth: 3 }}
            className="zfj-heat-cell flex h-full w-full min-w-0 flex-col overflow-hidden border p-1 text-left"
          >
            <span className="truncate text-[10px] font-medium leading-3 text-fg">{board.name}</span>
            <span className={`num mt-auto truncate text-[10px] font-medium leading-3 ${board.pct_chg == null ? 'text-fg-dim' : colors.text}`}>
              {board.pct_chg == null ? '缺失' : fmtPct(board.pct_chg)}
            </span>
          </button>
        </div>
      )
    }
    const amountBoards = sorted.filter((b) => b.amount != null && b.amount > 0)
    const noAmountBoards = sorted.filter((b) => !(b.amount != null && b.amount > 0))
    const rects = new Map<string, TreemapRect>()
    if (heatMode === 'amount' && amountBoards.length > 0) {
      layoutTreemap(amountBoards.map((b) => ({ code: b.code, value: b.amount! })), 0, 0, 100, 100, rects)
    }
    const gridMax = big
      ? layout.density === 'standard'
        ? 'max-h-[600px]'
        : 'max-h-[540px]'
      : layout.density === 'standard'
        ? 'max-h-[360px]'
        : 'max-h-[320px]'
    const treemapHeight = big
      ? layout.density === 'standard'
        ? 560
        : 500
      : layout.density === 'standard'
        ? 320
        : 280
    return (
      <div className="grid gap-2 p-2.5">
        <div className="grid gap-1.5 rounded-sm border border-line-soft bg-ink-850/65 p-2">
          <div data-heat-classification className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[10px] text-fg-dim">
            <span className="rounded-sm border border-line-soft bg-ink-900 px-1.5 py-0.5 text-fg-muted">
              分类口径：开盘啦精选（kph_selected）
            </span>
            <span>行情来源：SectorDaily 板块日线（行情快照，不等同成分快照）</span>
            <span>缺失 {counts.missing} 个按「缺失」灰显，不染成平盘</span>
            <Link to="/data-quality" className="text-accent-ink hover:underline">
              成分快照状态见数据质量
            </Link>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
            <span className="text-fg-dim">
              {heatMode === 'equal'
                ? '面积：等面积矩阵（不使用臆造市值）'
                : heatMode === 'amount'
                  ? '面积：成交额面积（仅按现有 amount 字段比例；不使用臆造市值）'
                  : '清单模式：全量板块列表'}
            </span>
            <span className="ml-auto flex items-center gap-1">
              {(
                [
                  ['equal', '等面积'],
                  ['amount', '成交额面积'],
                  ['list', '清单'],
                ] as [HeatMode, string][]
              ).map(([mode, label]) => (
                <button
                  key={mode}
                  type="button"
                  aria-pressed={heatMode === mode}
                  onClick={() => setHeatMode(mode)}
                  className={`border px-1.5 py-0.5 ${heatMode === mode ? 'border-accent bg-accent/10 text-accent' : 'border-line bg-ink-900 text-fg-muted hover:text-fg'}`}
                >
                  {label}
                </button>
              ))}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
            {(
              [
                ['all', '全部', counts.all],
                ['up', '上涨', counts.up],
                ['down', '下跌', counts.down],
                ['flat', '平盘', counts.flat],
                ['missing', '缺失', counts.missing],
              ] as [HeatFilter, string, number][]
            ).map(([filter, label, count]) => (
              <button
                key={filter}
                type="button"
                aria-pressed={heatFilter === filter}
                onClick={() => setHeatFilter(filter)}
                className={`border px-1.5 py-0.5 ${heatFilter === filter ? 'border-accent bg-accent/10 text-accent' : 'border-line bg-ink-900 text-fg-muted hover:text-fg'}`}
              >
                {label} {count}
              </button>
            ))}
            <select
              aria-label="热力图排序"
              value={heatSort}
              onChange={(event) => setHeatSort(event.target.value as HeatSort)}
              className="num ml-auto h-6 border border-line bg-ink-900 px-1.5 text-[10px] text-fg"
            >
              <option value="pct_desc">涨跌幅降序</option>
              <option value="pct_asc">涨跌幅升序</option>
              <option value="amount_desc">成交额降序</option>
              <option value="amount_asc">成交额升序</option>
            </select>
          </div>
        </div>

        {heatMode !== 'list' && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-sm border border-line-soft bg-ink-900/45 px-2 py-1 text-[10px] text-fg-dim" data-heat-legend>
            <span className="text-fg-muted">涨跌色阶</span>
            <span className="inline-flex items-center gap-1">
              <span className="h-2 w-2 rounded-sm" style={{ backgroundColor: withAlpha(CHART.down, 0.52) }} />
              跌 ≥ 6%
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="h-2 w-2 rounded-sm" style={{ backgroundColor: withAlpha(CHART.down, 0.30) }} />
              跌 3%
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="h-2 w-2 rounded-sm" style={{ backgroundColor: withAlpha(CHART.fgMuted, 0.28) }} />
              平盘
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="h-2 w-2 rounded-sm" style={{ backgroundColor: withAlpha(CHART.up, 0.30) }} />
              涨 3%
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="h-2 w-2 rounded-sm" style={{ backgroundColor: withAlpha(CHART.up, 0.52) }} />
              涨 ≥ 6%
            </span>
            <span className="ml-auto">红涨绿跌 · 缺失为灰</span>
          </div>
        )}

        {sorted.length === 0 ? (
          <div className="py-4 text-center text-[11px] text-fg-dim">当前筛选条件下没有板块</div>
        ) : heatMode === 'equal' ? (
          <div className={`overflow-y-auto rounded-sm border border-line-soft bg-line/50 ${gridMax}`}>
            <div role="list" className={`grid gap-[3px] p-[3px] ${big ? 'grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 2xl:grid-cols-6' : 'grid-cols-2 sm:grid-cols-3 xl:grid-cols-4'}`}>
              {sorted.map(renderGridBoard)}
            </div>
          </div>
        ) : heatMode === 'list' ? (
          <div className={`overflow-auto rounded-sm border border-line-soft ${gridMax}`}>
            <table className="grid-table w-full min-w-[360px] text-[11px]">
              <thead>
                <tr>
                  <th className="w-8">#</th>
                  <th>板块</th>
                  <th className="text-right">涨跌幅</th>
                  <th className="text-right">成交额</th>
                  <th>状态</th>
                </tr>
              </thead>
              <tbody>
                {sorted.map((board, index) => {
                  const colors = boardColors(board)
                  return (
                    <tr key={board.code}>
                      <td className="num text-fg-dim">{index + 1}</td>
                      <td className="min-w-0">
                        <button
                          type="button"
                          data-heat-board={board.code}
                          title={boardTitle(board)}
                          onClick={() => openBoard(board)}
                          onMouseEnter={() => hover(board)}
                          onMouseLeave={() => setHoverBoard(null)}
                          className="block max-w-full truncate text-left text-fg hover:text-accent-ink"
                        >
                          {board.name}
                        </button>
                      </td>
                      <td className={`num whitespace-nowrap text-right ${board.pct_chg == null ? 'text-fg-dim' : colors.text}`}>
                        {board.pct_chg == null ? '缺失' : fmtPct(board.pct_chg)}
                      </td>
                      <td className="num whitespace-nowrap text-right">{board.amount == null ? '—' : fmtAmount(board.amount)}</td>
                      <td className="whitespace-nowrap text-fg-dim">
                        {board.pct_chg == null ? '缺失' : board.pct_chg > 0 ? '上涨' : board.pct_chg < 0 ? '下跌' : '平盘'}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : amountBoards.length === 0 ? (
          <div className="grid gap-1">
            <div className="text-[10px] text-warn">当前筛选结果没有有效成交额（amount），无法按成交额面积展示；以下按等面积显示。</div>
            <div className={`overflow-y-auto rounded-sm border border-line-soft bg-line/50 ${gridMax}`}>
              <div role="list" className={`grid gap-[3px] p-[3px] ${big ? 'grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5' : 'grid-cols-2 sm:grid-cols-3 xl:grid-cols-4'}`}>
                {sorted.map(renderGridBoard)}
              </div>
            </div>
          </div>
        ) : (
          <div className="grid gap-1">
            <div className="relative w-full overflow-hidden rounded-sm border border-line-soft bg-ink-950" style={{ height: treemapHeight }}>
              {amountBoards.map((board) => {
                const rect = rects.get(board.code)
                return rect ? renderRectBoard(board, rect) : null
              })}
            </div>
            {noAmountBoards.length > 0 && (
              <div className="grid gap-1">
                <div className="text-[10px] text-fg-dim">无成交额/缺失成交额板块（{noAmountBoards.length}，等面积单列）</div>
                <div role="list" className="grid grid-cols-2 gap-[3px] rounded-sm border border-line-soft bg-line/50 p-[3px] sm:grid-cols-3 xl:grid-cols-4">
                  {noAmountBoards.map(renderGridBoard)}
                </div>
              </div>
            )}
          </div>
        )}

        <div className="num flex flex-wrap items-center gap-x-2.5 gap-y-0.5 rounded-sm border border-line-soft bg-ink-850/55 px-2 py-1 text-[10px] text-fg-dim">
          <span>交易日 {tradeDate}</span>
          <span>
            分类 kph_selected · 已显示 {sorted.length} / 返回 {boards.length} · 接口总数 {ranking.total} · 缺失 {counts.missing}
          </span>
          {env.detail && <span className="text-warn">{env.detail}</span>}
          {activeHoverBoard ? (
            <span role="tooltip" className="text-fg-muted">
              {activeHoverBoard.name} · {activeHoverBoard.trade_date} · 涨跌幅 {fmtPct(activeHoverBoard.pct_chg)} · 成交额 {fmtAmount(activeHoverBoard.amount)}
            </span>
          ) : (
            <span>悬停查看名称 / 交易日 / 涨跌幅</span>
          )}
        </div>
      </div>
    )
  }

  const renderTrendRows = (compact: boolean, maxHeightClass: string) => {
    const env = envelopes.trend
    const block = statusBlock(env, '趋势候选')
    if (block) return <div className="p-2">{block}</div>
    const allRows = env.payload?.rows ?? []
    if (env.status === 'empty' || allRows.length === 0) {
      return (
        <div className="px-2 py-3 text-[11px] text-fg-dim">
          数据日 {env.actual ?? '—'} · 该交易日没有趋势候选返回
        </div>
      )
    }
    // 展示分类：只过滤**已返回**行，保持原顺序、原状态字符串与请求上限不变。
    const rows =
      trendClassFilter === 'all' ? allRows : allRows.filter((row) => row.state === trendClassFilter)
    if (rows.length === 0) {
      return (
        <div className="px-2 py-3 text-[11px] text-fg-dim">
          当前展示分类「{trendClassFilter}」下没有已返回行（仅过滤已返回 {allRows.length} 条，未重新请求、未改变排序）
        </div>
      )
    }
    return (
      <div className={`min-w-0 overflow-auto rounded-sm border border-line-soft ${maxHeightClass}`}>
        {compact ? (
          <table className="w-full table-fixed border-collapse text-[10px]">
            <colgroup>
              <col className="w-[38%]" />
              <col className="w-[22%]" />
              <col className="w-[11%]" />
              <col className="w-[12%]" />
              <col className="w-[17%]" />
            </colgroup>
            <thead className="sticky top-0 z-10 bg-ink-850">
              <tr className="border-b border-line-soft text-left text-fg-dim">
                <th className="sticky left-0 z-20 bg-ink-850 px-1.5 py-1 font-medium">代码 / 名称</th>
                <th className="px-1.5 py-1 font-medium">状态</th>
                <th className="px-1.5 py-1 text-right font-medium">天</th>
                <th className="px-1.5 py-1 text-right font-medium">RPS60</th>
                <th className="px-1.5 py-1 text-right font-medium">研究</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={`${row.code}-${index}`} data-trend-row={row.code} className="border-t border-line-soft hover:bg-ink-850/50">
                  <td className="sticky left-0 z-[1] min-w-0 bg-ink-900 px-1.5 py-1">
                    <button
                      type="button"
                      onClick={() => selectStock(row.code)}
                      title={`${row.code} ${row.name ?? '—'} 收盘 ${fmtNum(row.close, 2)} ${(row.reasons ?? []).join('；')}`}
                      className="block max-w-full truncate text-left"
                    >
                      <span className="num text-accent-ink hover:underline">{row.code}</span>
                      <span className="ml-1 text-fg-muted">{row.name ?? '—'}</span>
                    </button>
                  </td>
                  <td className="min-w-0 px-1.5 py-1" title={(row.reasons ?? []).join('；') || row.state}>
                    <span className="zfj-state-badge" data-tone={trendStateTone(row.state)}>
                      {row.state}
                    </span>
                  </td>
                  <td className="num whitespace-nowrap px-1.5 py-1 text-right">{fmtInt(row.trend_days)}</td>
                  <td className="num whitespace-nowrap px-1.5 py-1 text-right font-medium">{fmtNum(row.rps60, 1)}</td>
                  <td className="whitespace-nowrap px-1.5 py-1 text-right">
                    {!allowCurrentResearch ? (
                      <span
                        aria-disabled="true"
                        data-research-blocked="true"
                        title={
                          replayMode
                            ? '历史回放：研究抽屉为当前口径，已禁用；请退出历史回放后使用'
                            : '最新完整交易日未确认：研究抽屉为当前最新口径，已阻断；请先重新确认最新交易日或明确离开复盘上下文'
                        }
                        className="inline-flex min-h-[20px] min-w-[20px] items-center justify-center border border-line px-1 text-[10px] text-fg-dim"
                      >
                        研
                      </span>
                    ) : (
                      <QuickResearch code={row.code} asOfDate={reviewDate} />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <table className="grid-table w-full min-w-[460px] table-fixed text-[11px]">
            <colgroup>
              <col className="w-[30%]" />
              <col className="w-[18%]" />
              <col className="w-[11%]" />
              <col className="w-[11%]" />
              <col className="w-[12%]" />
              <col className="w-[18%]" />
            </colgroup>
            <thead className="sticky top-0 z-10 bg-ink-900">
              <tr>
                <th className="sticky left-0 z-20 bg-ink-900 shadow-[1px_0_0_var(--color-line-soft)]">代码 / 名称</th>
                <th className="text-left">状态</th>
                <th className="text-right">趋势天数</th>
                <th className="text-right">RPS60</th>
                <th className="text-right">收盘</th>
                <th className="text-right">研究</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={`${row.code}-${index}`} data-trend-row={row.code} data-selected={row.code === selectedCode ? 'true' : undefined}>
                  <td className="sticky left-0 z-[1] min-w-0 bg-ink-900 shadow-[1px_0_0_var(--color-line-soft)] data-[selected=true]:bg-accent/5">
                    <button
                      type="button"
                      onClick={() => selectStock(row.code)}
                      title={`${row.code} ${row.name ?? '—'} 收盘 ${fmtNum(row.close, 2)} ${(row.reasons ?? []).join('；')}`}
                      className="block max-w-full truncate text-left"
                    >
                      <span className="num text-accent-ink hover:underline">{row.code}</span>
                      <span className="ml-1 text-fg-muted">{row.name ?? '—'}</span>
                    </button>
                  </td>
                  <td className="min-w-0 text-left" title={(row.reasons ?? []).join('；') || row.state}>
                    <span className="zfj-state-badge" data-tone={trendStateTone(row.state)}>
                      {row.state}
                    </span>
                  </td>
                  <td className="num whitespace-nowrap text-right">{fmtInt(row.trend_days)}</td>
                  <td className="num whitespace-nowrap text-right font-medium">{fmtNum(row.rps60, 1)}</td>
                  <td className="num whitespace-nowrap text-right">
                    {!allowCurrentResearch ? (
                      <span
                        title={
                          replayMode
                            ? '历史回放：个股详情为最新口径，已禁止静默跳转'
                            : '最新完整交易日未确认：个股详情为当前最新口径，已阻断静默跳转'
                        }
                      >
                        {fmtNum(row.close, 2)}
                      </span>
                    ) : (
                      <StockLink code={row.code} className="text-fg">
                        {fmtNum(row.close, 2)}
                      </StockLink>
                    )}
                  </td>
                  <td className="whitespace-nowrap text-right">
                    {!allowCurrentResearch ? (
                      <span
                        aria-disabled="true"
                        data-research-blocked="true"
                        title={
                          replayMode
                            ? '历史回放：研究抽屉为当前口径，已禁用；请退出历史回放后使用'
                            : '最新完整交易日未确认：研究抽屉为当前最新口径，已阻断；请先重新确认最新交易日或明确离开复盘上下文'
                        }
                        className="inline-flex min-h-[22px] min-w-[22px] items-center justify-center border border-line px-1 text-[10px] text-fg-dim"
                      >
                        研
                      </span>
                    ) : (
                      <QuickResearch code={row.code} asOfDate={reviewDate} />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    )
  }

  const renderTrend = (compact: boolean) => {
    const env = envelopes.trend
    // D07 / F05：历史时点可得性未证实（本地日线/RPS 无 available_at），历史回放时不输出依赖结论。
    if (replayMode) {
      return (
        <div className="grid gap-1.5 p-2.5" data-trend-pit-blocked>
          <div className="rounded-sm border border-warn/40 bg-warn/5 px-2 py-2 text-[11px] leading-5 text-fg-muted">
            <div className="font-medium text-warn">
              历史回放：F05 历史时点可得性未证实，已隐藏趋势候选结论
            </div>
            <div>
              原因：本地日线与 RPS 历史表没有 available_at / 发布时刻字段，无法证明复盘日 D 当天已可见该数据；
              仅在跟随最新交易日的盘后模式展示趋势研究结果。
            </div>
            <div className="num text-fg-dim">
              复盘日 {reviewDate} · 日期校验与原有请求逻辑保持不变，本面板不输出任何候选结论。
            </div>
          </div>
        </div>
      )
    }
    const rows = env.payload?.rows ?? []
    const metaLine =
      env.status === 'success' || env.status === 'empty'
        ? `交易日 ${env.actual ?? '—'} · 返回 ${rows.length} 条（请求 limit=80）· 按现有算法顺序展示，未重新评分`
        : '等待/校验数据日期'
    const classCounts: { key: TrendClassFilter; label: string; count: number }[] = [
      { key: 'all', label: '全部', count: rows.length },
      { key: '技术特征符合', label: '技术特征符合', count: rows.filter((row) => row.state === '技术特征符合').length },
      { key: '条件未满足', label: '条件未满足', count: rows.filter((row) => row.state === '条件未满足').length },
      { key: '当前条件失效', label: '当前条件失效', count: rows.filter((row) => row.state === '当前条件失效').length },
      { key: '数据不足', label: '数据不足', count: rows.filter((row) => row.state === '数据不足').length },
    ]
    return (
      <div className="grid gap-1.5 p-2.5">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 rounded-sm border border-line-soft bg-ink-850/60 px-2 py-1 text-[10px] text-fg-dim">
          <span className="num text-fg-muted">{metaLine}</span>
          {!compact && replayMode && <span className="text-warn">历史回放：当前可用历史数据口径，不重评</span>}
          {!compact && !replayMode && !allowCurrentResearch && (
            <span className="text-warn">最新完整交易日未确认：研究抽屉/个股详情为当前最新口径，已阻断静默跳转</span>
          )}
        </div>
        {rows.length > 0 && (
          <div data-trend-class-filter className="flex flex-wrap items-center gap-1 text-[10px]">
            <span className="text-fg-dim">展示分类（仅过滤已返回行，不改顺序/不重评）</span>
            {classCounts.map((entry) => (
              <button
                key={entry.key}
                type="button"
                aria-pressed={trendClassFilter === entry.key}
                onClick={() => setTrendClassFilter(entry.key)}
                className={`border px-1.5 py-0.5 ${
                  trendClassFilter === entry.key
                    ? 'border-accent bg-accent/10 text-accent-ink'
                    : 'border-line bg-ink-900 text-fg-muted hover:text-fg'
                }`}
              >
                {entry.label} {entry.count}
              </button>
            ))}
          </div>
        )}
        {!compact && (
          <div className="text-[10px] leading-4 text-fg-dim">
            结果边界：同一 <span className="num">/api/research/trend</span> 接口，终端请求 limit=80（后端候选查询上限
            max(limit×8,400)=640），独立研究页请求 limit=120（候选上限 960）；两端命中数差异来自返回上限与候选查询上限，不是算法或阈值不同。
            候选数达到上限时只是截断值，不推断未返回股票；状态为既有算法输出（技术特征符合/条件未满足/当前条件失效/数据不足），研究假设不等于买入信号，D+1 结果仅作事后复盘。
          </div>
        )}
        {renderTrendRows(compact, compact ? 'max-h-[210px]' : 'max-h-[440px]')}
        <div className="text-[10px] leading-4 text-fg-dim">
          盘后研究候选，不构成买卖信号；
          {!allowCurrentResearch
            ? replayMode
              ? '历史回放禁用当前口径研究抽屉/详情静默跳转'
              : '最新交易日未确认：禁用当前口径研究抽屉/详情静默跳转；请先重新确认最新交易日，或在 K 线面板使用标注“明确离开当前复盘”的入口'
            : '点击代码联动 K 线，点击「研」打开现有研究抽屉'}
          。
        </div>
      </div>
    )
  }

  const renderRotation = (big: boolean) => {
    const env = envelopes.rotation
    const block = statusBlock(env, '板块轮动')
    if (block) return <div className="p-2">{block}</div>
    const rotation = env.payload
    if (env.status === 'empty' || !rotation || (rotation.columns ?? []).length === 0) {
      return (
        <div className="p-3 text-center text-[11px] text-fg-dim">
          {env.status === 'empty' || rotation ? `数据日 ${env.actual ?? '—'} · 板块轮动数据不可用` : '板块轮动数据不可用'}
        </div>
      )
    }
    const columns = rotation.columns ?? []
    if (!big) {
      const cols = columns.slice(0, 4)
      return (
        <div className="grid gap-1.5 p-2.5">
          <div className="num rounded-sm border border-line-soft bg-ink-850/60 px-2 py-1 text-[10px] text-fg-dim">
            指标 {rotation.metric_label} · {columns.length} 个交易日（从新到旧）· 数据最新列 {env.actual ?? '—'}
            <div className="mt-0.5 text-fg-dim">
              名次按「{rotation.metric_label}」降序，百分比为当日涨跌幅（含义不同）；成员快照日期本接口未返回，待核实。
            </div>
          </div>
          <div className="grid max-h-[210px] gap-1.5 overflow-y-auto">
            {cols.map((col, colIndex) => (
              <div key={col.trade_date} className="rounded-sm border border-line-soft bg-ink-850/70 p-1.5">
                <div className="mb-1 flex items-center gap-1.5">
                  <span aria-hidden className={`h-1.5 w-1.5 rounded-full ${colIndex === 0 ? 'bg-accent' : 'bg-fg-dim/50'}`} />
                  <span className="num text-[10px] font-medium text-fg-muted">{col.trade_date}</span>
                  {colIndex === 0 && <span className="rounded-sm bg-accent/15 px-1 text-[9px] text-accent-ink">最新</span>}
                </div>
                <div className="grid gap-0.5">
                  {(col.cells ?? []).slice(0, 4).map((cell) => (
                    <button
                      key={`${col.trade_date}-${cell.code}`}
                      type="button"
                      onClick={() => navigate(`/sectors?date=${encodeURIComponent(col.trade_date)}&code=${encodeURIComponent(cell.code)}`)}
                      title={`${cell.name} · ${col.trade_date} · ${rotation.metric_label} ${fmtNum(cell.value, 1)} · 涨跌 ${fmtPct(cell.pct_chg)}`}
                      className="num flex items-center gap-1 rounded-sm px-1 text-left text-[10px] hover:bg-ink-800 hover:text-accent-ink"
                    >
                      <span className="truncate text-fg">{cell.name}</span>
                      <span className={`ml-auto shrink-0 ${toneClass(cell.pct_chg)}`}>{fmtPct(cell.pct_chg)}</span>
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
          {columns.length > 4 && (
            <button
              type="button"
              onClick={() => setParam('workspace', 'sector')}
              className="w-full border border-line bg-ink-900 px-1 py-1 text-[10px] text-fg-muted hover:text-fg"
            >
              查看全部 {columns.length} 个交易日轮动矩阵
            </button>
          )}
          {env.detail && <div className="text-[10px] text-warn">{env.detail}</div>}
        </div>
      )
    }
    const maxRows = Math.min(8, ...columns.map((col) => (col.cells ?? []).length).concat(8))
    return (
      <div className="grid gap-1.5 p-2.5">
        <div className="grid gap-1 rounded-sm border border-line-soft bg-ink-850/65 px-2 py-1 text-[10px] text-fg-dim">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="num text-fg-muted">
              指标 {rotation.metric_label} · {columns.length} 个交易日（列顺序：从新到旧）· 每列按后端原排名顺序（{rotation.metric_label} 降序）
              {env.detail ? ` · ${env.detail}` : ''}
            </span>
            <span className="ml-auto inline-flex items-center gap-2">
              <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm" style={{ backgroundColor: withAlpha(CHART.up, 0.5) }} />涨</span>
              <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm" style={{ backgroundColor: withAlpha(CHART.down, 0.5) }} />跌</span>
              <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm" style={{ backgroundColor: withAlpha(CHART.fgMuted, 0.3) }} />中性</span>
            </span>
          </div>
          <div data-rotation-notes className="flex flex-wrap gap-x-3 gap-y-0.5 leading-4">
            <span>强度排名 ≠ 涨跌幅排名：名次按「{rotation.metric_label}」降序，单元格下方百分比是当日涨跌幅。</span>
            <span>行情与排名来源：SectorDaily（数据日 {env.actual ?? '—'}）；成员快照日期本接口不返回（待核实），缺失不按 0 计。</span>
          </div>
        </div>
        <div className="max-h-[560px] min-w-0 max-w-full overflow-auto overscroll-contain rounded-sm border border-line-soft">
          <table className="zfj-rotation-matrix w-full min-w-[720px] border-collapse text-[10.5px]">
            <thead className="sticky top-0 z-20 bg-ink-850">
              <tr>
                <th className="sticky left-0 z-30 w-9 border-b border-line bg-ink-850 px-1.5 py-1.5 text-left text-[10px] font-medium text-fg-dim">
                  #
                </th>
                {columns.map((col, colIndex) => (
                  <th
                    key={col.trade_date}
                    title={col.trade_date}
                    className="num min-w-[112px] border-b border-line bg-ink-850 px-2 py-1.5 text-left text-[10px] font-medium text-fg-muted"
                  >
                    <span className="inline-flex items-center gap-1.5">
                      {fmtShortDate(col.trade_date)}
                      {colIndex === 0 && (
                        <span className="rounded-sm bg-accent/15 px-1 text-[9px] font-normal text-accent-ink">最新</span>
                      )}
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Array.from({ length: maxRows }, (_, rowIndex) => (
                <tr key={rowIndex} className="border-t border-line-soft">
                  <td className="num sticky left-0 z-10 border-b border-line-soft bg-ink-900 px-1.5 py-1 text-[10px] text-fg-dim">
                    {rowIndex + 1}
                  </td>
                  {columns.map((col) => {
                    const cell = col.cells?.[rowIndex]
                    if (!cell) {
                      return (
                        <td key={col.trade_date} className="px-2 py-1 text-fg-dim">
                          —
                        </td>
                      )
                    }
                    const pct = cell.pct_chg
                    const tint =
                      pct == null
                        ? undefined
                        : pct > 0
                          ? withAlpha(CHART.up, 0.06 + Math.min(0.11, Math.abs(pct) / 45))
                          : pct < 0
                            ? withAlpha(CHART.down, 0.06 + Math.min(0.11, Math.abs(pct) / 45))
                            : withAlpha(CHART.fgMuted, 0.07)
                    return (
                      <td
                        key={col.trade_date}
                        className="zfj-rotation-cell max-w-[132px] px-2 py-1 align-top"
                        style={tint ? { backgroundColor: tint } : undefined}
                        title={`${cell.name} · ${col.trade_date} · ${rotation.metric_label} ${fmtNum(cell.value, 1)} · 涨跌 ${fmtPct(cell.pct_chg)}`}
                      >
                        <button
                          type="button"
                          onClick={() => navigate(`/sectors?date=${encodeURIComponent(col.trade_date)}&code=${encodeURIComponent(cell.code)}`)}
                          className="block max-w-full truncate text-left text-[11px] font-medium text-fg hover:text-accent-ink"
                        >
                          {cell.name}
                        </button>
                        <span className={`num mt-0.5 block text-[10px] ${toneClass(cell.pct_chg)}`}>{fmtPct(cell.pct_chg)}</span>
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    )
  }

  const poolStatusText = (env: Envelope<LimitPool>): string => {
    if (env.status === 'loading' || env.status === 'idle') return '载入中…'
    if (env.status === 'error') return `不可用：${env.error ?? '未知错误'}`
    if (env.status === 'mismatch') return `错日（返回 ${env.actual ?? '未知'}），已停止展示`
    if (env.status === 'empty') return `数据日 ${env.actual ?? '—'} · 0 只`
    return `数据日 ${env.actual ?? '—'} · ${(env.payload?.stocks ?? []).length} 只`
  }

  const renderRisk = () => {
    const broken = envelopes.riskBroken
    const down = envelopes.riskDown
    const brokenRows = (broken.status === 'success' || broken.status === 'empty' ? broken.payload?.stocks ?? [] : []).map((stock) => ({
      ...stock,
      pool: 'broken' as const,
    }))
    const downRows = (down.status === 'success' || down.status === 'empty' ? down.payload?.stocks ?? [] : []).map((stock) => ({
      ...stock,
      pool: 'down' as const,
    }))
    const downCodes = new Set(downRows.map((row) => row.code))
    const rows = [...brokenRows, ...downRows]
    const anyBlock = broken.status === 'loading' || down.status === 'loading' || broken.status === 'idle' || down.status === 'idle'
    return (
      <div className="grid gap-1 p-2">
        <div className="num flex flex-wrap gap-x-2 text-[10px] text-fg-dim">
          <span>炸板池：{poolStatusText(broken)}</span>
          <span>跌停池：{poolStatusText(down)}</span>
        </div>
        {(broken.status === 'error' || broken.status === 'mismatch') && (
          <div className="flex items-center gap-2 border border-danger/40 bg-ink-850 px-1.5 py-1 text-[10px] text-danger">
            <span>炸板池错日/不可用：{broken.detail ?? broken.error ?? '未知'}</span>
            <button type="button" onClick={retryAll} className="border border-line px-1 text-fg-muted hover:text-fg">
              重试
            </button>
          </div>
        )}
        {(down.status === 'error' || down.status === 'mismatch') && (
          <div className="flex items-center gap-2 border border-danger/40 bg-ink-850 px-1.5 py-1 text-[10px] text-danger">
            <span>跌停池错日/不可用：{down.detail ?? down.error ?? '未知'}</span>
            <button type="button" onClick={retryAll} className="border border-line px-1 text-fg-muted hover:text-fg">
              重试
            </button>
          </div>
        )}
        {anyBlock && rows.length === 0 ? (
          <div className="py-3 text-center text-[11px] text-fg-dim">正在载入风险池…</div>
        ) : rows.length === 0 ? (
          <div className="py-3 text-center text-[11px] text-fg-dim">该交易日无炸板 / 跌停池数据</div>
        ) : (
          <div className="max-h-[160px] overflow-y-auto">
            <table className="grid-table w-full text-[10px]">
              <thead className="sticky top-0 z-10 bg-ink-900">
                <tr>
                  <th>代码 / 名称</th>
                  <th>类别</th>
                  <th className="text-right">涨跌幅</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row, index) => (
                  <tr key={`${row.pool}-${row.code}-${index}`} data-risk-pool={row.pool}>
                    <td className="min-w-0">
                      <button
                        type="button"
                        onClick={() => selectStock(row.code)}
                        className="num text-left text-accent-ink hover:underline"
                      >
                        {row.code}
                      </button>
                      <span className="ml-1 text-fg-muted">{row.name ?? '—'}</span>
                    </td>
                    <td className="text-fg-dim">{downCodes.has(row.code) && row.pool === 'down' ? '跌停' : '炸板'}</td>
                    <td className={`num whitespace-nowrap text-right ${toneClass(row.pct_chg)}`}>{fmtPct(row.pct_chg)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="text-[10px] text-fg-dim">风险观察仅复用现有跌停 / 炸板池字段，未新增风险规则，不是投资建议。</div>
      </div>
    )
  }

  const renderNote = () => {
    const env = envelopes.note
    const block = statusBlock(env, '盘后研究笔记')
    if (block) return <div className="p-2">{block}</div>
    const note = env.payload
    if (env.status === 'empty' || !note) {
      return (
        <div className="grid gap-1 p-2 text-[11px]">
          <div className="py-2 text-center text-fg-dim">该交易日暂无复盘笔记</div>
          <div className="flex items-center gap-2 border-t border-line-soft pt-1 text-[10px]">
            <Link to={`/?date=${encodeURIComponent(reviewDate)}`} className="text-accent-ink hover:underline">
              前往该日完整复盘笔记
            </Link>
            <span className="num ml-auto text-fg-dim">{note?.updated_at ? `更新 ${note.updated_at}` : ''}</span>
          </div>
        </div>
      )
    }
    return (
      <div className="grid gap-1 p-2 text-[11px]">
        <dl className="grid max-h-[112px] grid-cols-[54px_minmax(0,1fr)] gap-x-1.5 gap-y-0.5 overflow-y-auto">
          <dt className="text-fg-dim">市场观点</dt>
          <dd className="min-w-0 whitespace-pre-wrap text-fg">{note.market_view?.trim() || '—'}</dd>
          <dt className="text-fg-dim">次日计划</dt>
          <dd className="min-w-0 whitespace-pre-wrap text-fg">{note.next_plan?.trim() || '—'}</dd>
          <dt className="text-fg-dim">观察点</dt>
          <dd className="min-w-0 whitespace-pre-wrap text-fg">{note.watch_points?.trim() || '—'}</dd>
          <dt className="text-fg-dim">今日主线</dt>
          <dd className="text-fg">{note.mainlines?.length ? note.mainlines.join('、') : '—'}</dd>
        </dl>
        <div className="flex items-center gap-2 border-t border-line-soft pt-1 text-[10px]">
          <Link to={`/?date=${encodeURIComponent(reviewDate)}`} className="text-accent-ink hover:underline">
            编辑完整复盘笔记（按该日期）
          </Link>
          <span className="num ml-auto truncate text-fg-dim">
            {note.updated_at ? `更新 ${note.updated_at}` : `数据日 ${env.actual ?? '—'}`}
          </span>
        </div>
      </div>
    )
  }

  const renderRpsTab = () => {
    if (!isConfirmedLatest) {
      const reason = replayMode
        ? `全市场 RPS 表接口仅提供最新快照，无历史日期参数；历史回放 ${reviewDate} 不展示该表以避免跨日混用。`
        : '全市场 RPS 快照日期未能与复盘日对齐（最新完整交易日未确认），不展示该表。'
      return (
        <div className="border border-line-soft bg-ink-850 px-2 py-2 text-[11px] text-fg-muted">
          {reason}
          {replayMode && (
            <button type="button" onClick={exitReplay} className="ml-2 border border-line px-1 text-fg-muted hover:text-fg">
              清除日期回到最新
            </button>
          )}
        </div>
      )
    }
    // 渲染期门禁：旧日期/旧重试代次/旧身份的 RPS 快照一律按 loading 处理，不显示旧值
    const rpsView = gateEnvelope(rpsEnv, scope, reviewDate)
    if (rpsView.status === 'loading' || rpsView.status === 'idle') {
      return <div className="py-3 text-center text-[11px] text-fg-dim">正在载入 {reviewDate} 全市场 RPS…</div>
    }
    if (rpsView.status === 'error') {
      return (
        <div className="flex flex-wrap items-center gap-2 border border-danger/40 bg-ink-850 px-2 py-1.5 text-[11px] text-danger">
          <span>全市场 RPS 不可用：{rpsView.error ?? '未知错误'}</span>
          <button type="button" onClick={retryAll} className="border border-line px-1.5 text-fg-muted hover:text-fg">
            重试
          </button>
        </div>
      )
    }
    if (rpsView.status === 'mismatch') {
      return (
        <div className="flex flex-wrap items-center gap-2 border border-danger/40 bg-ink-850 px-2 py-1.5 text-[11px] text-danger">
          <span>{rpsView.detail ?? `全市场 RPS 返回日期 ${rpsView.actual ?? '未知'} 与复盘日 ${reviewDate} 不一致`}</span>
          <button type="button" onClick={retryAll} className="border border-line px-1.5 text-fg-muted hover:text-fg">
            重试
          </button>
        </div>
      )
    }
    const board = rpsView.payload
    if (rpsView.status === 'empty' || !board || (board.rows ?? []).length === 0) {
      return <div className="py-3 text-center text-[11px] text-fg-dim">全市场 RPS 该交易日无数据</div>
    }
    return (
      <div className="max-h-[220px] overflow-auto">
        <table className="grid-table w-full min-w-[400px] text-[11px]">
          <thead className="sticky top-0 z-10 bg-ink-900">
            <tr>
              <th>代码 / 名称</th>
              <th>行业</th>
              <th className="text-right">RPS50</th>
              <th className="text-right">RPS120</th>
              <th className="text-right">RPS250</th>
              <th className="text-right">涨跌幅</th>
            </tr>
          </thead>
          <tbody>
            {(board.rows ?? []).map((row) => (
              <tr key={row.code}>
                <td className="min-w-0">
                  <button type="button" onClick={() => selectStock(row.code)} className="num text-accent-ink hover:underline">
                    {row.code}
                  </button>
                  <span className="ml-1 text-fg-muted">{row.name ?? '—'}</span>
                </td>
                <td className="truncate">{row.industry ?? '—'}</td>
                <td className="num whitespace-nowrap text-right">{fmtNum(row.rps50, 1)}</td>
                <td className="num whitespace-nowrap text-right">{fmtNum(row.rps120, 1)}</td>
                <td className="num whitespace-nowrap text-right">{fmtNum(row.rps250, 1)}</td>
                <td className={`num whitespace-nowrap text-right ${toneClass(row.pct_chg)}`}>{fmtPct(row.pct_chg)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="num mt-1 text-[10px] text-fg-dim">
          快照交易日 {rpsView.actual ?? '—'}（与复盘日一致）· 仅展示现有 RPS 榜返回
        </div>
      </div>
    )
  }

  const renderBottom = () => (
    <div className="grid gap-2 p-2.5">
      <div className="flex flex-wrap items-center gap-1.5 border-b border-line-soft pb-1.5 text-[10px]">
        {(
          [
            ['watchlist', '自选股'],
            ['trend', '研究结果'],
            ['all', '全市场 RPS'],
            ['history', '历史复盘列表'],
          ] as [BottomTab, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            aria-pressed={bottomTab === key}
            onClick={() => setBottomTab(key)}
            className={`border-b-2 px-2 py-1 transition-colors ${
              bottomTab === key
                ? 'border-accent bg-accent/10 font-medium text-accent-ink'
                : 'border-transparent text-fg-muted hover:bg-ink-850 hover:text-fg'
            }`}
          >
            {label}
          </button>
        ))}
        <span className="num ml-auto text-fg-dim">数据日 {reviewDate || '—'}</span>
      </div>
      {bottomTab === 'watchlist' && (
        <div className="grid gap-1">
          {(replayMode || !isConfirmedLatest) && (
            <div className="text-[10px] text-warn">
              {replayMode
                ? `历史回放：自选名单为当前名单，行情日期见各行；晚于复盘日 ${reviewDate} 或日期未知/未确认的行已用 — 遮蔽。`
                : '最新交易日未确认：自选快照日期无法与复盘日对齐，全部行情用 — 遮蔽。'}
            </div>
          )}
          {watchlistLoading ? (
            <div className="py-2 text-center text-[11px] text-fg-dim">正在载入自选股…</div>
          ) : watchlistError ? (
            <div className="flex flex-wrap items-center gap-2 border border-danger/40 bg-ink-850 px-2 py-1.5 text-[11px] text-danger">
              <span>自选股不可用：{watchlistError}</span>
              <button type="button" onClick={() => void watchlistValue.refresh()} className="border border-line px-1.5 text-fg-muted hover:text-fg">
                重试
              </button>
            </div>
          ) : watchViews.length === 0 ? (
            <div className="py-2 text-center text-[11px] text-fg-dim">自选股为空</div>
          ) : (
            <div className="max-h-[170px] overflow-auto rounded-sm border border-line-soft">
              <table className="grid-table w-full min-w-[420px] text-[11px]">
                <thead className="sticky top-0 z-10 bg-ink-900">
                  <tr>
                    <th>代码</th>
                    <th>名称</th>
                    <th className="text-right">最新价</th>
                    <th className="text-right">涨跌幅</th>
                    <th>快照日期</th>
                  </tr>
                </thead>
                <tbody>
                  {watchViews.map((row) => (
                    <tr key={row.code} data-watch-row={row.code}>
                      <td>
                        <button type="button" onClick={() => selectStock(row.code)} className="num text-accent-ink hover:underline">
                          {row.code}
                        </button>
                      </td>
                      <td className="truncate">{row.name ?? '—'}</td>
                      <td className="num whitespace-nowrap text-right" title={row.reason}>
                        {row.masked ? '—' : fmtNum(row.close, 2)}
                      </td>
                      <td className={`num whitespace-nowrap text-right ${row.masked ? 'text-fg-dim' : toneClass(row.pct_chg)}`}>
                        {row.masked ? '—' : fmtPct(row.pct_chg)}
                      </td>
                      <td className="num whitespace-nowrap text-[10px] text-fg-dim" title={row.reason}>
                        {row.tag}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
      {bottomTab === 'trend' &&
        (replayMode ? (
          <div
            data-bottom-trend-pit-blocked
            className="px-2 py-3 text-[11px] leading-5 text-fg-muted"
          >
            历史回放：F05 历史时点可得性未证实（本地行情/RPS 无 available_at 记录），已隐藏研究结果结论；
            复盘日 {reviewDate}。
          </div>
        ) : (
          renderTrendRows(false, 'max-h-[150px]')
        ))}
      {bottomTab === 'all' && renderRpsTab()}
      {bottomTab === 'history' && (
        <div className="grid gap-1">
          {datesState.status === 'error' ? (
            <div className="flex flex-wrap items-center gap-2 border border-danger/40 bg-ink-850 px-2 py-1.5 text-[11px] text-danger">
              <span>交易日列表不可用：{datesState.error ?? '未知错误'}</span>
              <button type="button" onClick={retryBootstrap} className="border border-line px-1.5 text-fg-muted hover:text-fg">
                重试
              </button>
            </div>
          ) : datesState.status === 'loading' ? (
            <div className="py-2 text-center text-[11px] text-fg-dim">正在载入交易日列表…</div>
          ) : (
            <>
              <div className="grid gap-2">
                <div
                  ref={historyLatestRef}
                  tabIndex={-1}
                  className="flex flex-wrap items-center gap-2 rounded-sm border border-line-soft bg-ink-850/70 px-2.5 py-2 outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                >
                  <div className="min-w-0">
                    <div className="text-[9px] uppercase tracking-[0.14em] text-fg-dim">SELECTED REVIEW DAY</div>
                    <div className="num text-[16px] font-semibold leading-5 text-fg">{rawDateParam || reviewDate}</div>
                  </div>
                  <span
                    data-history-mode={replayMode ? 'fixed' : 'latest'}
                    className="rounded-sm border border-accent/40 bg-accent/10 px-1.5 py-0.5 text-[10px] text-accent-ink"
                  >
                    {replayMode ? `固定日期回放 ${reviewDate}` : `跟随最新交易日 ${reviewDate}`}
                  </span>
                  <span className="num text-[10px] text-fg-dim">
                    可选 {datesState.list.length} 个交易日 · 新→旧 · 最新数据日{' '}
                    {datesState.list[datesState.list.length - 1] ?? '—'}
                  </span>
                  {rawDateParam && (
                    <button
                      type="button"
                      onClick={() => {
                        focusLatestAfterExitRef.current = true
                        setParam('date', '')
                      }}
                      className="ml-auto border border-line bg-ink-900 px-2 py-1 text-[10px] text-fg-muted hover:text-fg focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-accent"
                    >
                      回到最新交易日
                    </button>
                  )}
                </div>
                <div ref={historyListRef} className="grid max-h-[220px] gap-2 overflow-y-auto pr-0.5">
                  {groupDatesByMonth([...datesState.list].reverse()).map((group) => (
                    <div key={group.month} className="grid gap-1">
                      <div className="flex items-center gap-2 text-[10px] text-fg-dim">
                        <span className="num font-medium tracking-[0.08em] text-fg-muted">{group.month}</span>
                        <span className="h-px flex-1 bg-line-soft" />
                        <span className="num">{group.days.length} 日</span>
                      </div>
                      <div className="grid grid-cols-3 gap-1 sm:grid-cols-5 lg:grid-cols-6 2xl:grid-cols-8">
                        {group.days.map((day) => (
                          <button
                            key={day}
                            type="button"
                            data-history-day={day}
                            onClick={() => setParam('date', day)}
                            onKeyDown={(event) => {
                              const ordered = groupDatesByMonth([...datesState.list].reverse()).flatMap(
                                (entry) => entry.days,
                              )
                              const index = ordered.indexOf(day)
                              let next = -1
                              if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
                                next = Math.min(ordered.length - 1, index + 1)
                              } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
                                next = Math.max(0, index - 1)
                              } else if (event.key === 'Home') {
                                next = 0
                              } else if (event.key === 'End') {
                                next = ordered.length - 1
                              }
                              if (next >= 0 && next !== index) {
                                event.preventDefault()
                                historyListRef.current
                                  ?.querySelector<HTMLButtonElement>(`[data-history-day="${ordered[next]}"]`)
                                  ?.focus()
                              }
                            }}
                            aria-pressed={day === (rawDateParam || reviewDate)}
                            aria-label={day}
                            title={`${day}${
                              day === datesState.list[datesState.list.length - 1] ? ' · 最新数据日' : ''
                            }`}
                            className="zfj-date-chip truncate text-left"
                          >
                            {day}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
                <div className="text-[10px] leading-4 text-fg-dim">
                  交易日列表来自 /api/market/dates（升序返回，界面按新→旧）；选择日期后全终端按该日校验取数。键盘：方向键在日期间移动焦点，Home/End 到最新/最早，「回到最新交易日」后焦点回到摘要卡。
                  <span className="text-warn">
                    历史限制：固定复盘日只展示该日及之前可取得的数据；周/月为当前数据库聚合、复权锚定当前数据库，严格 point-in-time 未证明。
                  </span>
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  )

  const renderResolutionScreen = () => {
    const days = [...datesState.list].reverse()
    return (
      <div className="grid gap-2 border border-line bg-ink-900 p-3 text-[12px]">
        <div className="text-warn">
          {resolution.message ?? '正在确认复盘交易日…'}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {resolution.prevValidDate && (
            <button
              type="button"
              onClick={() => setParam('date', resolution.prevValidDate!)}
              className="border border-accent px-2 py-1 text-[11px] text-accent"
            >
              选择前一有效交易日 {resolution.prevValidDate}
            </button>
          )}
          {(datesState.status === 'error' || resolution.mode === 'unknown' || resolution.mode === 'unknown-date-list') && (
            <button type="button" onClick={retryBootstrap} className="border border-line px-2 py-1 text-[11px] text-fg-muted hover:text-fg">
              重试交易日列表/最新日期
            </button>
          )}
          {resolution.mode === 'booting' && <span className="text-[11px] text-fg-dim">数据状态确认中，未发起行情面板请求…</span>}
        </div>
        {days.length > 0 && (
          <div className="grid gap-1">
            <div className="text-[10px] text-fg-dim">可用交易日（新→旧，点击选择；不会自动替换所选日期）：</div>
            <div className="flex max-h-[180px] flex-wrap gap-1 overflow-y-auto">
              {days.slice(0, 80).map((day) => (
                <button
                  key={day}
                  type="button"
                  onClick={() => setParam('date', day)}
                  aria-pressed={day === rawDateParam}
                  className={`num border px-1.5 py-0.5 text-[10px] ${day === rawDateParam ? 'border-accent text-accent' : 'border-line text-fg-muted hover:text-fg'}`}
                >
                  {day}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    )
  }

  const activeWorkspace = WORKSPACES.find((item) => item.key === workspace) ?? WORKSPACES[0]
  const dateInputValue = isValidIsoDate(rawDateParam) ? rawDateParam : reviewDate || ''
  const unresolved = resolution.mode !== 'ready'
  const mismatchCount = (Object.values(envelopes) as Envelope<unknown>[]).filter((env) => env.status === 'mismatch').length
  const errorCount = (Object.values(envelopes) as Envelope<unknown>[]).filter((env) => env.status === 'error').length
  const riskMeta = `炸板 ${envelopes.riskBroken.status === 'success' || envelopes.riskBroken.status === 'empty' ? envelopes.riskBroken.actual ?? '—' : envelopes.riskBroken.status} · 跌停 ${envelopes.riskDown.status === 'success' || envelopes.riskDown.status === 'empty' ? envelopes.riskDown.actual ?? '—' : envelopes.riskDown.status}`

  const renderRightContext = () => {
    const ov = envelopes.overview.payload
    const br = envelopes.breadth.payload
    const trendRows = envelopes.trend.payload?.rows ?? []
    return (
      <section className="zfj-rail-card grid gap-1.5 p-2.5" aria-label="研究上下文">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[10px] font-semibold tracking-[0.12em] text-fg-muted">研究上下文</span>
          <span className="num text-[9px] tracking-[0.08em] text-fg-dim">RESEARCH CONTEXT</span>
        </div>
        <dl className="grid grid-cols-[68px_minmax(0,1fr)] gap-x-2 gap-y-1 text-[10px]">
          <dt className="text-fg-dim">工作区</dt>
          <dd className="truncate text-fg">{activeWorkspace.label}</dd>
          <dt className="text-fg-dim">复盘交易日</dt>
          <dd className="num text-fg">{reviewDate || '—'}</dd>
          <dt className="text-fg-dim">数据口径</dt>
          <dd className="truncate text-fg-muted">
            {replayMode ? '历史回放（当前可用历史数据）' : isConfirmedLatest ? '已确认最新收盘交易日' : '最新交易日未确认'}
          </dd>
          <dt className="text-fg-dim">当前标的</dt>
          <dd className="num truncate text-fg">
            {selectedCode}
            {stockName !== selectedCode && <span className="ml-1 font-sans text-fg-muted">{stockName}</span>}
          </dd>
          <dt className="text-fg-dim">涨跌家数</dt>
          <dd className="num truncate text-fg">{br ? `${fmtInt(br.up)} / ${fmtInt(br.down)}` : '—'}</dd>
          <dt className="text-fg-dim">涨停 / 跌停</dt>
          <dd className="num truncate text-fg">
            {ov?.sentiment ? `${fmtInt(ov.sentiment.limit_up_count)} / ${fmtInt(ov.sentiment.limit_down_count)}` : '—'}
          </dd>
          <dt className="text-fg-dim">趋势候选</dt>
          <dd className="num truncate text-fg">
            {envelopes.trend.status === 'success' || envelopes.trend.status === 'empty' ? `${trendRows.length} 条` : '—'}
          </dd>
        </dl>
        <div className="border-t border-line-soft pt-1.5 text-[10px] leading-4 text-fg-dim">
          盘后收盘历史数据 · 只读研究；数值均来自既有接口并受当前复盘日校验约束。
        </div>
      </section>
    )
  }

  const center = unresolved ? (
    renderResolutionScreen()
  ) : (
    <>
      {/* W1 总览：市场状态 → 板块轮动 → 趋势候选 → 个股研究（K线/热力图）→ 研究表格 */}
      {workspace === 'overview' && (
        <>
          <div className="grid gap-2 xl:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
            {renderPanel('overview', renderOverview(), metaOf(envelopes.overview))}
            {renderPanel('breadth', renderBreadth(), metaOf(envelopes.breadth))}
          </div>
          <div className="grid gap-2 xl:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
            {renderPanel('rotation', renderRotation(false), metaOf(envelopes.rotation))}
            {renderPanel('trend', renderTrend(true), metaOf(envelopes.trend))}
          </div>
          <div className="grid gap-2 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
            {renderKlinePanel(false)}
            {renderPanel('heatmap', renderHeatmap(false), metaOf(envelopes.ranking))}
          </div>
          {renderPanel('bottom', renderBottom(), `数据日 ${reviewDate}`)}
        </>
      )}
      {/* W2 热力图：热力图主视觉 + 市场状态上下文 + K线/研究表格 */}
      {workspace === 'heatmap' && (
        <>
          <div className="grid gap-2 xl:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
            {renderPanel('overview', renderOverview(), metaOf(envelopes.overview))}
            {renderPanel('breadth', renderBreadth(), metaOf(envelopes.breadth))}
          </div>
          {renderPanel('heatmap', renderHeatmap(true), metaOf(envelopes.ranking))}
          <div className="grid gap-2 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
            {renderKlinePanel(false)}
            {renderPanel('bottom', renderBottom(), `数据日 ${reviewDate}`)}
          </div>
        </>
      )}
      {/* W3 K线研究：K线与成交量为主内容，工具条统一分组，辅助模块下置 */}
      {workspace === 'kline' && (
        <>
          {renderKlinePanel(true)}
          <div className="grid gap-2 xl:grid-cols-2">
            {renderPanel('overview', renderOverview(), metaOf(envelopes.overview))}
            {renderPanel('breadth', renderBreadth(), metaOf(envelopes.breadth))}
          </div>
          <div className="grid gap-2 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
            {renderPanel('heatmap', renderHeatmap(false), metaOf(envelopes.ranking))}
            {renderPanel('bottom', renderBottom(), `数据日 ${reviewDate}`)}
          </div>
        </>
      )}
      {/* W4 趋势候选：候选表格为主视觉，右侧仅保留辅助研究信息 */}
      {workspace === 'trend' && (
        <>
          {renderPanel('trend', renderTrend(false), metaOf(envelopes.trend))}
          <div className="grid gap-2 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            {renderPanel('overview', renderOverview(), metaOf(envelopes.overview))}
            {renderKlinePanel(false)}
          </div>
          {renderPanel('bottom', renderBottom(), `数据日 ${reviewDate}`)}
        </>
      )}
      {/* W5 板块轮动：轮动矩阵 + 全量热力图为主研究区域 */}
      {workspace === 'sector' && (
        <>
          {renderPanel('rotation', renderRotation(true), metaOf(envelopes.rotation))}
          {renderPanel('heatmap', renderHeatmap(true), metaOf(envelopes.ranking))}
          <div className="grid gap-2 xl:grid-cols-2">
            {renderPanel('overview', renderOverview(), metaOf(envelopes.overview))}
            {renderPanel('breadth', renderBreadth(), metaOf(envelopes.breadth))}
          </div>
          <div className="grid gap-2 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            {renderKlinePanel(false)}
            {renderPanel('bottom', renderBottom(), `数据日 ${reviewDate}`)}
          </div>
        </>
      )}
      {/* W6 历史回放：交易日导航优先，全模块共享同一复盘日上下文 */}
      {workspace === 'history' && (
        <>
          {renderPanel('bottom', renderBottom(), `数据日 ${reviewDate}`, '', '历史交易日导航')}
          <div className="grid gap-2 xl:grid-cols-2">
            {renderPanel('overview', renderOverview(), metaOf(envelopes.overview))}
            {renderPanel('breadth', renderBreadth(), metaOf(envelopes.breadth))}
          </div>
          <div className="grid gap-2 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            {renderPanel('heatmap', renderHeatmap(false), metaOf(envelopes.ranking))}
            {renderKlinePanel(false)}
          </div>
        </>
      )}
    </>
  )

  const right = unresolved ? null : (
    <>
      {renderRightContext()}
      {workspace === 'overview' && (
        <>
          {renderPanel('risk', renderRisk(), riskMeta)}
          {renderPanel('note', renderNote(), metaOf(envelopes.note))}
        </>
      )}
      {workspace === 'heatmap' && (
        <>
          {renderPanel('trend', renderTrend(true), metaOf(envelopes.trend))}
          {renderPanel('rotation', renderRotation(false), metaOf(envelopes.rotation))}
          {renderPanel('risk', renderRisk(), riskMeta)}
          {renderPanel('note', renderNote(), metaOf(envelopes.note))}
        </>
      )}
      {workspace === 'kline' && (
        <>
          {renderPanel('trend', renderTrend(true), metaOf(envelopes.trend))}
          {renderPanel('rotation', renderRotation(false), metaOf(envelopes.rotation))}
          {renderPanel('risk', renderRisk(), riskMeta)}
          {renderPanel('note', renderNote(), metaOf(envelopes.note))}
        </>
      )}
      {workspace === 'trend' && (
        <>
          {renderPanel('rotation', renderRotation(false), metaOf(envelopes.rotation))}
          {renderPanel('risk', renderRisk(), riskMeta)}
          {renderPanel('note', renderNote(), metaOf(envelopes.note))}
        </>
      )}
      {workspace === 'sector' && (
        <>
          {renderPanel('trend', renderTrend(true), metaOf(envelopes.trend))}
          {renderPanel('risk', renderRisk(), riskMeta)}
          {renderPanel('note', renderNote(), metaOf(envelopes.note))}
        </>
      )}
      {workspace === 'history' && (
        <>
          {renderPanel('trend', renderTrend(true), metaOf(envelopes.trend))}
          {renderPanel('rotation', renderRotation(false), metaOf(envelopes.rotation))}
          {renderPanel('risk', renderRisk(), riskMeta)}
          {renderPanel('note', renderNote(), metaOf(envelopes.note))}
        </>
      )}
    </>
  )

  return (
    <div className="min-h-screen bg-ink-950 text-fg" data-terminal="r5" data-density={layout.density} data-workspace={workspace}>
      <header className="sticky top-0 z-30 flex h-12 items-center gap-2.5 border-b border-line bg-ink-900 px-3">
        <div className="flex min-w-0 shrink-0 items-center gap-2">
          <span
            aria-hidden
            className="flex h-7 w-7 shrink-0 items-center justify-center rounded-sm border border-accent/45 bg-accent/10"
          >
            <svg viewBox="0 0 20 20" width="16" height="16" fill="none" aria-hidden>
              <path d="M3 15.5V9.5M7 15.5V5.5M11 15.5V8M15 15.5V3.5" stroke="var(--color-accent)" strokeWidth="1.8" strokeLinecap="round" />
              <path d="M3 12.5L7 8.5L11 10.5L15 6.5" stroke="var(--color-accent-2)" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </span>
          <div className="min-w-0 leading-tight">
            <div className="flex items-baseline gap-2">
              <span className="truncate text-[14px] font-semibold tracking-[0.08em] text-fg">致富经</span>
              <span className="num hidden text-[9px] tracking-[0.2em] text-fg-dim sm:inline">ZHIFUJING</span>
            </div>
            <div className="hidden truncate text-[10px] text-fg-muted sm:block">Premium Institutional Research · 盘后研究终端</div>
          </div>
        </div>
        <span className="hidden h-5 w-px shrink-0 bg-line md:block" />
        <div className="hidden min-w-0 flex-col leading-tight lg:flex">
          <span className="truncate text-[11px] font-medium text-fg">工作区：{activeWorkspace.label}</span>
          <span className="truncate text-[10px] text-fg-dim" title={activeWorkspace.hint}>
            {activeWorkspace.hint}
          </span>
        </div>
        <div className="ml-auto flex shrink-0 items-center gap-1.5">
          <label className="flex items-center gap-1.5 rounded-sm border border-line bg-ink-850/70 px-1.5 py-0.5 text-[10px] text-fg-dim">
            <span className="hidden lg:inline">复盘交易日</span>
            <input
              type="date"
              aria-label="复盘交易日"
              value={dateInputValue}
              onChange={(event) => setParam('date', event.target.value)}
              className="num h-6 w-[112px] border-0 bg-transparent px-0 text-[11px] text-fg outline-none"
            />
          </label>
          {rawDateParam && (
            <button
              type="button"
              onClick={() => setParam('date', '')}
              className="hidden border border-line bg-ink-900 px-1.5 py-0.5 text-[10px] text-fg-muted hover:text-fg sm:inline"
            >
              最新
            </button>
          )}
          <span className="hidden shrink-0 items-center gap-1 rounded-sm border border-line bg-ink-850/70 px-1.5 py-1 text-[10px] text-fg-muted lg:flex">
            <span className="inline-block h-1.5 w-1.5 rounded-full bg-ok" />
            盘后收盘数据 · 只读
          </span>
          <span className="num hidden shrink-0 text-[10px] text-fg-dim 2xl:inline">
            数据截至 {reviewDate || '—'} · 页面加载 {loadedAt || '—'}
          </span>
          <button
            type="button"
            onClick={toggle}
            aria-label={theme === 'dark' ? '切换到浅色模式' : '切换到深色模式'}
            title={theme === 'dark' ? '切换到浅色模式' : '切换到深色模式'}
            className="shrink-0 border border-line bg-ink-900 px-1.5 py-1 text-[10px] text-fg-muted hover:text-fg"
          >
            {theme === 'dark' ? '浅色' : '深色'}
          </button>
          <Link to="/account" className="hidden shrink-0 text-[10px] text-fg-muted hover:text-fg sm:inline">
            {me?.username ?? '账号'}
          </Link>
          <button type="button" onClick={() => void logout()} className="hidden shrink-0 text-[10px] text-fg-dim hover:text-fg md:inline">
            退出
          </button>
        </div>
      </header>

      <div className="flex min-h-[calc(100vh-48px)] min-w-0">
        <aside
          className={`zfj-sidebar shrink-0 border-r border-line bg-ink-900 transition-[width] ${layout.leftCollapsed ? 'w-10' : 'w-[196px]'}`}
          aria-label="左侧研究与导航栏"
        >
          <div className="flex h-8 items-center justify-between border-b border-line-soft px-2.5">
            {!layout.leftCollapsed && <span className="text-[10px] font-semibold tracking-[0.12em] text-fg-muted">模块导航</span>}
            <button
              type="button"
              aria-label={layout.leftCollapsed ? '展开左侧栏' : '折叠左侧栏'}
              onClick={() => setLayout((prev) => ({ ...prev, leftCollapsed: !prev.leftCollapsed }))}
              className="ml-auto flex h-5 w-5 items-center justify-center border border-line text-[10px] text-fg-muted"
            >
              {layout.leftCollapsed ? '»' : '«'}
            </button>
          </div>
          {!layout.leftCollapsed && (
            <div className="grid gap-2.5 p-2 text-[11px]">
              <nav className="grid gap-0.5" aria-label="主要模块">
                {LEFT_NAV.map((item) => (
                  <Link key={item.to} to={item.to} className="zfj-sidebar-link truncate">
                    {item.label}
                  </Link>
                ))}
              </nav>
              <div className="border-t border-line-soft pt-2">
                <div className="mb-1 flex items-center justify-between px-1 text-[10px] tracking-[0.08em] text-fg-dim">
                  <span>自选 / 观察列表</span>
                  <span className="num">{watchlistRows.length}</span>
                </div>
                <div className="grid gap-0.5">
                  {watchViews.slice(0, 8).map((row) => (
                    <button
                      key={row.code}
                      type="button"
                      onClick={() => selectStock(row.code)}
                      title={row.reason}
                      className={`num flex items-center gap-1 rounded-sm px-1.5 py-1 text-left text-[10px] ${row.code === selectedCode ? 'bg-accent/10 text-accent-ink' : 'text-fg-muted hover:bg-ink-850'}`}
                    >
                      <span>{row.code}</span>
                      <span className="truncate text-fg-dim">{row.name ?? ''}</span>
                      <span className={`ml-auto ${row.masked ? 'text-fg-dim' : toneClass(row.pct_chg)}`}>
                        {row.masked ? '—' : fmtPct(row.pct_chg)}
                      </span>
                    </button>
                  ))}
                  {watchlistRows.length === 0 && <span className="px-1 text-[10px] text-fg-dim">暂无自选</span>}
                </div>
              </div>
              <div className="border-t border-line-soft pt-2">
                <div className="mb-1 px-1 text-[10px] tracking-[0.08em] text-fg-dim">最近查看</div>
                <div className="grid gap-0.5">
                  {recent.map((code) => (
                    <button
                      key={code}
                      type="button"
                      onClick={() => selectStock(code)}
                      className="num rounded-sm px-1.5 py-1 text-left text-[10px] text-fg-muted hover:bg-ink-850 hover:text-fg"
                    >
                      {code}
                    </button>
                  ))}
                  {recent.length === 0 && <span className="px-1 text-[10px] text-fg-dim">从候选或自选选择研究对象</span>}
                </div>
              </div>
              <div className="border-t border-line-soft pt-2">
                <div className="mb-1 px-1 text-[10px] tracking-[0.08em] text-fg-dim">最近复盘日</div>
                <div className="grid gap-0.5">
                  {[...datesState.list].reverse().slice(0, 5).map((day) => (
                    <button
                      key={day}
                      type="button"
                      onClick={() => setParam('date', day)}
                      className={`num rounded-sm px-1.5 py-1 text-left text-[10px] ${day === (rawDateParam || reviewDate) ? 'bg-accent/10 text-accent-ink' : 'text-fg-muted hover:bg-ink-850'}`}
                    >
                      {day}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}
        </aside>

        <main className="min-w-0 flex-1 p-2">
          <div className="zfj-workspace-bar mb-2 flex flex-wrap items-center gap-2 rounded-md border border-line bg-ink-900 px-2.5 py-2">
            <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="研究工作区">
              {WORKSPACES.map((item, index) => (
                <button
                  key={item.key}
                  type="button"
                  data-ws-index={String(index + 1).padStart(2, '0')}
                  aria-pressed={workspace === item.key}
                  title={item.hint}
                  onClick={() => setParam('workspace', item.key === 'overview' ? '' : item.key)}
                  className="zfj-ws-tab"
                >
                  {item.label}
                </button>
              ))}
            </div>
            <div className="relative ml-auto flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                aria-pressed={layout.rightCollapsed}
                onClick={() => setLayout((prev) => ({ ...prev, rightCollapsed: !prev.rightCollapsed }))}
                className="border border-line bg-ink-900 px-2 py-1 text-[10px] text-fg-muted hover:text-fg"
              >
                {layout.rightCollapsed ? '展开辅助栏' : '收起辅助栏'}
              </button>
              <button
                type="button"
                aria-haspopup="menu"
                aria-expanded={layoutOpen}
                onClick={() => setLayoutOpen((value) => !value)}
                className="border border-line bg-ink-900 px-2 py-1 text-[10px] text-fg-muted hover:text-fg"
              >
                面板布局 ▾
              </button>
              {layoutOpen && (
                <div role="menu" className="absolute right-0 top-full z-40 mt-1 w-[196px] border border-line bg-ink-900 p-2 shadow-pop">
                  <div className="mb-1 text-[10px] text-fg-dim">显示 / 隐藏面板</div>
                  <div className="grid gap-1">
                    {PANELS.map((panel) => (
                      <label key={panel.id} className="flex items-center gap-1.5 text-[10px] text-fg-muted">
                        <input
                          type="checkbox"
                          checked={!layout.hidden.includes(panel.id)}
                          onChange={() => toggleHidden(panel.id)}
                        />
                        <span>{panel.label}</span>
                      </label>
                    ))}
                  </div>
                  <label className="mt-2 flex items-center gap-1.5 text-[10px] text-fg-muted">
                    密度
                    <select
                      aria-label="布局密度"
                      value={layout.density}
                      onChange={(event) => setLayout((prev) => ({ ...prev, density: event.target.value === 'standard' ? 'standard' : 'compact' }))}
                      className="h-5 border border-line bg-ink-850 px-1 text-[10px] text-fg"
                    >
                      <option value="compact">紧凑</option>
                      <option value="standard">标准</option>
                    </select>
                  </label>
                  <button
                    type="button"
                    onClick={restoreLayout}
                    className="mt-2 w-full border border-line px-2 py-1 text-[10px] text-fg-muted hover:text-fg"
                  >
                    恢复默认布局
                  </button>
                </div>
              )}
            </div>
            <Link to="/" className="border border-line bg-ink-900 px-1.5 py-0.5 text-[10px] text-fg-muted hover:text-fg">
              经典复盘页
            </Link>
          </div>

          <div className="zfj-context-strip mb-2 flex flex-wrap items-center gap-x-2.5 gap-y-1 rounded-md border border-line bg-ink-900 px-2.5 py-1.5 text-[10px] text-fg-dim">
            <span className="num rounded-sm border border-line-soft bg-ink-850/70 px-1.5 py-0.5 text-fg">
              复盘交易日 {reviewDate || '—'}
            </span>
            <span className="text-fg-muted">盘后收盘历史数据 · 只读研究</span>
            <span className="hidden items-center gap-1 md:inline-flex">
              <span className="h-1.5 w-1.5 rounded-full bg-accent-2" />
              {activeWorkspace.label}
            </span>
            {resolution.mode === 'ready' && !resolution.latestConfirmed && resolution.message && (
              <span className="text-warn">{resolution.message}</span>
            )}
            {replayMode && (
              <span className="num text-warn">
                历史回放 {reviewDate}：仅展示所选交易日及之前的可用数据；历史回放使用当前可用历史数据，不等同于当时真实可见信息
              </span>
            )}
            {mismatchCount > 0 && (
              <span className="text-danger">部分面板响应日期与复盘日不一致（{mismatchCount}），已逐面板停止展示</span>
            )}
            {errorCount > 0 && <span className="text-danger">部分面板数据不可用（{errorCount}）</span>}
            {(errorCount > 0 || mismatchCount > 0) && (
              <button type="button" onClick={retryAll} className="border border-line bg-ink-900 px-1.5 py-0.5 text-fg-muted hover:text-fg">
                重试全部面板
              </button>
            )}
          </div>

          <div
            className={`grid min-w-0 gap-2 ${
              layout.rightCollapsed ? '' : 'xl:grid-cols-[minmax(0,1fr)_304px] 2xl:grid-cols-[minmax(0,1fr)_332px]'
            }`}
          >
            <div className="grid min-w-0 content-start gap-2">{center}</div>
            {!layout.rightCollapsed && (
              <aside aria-label="辅助研究栏" className="grid min-w-0 content-start gap-2">
                {right}
              </aside>
            )}
          </div>
        </main>
      </div>
    </div>
  )
}

function Metric({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="min-w-0 rounded-sm border border-line-soft bg-ink-850 px-2 py-1.5">
      <div className="truncate text-[10px] leading-3 text-fg-dim">{label}</div>
      <div className="num mt-0.5 truncate text-[13.5px] font-medium leading-4 text-fg">{value}</div>
      {hint && <div className="truncate text-[9px] leading-3 text-fg-dim">{hint}</div>}
    </div>
  )
}