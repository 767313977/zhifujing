import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { StrictMode, useLayoutEffect, useState } from 'react'
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'
import type {
  AdvanceDecline,
  LimitPool,
  MarketOverview,
  ResearchTrendOut,
  ReviewNote,
  RpsBoard,
  SectorRanking,
  SectorRotation,
  StockDailyRow,
  WatchlistRow,
} from '../../api/types'
import { ThemeContext } from '../../lib/themeContext'

const mocks = vi.hoisted(() => ({
  dates: vi.fn(),
  overview: vi.fn(),
  advanceDecline: vi.fn(),
  sectorRanking: vi.fn(),
  sectorRotation: vi.fn(),
  limitPool: vi.fn(),
  note: vi.fn(),
  rpsBoard: vi.fn(),
  stockDaily: vi.fn(),
  syncStock: vi.fn(),
  trend: vi.fn(),
  refreshWatchlist: vi.fn(),
  openStockResearch: vi.fn(),
  closeStockResearch: vi.fn(),
  researchOpen: false,
  currentMe: { id: 1, username: '审核员' } as { id: number; username: string },
  watchRows: [] as unknown[],
  watchLoading: false,
  watchError: null as string | null,
}))

vi.mock('../../api/client', () => {
  class ApiError extends Error {
    status: number
    constructor(message: string, status: number) {
      super(message)
      this.status = status
    }
  }
  return {
    ApiError,
    api: {
      dates: mocks.dates,
      overview: mocks.overview,
      advanceDecline: mocks.advanceDecline,
      sectorRanking: mocks.sectorRanking,
      sectorRotation: mocks.sectorRotation,
      limitPool: mocks.limitPool,
      note: mocks.note,
      rpsBoard: mocks.rpsBoard,
      stockDaily: mocks.stockDaily,
      syncStock: mocks.syncStock,
    },
    researchApi: { trend: mocks.trend },
  }
})

vi.mock('../../components/KLineChart', () => ({
  default: ({ bars, height }: { bars: { date: string; close?: number | null; volume?: number | null }[]; height?: number }) => (
    <div
      data-testid="kline-chart"
      data-height={height}
      data-dates={bars.map((bar) => bar.date).join(',')}
      data-closes={bars.map((bar) => bar.close ?? '').join(',')}
      data-volumes={bars.map((bar) => bar.volume ?? '').join(',')}
    >
      {bars.length} bars {bars[0]?.date}..{bars[bars.length - 1]?.date}
    </div>
  ),
}))

vi.mock('../../lib/authContext', () => ({
  useAuth: () => ({ me: mocks.currentMe, logout: vi.fn() }),
}))

vi.mock('../../lib/watchlistContext', () => ({
  useWatchlist: () => ({
    isWatched: () => false,
    rows: mocks.watchRows,
    loading: mocks.watchLoading,
    error: mocks.watchError,
    refresh: mocks.refreshWatchlist,
  }),
}))

vi.mock('../../lib/stockResearchContext', () => ({
  useStockResearch: () => ({
    openStockResearch: mocks.openStockResearch,
    closeStockResearch: mocks.closeStockResearch,
    open: mocks.researchOpen,
    sourcePage: '/terminal',
  }),
}))

import { resetReadonlyKlineCache } from '../../lib/klinePeriod'
import AfterMarketTerminal from '../AfterMarketTerminal'

const D0 = '2026-11-03'
const D1 = '2026-11-04'
const LATEST = '2026-11-05'
const DATES = [D0, D1, LATEST]

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function dailyRow(trade_date: string, volume = 1000): StockDailyRow {
  return {
    trade_date,
    open: 10,
    high: 10.6,
    low: 9.9,
    close: 10.4,
    pct_chg: 1.2,
    volume,
    amount: volume * 10,
    turnover: 1.5,
    is_limit_up: false,
    is_limit_down: false,
  }
}

function indexValue(date: string): number {
  if (date === D0) return 3100.25
  if (date === D1) return 3150.5
  return 3200.5
}

function overviewPayload(tradeDate: string): MarketOverview {
  return {
    trade_date: tradeDate,
    indexes: [
      {
        code: '000001',
        name: `合成指数-${tradeDate}`,
        close: indexValue(tradeDate),
        pct_chg: tradeDate === D0 ? 0.3 : 0.8,
        amount: 4.2e11,
        up_count: 3000,
        down_count: 2000,
        ma5: 3180,
        ma20: 3150,
        above_ma5: true,
        above_ma20: true,
        vol_ratio: 1.05,
        vol_price: '平量上涨',
      },
    ],
    sentiment: {
      trade_date: tradeDate,
      limit_up_count: tradeDate === D0 ? 30 : 52,
      limit_down_count: 4,
      broken_count: 10,
      seal_rate: 83.9,
      broken_rate: 16.1,
      max_consecutive: 5,
      up_count: tradeDate === D0 ? 2500 : 3100,
      down_count: tradeDate === D0 ? 2400 : 1900,
      up5_count: 120,
      down5_count: 20,
      total_amount: 1.05e12,
      yesterday_limit_today_avg: 2.1,
    },
    divergence: { level: 'aligned', title: `合成结构提示-${tradeDate}`, detail: '合成说明' },
    turnover: null,
    fear_greed: null,
  }
}

function advancePayload(tradeDate: string): AdvanceDecline {
  return {
    trade_date: tradeDate,
    total: 100,
    up: tradeDate === D0 ? 40 : tradeDate === D1 ? 45 : 60,
    flat: 10,
    down: tradeDate === D0 ? 50 : tradeDate === D1 ? 45 : 30,
    avg_pct: tradeDate === D0 ? -0.4 : 1.2,
    median_pct: 0.5,
    buckets: [
      { label: '涨>5%', lower: 5, upper: null, count: tradeDate === D0 ? 4 : 10 },
      { label: '涨0~5%', lower: 0, upper: 5, count: 36 },
      { label: '跌0~5%', lower: -5, upper: 0, count: 50 },
    ],
  }
}

const rankingPct: Record<string, number> = { [D0]: 3.5, [D1]: 2.5, [LATEST]: 1.5 }

function rankingPayload(tradeDate: string): SectorRanking {
  const pct = rankingPct[tradeDate] ?? 1.5
  return {
    trade_date: tradeDate,
    taxonomy: 'kph_selected',
    total: 4,
    missing: 1,
    estimated: 0,
    boards: [
      {
        code: 'BK001',
        name: '合成半导体',
        taxonomy: 'kph_selected',
        strength: 88,
        pct_chg: pct,
        pct_chg_5d: 5,
        amount: 1.2e9,
        net_inflow: null,
        up_count: 10,
        down_count: 2,
        member_count: 12,
        leader_name: null,
        leader_pct_chg: null,
        limit_up_count: 2,
      },
      {
        code: 'BK002',
        name: '合成医药',
        taxonomy: 'kph_selected',
        strength: 40,
        pct_chg: -1.2,
        pct_chg_5d: -2,
        amount: 8e8,
        net_inflow: null,
        up_count: 3,
        down_count: 9,
        member_count: 12,
        leader_name: null,
        leader_pct_chg: null,
        limit_up_count: 0,
      },
      {
        code: 'BK003',
        name: '合成银行',
        taxonomy: 'kph_selected',
        strength: 55,
        pct_chg: 0,
        pct_chg_5d: 1,
        amount: 5e9,
        net_inflow: null,
        up_count: 8,
        down_count: 4,
        member_count: 12,
        leader_name: null,
        leader_pct_chg: null,
        limit_up_count: 0,
      },
      {
        code: 'BK004',
        name: '合成缺失板块',
        taxonomy: 'kph_selected',
        strength: null,
        pct_chg: null,
        pct_chg_5d: null,
        amount: null,
        net_inflow: null,
        up_count: null,
        down_count: null,
        member_count: null,
        leader_name: null,
        leader_pct_chg: null,
        limit_up_count: null,
      },
    ],
  }
}

function rotationPayload(tradeDate: string): SectorRotation {
  const cols = DATES.filter((day) => day <= tradeDate)
    .reverse()
    .map((day, index) => ({
      trade_date: day,
      cells: [
        { code: 'BK001', name: `合成半导体-${day}`, value: 88 - index, pct_chg: rankingPct[day] ?? 1.5 },
        { code: 'BK003', name: `合成银行-${day}`, value: 55 - index, pct_chg: 0 },
      ],
    }))
  return {
    taxonomy: 'kph_selected',
    metric: 'strength',
    metric_label: '板块强度',
    top: 8,
    columns: cols,
  }
}

function poolPayload(poolType: 'broken' | 'down', tradeDate: string): LimitPool {
  return {
    trade_date: tradeDate,
    pool_type: poolType,
    total: 1,
    ladder: null,
    stocks: [
      {
        code: poolType === 'broken' ? '600111' : '600222',
        name: `${poolType === 'broken' ? '合成炸板' : '合成跌停'}-${tradeDate}`,
        pct_chg: poolType === 'broken' ? 5.2 : -10,
        price: 10,
        amount: 1e8,
        float_mv: 1e10,
        total_mv: 1.2e10,
        turnover: 8,
        seal_amount: null,
        first_seal_time: null,
        last_seal_time: null,
        open_times: null,
        consecutive: null,
        industry: null,
        board: null,
        reason: null,
        board_days: null,
        board_count: null,
      },
    ],
  }
}

function notePayload(tradeDate: string): ReviewNote {
  return {
    trade_date: tradeDate,
    market_view: `合成市场观点-${tradeDate}`,
    next_plan: '合成次日计划',
    mainlines: ['合成主线'],
    mistake_tags: [],
    good_tags: [],
    watch_points: '合成观察点',
    plan_ids: [],
    updated_at: `${tradeDate}T20:00:00`,
  }
}

function rpsPayload(tradeDate = LATEST): RpsBoard {
  return {
    trade_date: tradeDate,
    rows: [
      {
        code: '600000',
        name: '合成银行',
        close: 10.5,
        pct_chg: 1.2,
        ret50: 10,
        ret120: 20,
        ret250: 30,
        rps50: 95,
        rps120: 90,
        rps250: 85,
        hits: [],
        tags: [],
        off_high_pct: -3,
        industry: '银行',
        factor_score: null,
        reasons: [],
      },
    ],
    industry_top: [],
    selection_scope: 'full_market',
    selection_cap: null,
    evaluated_count: 1,
  }
}

function trendPayload(tradeDate: string): ResearchTrendOut {
  return {
    trade_date: tradeDate,
    data_latest: LATEST,
    rows: [
      {
        code: '300750',
        name: `合成电池-${tradeDate}`,
        industry: '电池',
        trade_date: tradeDate,
        close: tradeDate === D0 ? 180.5 : tradeDate === D1 ? 190.5 : 200.5,
        trend_days: 12,
        rps60: 88.6,
        state: '启动',
        reasons: ['合成原因'],
        strategy: { id: 'trend', version: '1', status: 'active' },
      },
      {
        code: '600000',
        name: `合成银行-${tradeDate}`,
        industry: '银行',
        trade_date: tradeDate,
        close: 10.5,
        trend_days: 8,
        rps60: 70.2,
        state: '延续',
        reasons: ['合成原因'],
        strategy: { id: 'trend', version: '1', status: 'active' },
      },
    ],
    coverage: { status: 'ok' },
    strategy: { id: 'trend', version: '1', status: 'active' },
  }
}

function watchlistPayload(): WatchlistRow[] {
  return [
    {
      code: '600000',
      name: '合成银行',
      tags: null,
      note: null,
      added_at: '2026-11-01',
      latest_date: LATEST,
      close: 10.5,
      pct_chg: 1.2,
    },
    {
      code: '000001',
      name: '合成科技',
      tags: null,
      note: null,
      added_at: '2026-11-01',
      latest_date: LATEST,
      close: 20.1,
      pct_chg: -2,
    },
  ]
}

function installDefaultMocks() {
  mocks.dates.mockResolvedValue(DATES)
  mocks.overview.mockImplementation(async (date?: string | null) => overviewPayload(date || LATEST))
  mocks.advanceDecline.mockImplementation(async (date?: string | null) => advancePayload(date || LATEST))
  mocks.sectorRanking.mockImplementation(async (_taxonomy: string, date?: string | null) => rankingPayload(date || LATEST))
  mocks.sectorRotation.mockImplementation(
    async (_taxonomy: string, _options: unknown, date?: string | null) => rotationPayload(date || LATEST),
  )
  mocks.limitPool.mockImplementation(async (type: 'broken' | 'down', date?: string | null) =>
    poolPayload(type, date || LATEST),
  )
  mocks.note.mockImplementation(async (date: string) => notePayload(date))
  mocks.rpsBoard.mockResolvedValue(rpsPayload())
  mocks.trend.mockImplementation(async (params: { date?: string | null }) => trendPayload(params.date || LATEST))
  mocks.stockDaily.mockImplementation(async (code: string) => [
    dailyRow('2026-11-02'),
    dailyRow(D0),
    dailyRow(D1),
    { ...dailyRow(LATEST), close: code === '300750' ? 200.5 : 10.5 },
  ])
}

const commitSnapshots: { search: string; text: string }[] = []

function CommitProbe() {
  const location = useLocation()
  useLayoutEffect(() => {
    commitSnapshots.push({ search: location.search, text: document.body.textContent ?? '' })
  }, [location.search, location.key])
  return null
}

function LocationProbe() {
  const location = useLocation()
  const navigate = useNavigate()
  return (
    <div>
      <div data-testid="location">{location.pathname + location.search}</div>
      <button type="button" data-testid="nav-back" onClick={() => navigate(-1)}>
        back
      </button>
      <button type="button" data-testid="nav-forward" onClick={() => navigate(1)}>
        forward
      </button>
    </div>
  )
}

function ThemeHarness({ children }: { children: React.ReactNode }) {
  const [theme, setTheme] = useState<'light' | 'dark'>('dark')
  return (
    <ThemeContext.Provider value={{ theme, toggle: () => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark')) }}>
      {children}
    </ThemeContext.Provider>
  )
}

function renderTerminal(
  url = '/terminal',
  options: { strict?: boolean; entries?: string[]; initialIndex?: number } = {},
) {
  const entries = options.entries ?? [url]
  const tree = (
    <MemoryRouter initialEntries={entries} initialIndex={options.initialIndex}>
      <ThemeHarness>
        <Routes>
          <Route
            path="/terminal"
            element={
              <>
                <AfterMarketTerminal />
                <CommitProbe />
                <LocationProbe />
              </>
            }
          />
          <Route
            path="/sectors"
            element={
              <>
                <div data-testid="sectors-page">板块研究页</div>
                <LocationProbe />
              </>
            }
          />
          <Route path="*" element={<LocationProbe />} />
        </Routes>
      </ThemeHarness>
    </MemoryRouter>
  )
  return render(options.strict ? <StrictMode>{tree}</StrictMode> : tree)
}

function panel(id: string): HTMLElement {
  const found = document.querySelector<HTMLElement>(`[data-terminal-panel="${id}"]`)
  if (!found) throw new Error(`panel ${id} not rendered`)
  return found
}

function callSnapshot() {
  return [
    mocks.dates.mock.calls.length,
    mocks.overview.mock.calls.length,
    mocks.advanceDecline.mock.calls.length,
    mocks.sectorRanking.mock.calls.length,
    mocks.sectorRotation.mock.calls.length,
    mocks.limitPool.mock.calls.length,
    mocks.note.mock.calls.length,
    mocks.rpsBoard.mock.calls.length,
    mocks.stockDaily.mock.calls.length,
    mocks.trend.mock.calls.length,
    mocks.syncStock.mock.calls.length,
  ]
}

async function waitForTerminalReady(expectedDate = LATEST, expectedBars = '4 bars', expectedPanels = 9) {
  await waitFor(() => {
    expect(document.querySelectorAll('[data-terminal-panel]').length).toBe(expectedPanels)
    expect(screen.getByTestId('kline-chart').textContent).toContain(expectedBars)
    expect(panel('bottom').textContent).toContain(expectedDate)
    expect(panel('overview').textContent).not.toContain('正在载入')
    expect(panel('overview').textContent).not.toContain('载入中…')
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  resetReadonlyKlineCache()
  mocks.watchRows = watchlistPayload()
  mocks.watchLoading = false
  mocks.watchError = null
  mocks.refreshWatchlist.mockResolvedValue(undefined)
  mocks.closeStockResearch.mockReset()
  mocks.researchOpen = false
  mocks.currentMe = { id: 1, username: '审核员' }
  commitSnapshots.length = 0
  installDefaultMocks()
})

test('总览：9 面板按确认最新交易日渲染，完整性不虚报，主题切换 0 行情请求', async () => {
  renderTerminal()
  await waitForTerminalReady()

  expect(panel('overview').textContent).toContain('3200.50')
  expect(panel('overview').textContent).toContain(LATEST)
  expect(panel('overview').textContent).toContain('PARTIAL')
  expect(panel('overview').textContent).not.toContain('收盘快照字段可用')
  expect(panel('breadth').textContent).toContain('上涨')
  expect(panel('breadth').textContent).toContain('60')
  expect(panel('heatmap').textContent).toContain('+1.50%')
  expect(panel('trend').textContent).toContain('300750')
  expect(panel('risk').textContent).toContain(`合成炸板-${LATEST}`)
  expect(panel('risk').textContent).toContain(`合成跌停-${LATEST}`)
  expect(panel('note').textContent).toContain(`合成市场观点-${LATEST}`)
  expect(panel('note').textContent).toContain(`数据日 ${LATEST}`)
  expect(screen.getByTestId('kline-chart').textContent).toBe('4 bars 2026-11-02..2026-11-05')
  expect(document.body.textContent ?? '').not.toMatch(/实时刷新|盘中监控|盘口|逐笔/)
  // 最新已确认：RPS 只在 latest 请求一次；没有重复 watchlist API（终端复用共享上下文）
  expect(mocks.rpsBoard).toHaveBeenCalledWith({ limit: 30 })
  expect(mocks.rpsBoard).toHaveBeenCalledTimes(1)
  expect('watchlist' in (mocks as Record<string, unknown>)).toBe(false)

  const before = callSnapshot()
  fireEvent.click(screen.getByRole('button', { name: '切换到浅色模式' }))
  await screen.findByRole('button', { name: '切换到深色模式' })
  fireEvent.click(screen.getByRole('button', { name: '切换到深色模式' }))
  await screen.findByRole('button', { name: '切换到浅色模式' })
  expect(callSnapshot()).toEqual(before)
})

test('布局与工作区：折叠/显隐/密度/恢复默认与 18 次工作区切换不产生行情请求', async () => {
  renderTerminal()
  await waitForTerminalReady()
  const before = callSnapshot()

  fireEvent.click(screen.getByRole('button', { name: '折叠板块热力图' }))
  await waitFor(() => expect(panel('heatmap').getAttribute('data-collapsed')).toBe('true'))
  expect(panel('heatmap').textContent).not.toContain('等面积')
  const stored = JSON.parse(localStorage.getItem('fupan.r5.terminal.layout.v1') ?? '{}')
  expect(stored.collapsed?.heatmap).toBe(true)
  expect(stored.density).toBe('compact')
  fireEvent.click(screen.getByRole('button', { name: '展开板块热力图' }))
  await waitFor(() => expect(panel('heatmap').getAttribute('data-collapsed')).toBe('false'))

  fireEvent.click(screen.getByRole('button', { name: '面板布局 ▾' }))
  fireEvent.click(screen.getByLabelText('趋势候选'))
  fireEvent.click(screen.getByLabelText('盘后研究笔记'))
  await waitFor(() => {
    expect(document.querySelector('[data-terminal-panel="trend"]')).toBeNull()
    expect(document.querySelector('[data-terminal-panel="note"]')).toBeNull()
  })
  fireEvent.change(screen.getByLabelText('布局密度'), { target: { value: 'standard' } })
  await waitFor(() => expect(document.querySelector('[data-terminal="r5"]')?.getAttribute('data-density')).toBe('standard'))
  fireEvent.click(screen.getByRole('button', { name: '恢复默认布局' }))
  await waitFor(() => {
    expect(document.querySelector('[data-terminal-panel="trend"]')).not.toBeNull()
    expect(document.querySelector('[data-terminal-panel="note"]')).not.toBeNull()
    expect(document.querySelector('[data-terminal="r5"]')?.getAttribute('data-density')).toBe('compact')
  })

  fireEvent.click(screen.getByRole('button', { name: '折叠左侧栏' }))
  await screen.findByRole('button', { name: '展开左侧栏' })
  expect(screen.queryByRole('navigation', { name: '主要模块' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '展开左侧栏' }))
  await screen.findByRole('navigation', { name: '主要模块' })

  const workspaces = ['热力图', 'K线研究', '趋势候选', '板块轮动', '历史回放', '总览']
  for (let round = 0; round < 3; round += 1) {
    for (const label of workspaces) {
      fireEvent.click(screen.getByRole('button', { name: label }))
    }
  }
  await waitFor(() => expect(document.querySelectorAll('[data-terminal-panel="trend"]').length).toBe(1))
  expect(callSnapshot()).toEqual(before)
})

test('历史日期切换：逐面板按 D 取数、K线截断、自选遮蔽、RPS 不请求不显示、PIT 声明', async () => {
  renderTerminal()
  await waitForTerminalReady()
  const rpsBefore = mocks.rpsBoard.mock.calls.length

  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D0 } })
  await screen.findByText(/历史回放使用当前可用历史数据，不等同于当时真实可见信息/)

  await waitFor(() => {
    expect(mocks.overview).toHaveBeenLastCalledWith(D0)
    expect(mocks.advanceDecline).toHaveBeenLastCalledWith(D0)
    expect(mocks.sectorRanking).toHaveBeenLastCalledWith('kph_selected', D0)
    expect(mocks.sectorRotation).toHaveBeenLastCalledWith('kph_selected', { days: 10, top: 8, metric: 'strength' }, D0)
    expect(mocks.trend).toHaveBeenLastCalledWith({ date: D0, limit: 80 })
    expect(mocks.limitPool).toHaveBeenCalledWith('broken', D0)
    expect(mocks.limitPool).toHaveBeenCalledWith('down', D0)
    expect(mocks.note).toHaveBeenLastCalledWith(D0)
  })
  await waitFor(() => expect(panel('overview').textContent).toContain('3100.25'))
  expect(panel('overview').textContent).toContain(`数据日 ${D0}`)
  expect(panel('heatmap').textContent).toContain('+3.50%')
  expect(panel('trend').textContent).toContain('F05 历史时点可得性未证实')
  expect(panel('trend').querySelectorAll('[data-trend-row]').length).toBe(0)
  expect(panel('risk').textContent).toContain(`合成炸板-${D0}`)
  expect(panel('risk').textContent).toContain(`合成跌停-${D0}`)
  expect(panel('note').textContent).toContain(`合成市场观点-${D0}`)
  await waitFor(() => expect(screen.getByTestId('kline-chart').textContent).toBe('2 bars 2026-11-02..2026-11-03'))
  expect(panel('kline').textContent).toContain(`历史回放仅展示 ${D0} 及之前的 K 线`)
  expect(panel('kline').textContent).toContain(`截止 ${D0}`)
  expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe('2026-11-02,2026-11-03')

  const bottom = panel('bottom')
  expect(bottom.textContent).toContain(`晚于复盘日（${LATEST}）`)
  expect(bottom.textContent).not.toContain('10.50')
  const aside = screen.getByLabelText('左侧研究与导航栏')
  expect(aside.textContent).toContain('—')
  expect(aside.textContent).not.toContain('+1.20%')
  expect(aside.textContent).not.toContain('-2.00%')

  expect(mocks.rpsBoard.mock.calls.length).toBe(rpsBefore)
  fireEvent.click(screen.getByRole('button', { name: '全市场 RPS' }))
  expect(panel('bottom').textContent).toContain('无历史日期参数')
  expect(panel('bottom').textContent).not.toContain('RPS50')
})

test('D01：D1→D2 切换时旧 payload 立即清除，慢面板显示加载且不闪回旧值', async () => {
  renderTerminal()
  await waitForTerminalReady()
  expect(panel('overview').textContent).toContain(LATEST)
  expect(panel('heatmap').textContent).toContain('合成半导体')

  const oldBoardPct = '+1.50%'
  const pendingOverview = deferred<MarketOverview>()
  const pendingBreadth = deferred<AdvanceDecline>()
  const pendingRanking = deferred<SectorRanking>()
  const pendingRotation = deferred<SectorRotation>()
  const pendingTrend = deferred<ResearchTrendOut>()
  const pendingBroken = deferred<LimitPool>()
  const pendingDown = deferred<LimitPool>()
  const pendingNote = deferred<ReviewNote>()
  mocks.overview.mockImplementation(() => pendingOverview.promise)
  mocks.advanceDecline.mockImplementation(() => pendingBreadth.promise)
  mocks.sectorRanking.mockImplementation(() => pendingRanking.promise)
  mocks.sectorRotation.mockImplementation(() => pendingRotation.promise)
  mocks.trend.mockImplementation(() => pendingTrend.promise)
  mocks.limitPool.mockImplementation((type: 'broken' | 'down') => (type === 'broken' ? pendingBroken.promise : pendingDown.promise))
  mocks.note.mockImplementation(() => pendingNote.promise)

  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D1 } })
  await waitFor(() => expect(panel('overview').textContent).toContain(`正在载入 ${D1} 市场总览…`))

  // 旧 D2(latest) 数据立即不再显示
  expect(panel('overview').textContent).not.toContain('3200.50')
  expect(panel('breadth').textContent).not.toContain('3200')
  expect(panel('heatmap').textContent).not.toContain(oldBoardPct)
  expect(panel('trend').textContent).not.toContain('300750')
  expect(panel('risk').textContent).not.toContain(`合成炸板-${LATEST}`)
  expect(panel('note').textContent).not.toContain(`合成市场观点-${LATEST}`)

  // 先返回 overview(D1)，其余仍加载中
  pendingOverview.resolve(overviewPayload(D1))
  await waitFor(() => expect(panel('overview').textContent).toContain('3150.50'))
  expect(panel('overview').textContent).toContain(`数据日 ${D1}`)
  expect(panel('heatmap').textContent).toContain(`正在载入 ${D1} 板块热力图…`)
  expect(panel('heatmap').textContent).not.toContain(oldBoardPct)

  pendingBreadth.resolve(advancePayload(D1))
  pendingRanking.resolve(rankingPayload(D1))
  pendingRotation.resolve(rotationPayload(D1))
  pendingTrend.resolve(trendPayload(D1))
  pendingBroken.resolve(poolPayload('broken', D1))
  pendingDown.resolve(poolPayload('down', D1))
  pendingNote.resolve(notePayload(D1))
  await waitFor(() => {
    expect(panel('breadth').textContent).toContain('45')
    expect(panel('heatmap').textContent).toContain('+2.50%')
    expect(panel('trend').textContent).toContain('F05 历史时点可得性未证实')
    expect(panel('trend').querySelectorAll('[data-trend-row]').length).toBe(0)
    expect(panel('note').textContent).toContain(`合成市场观点-${D1}`)
  })
})

test('D02/D03：单面板错日独立 fail closed 并显示实际来源日，其他正确面板正常', async () => {
  mocks.sectorRanking.mockResolvedValue(rankingPayload('2026-11-06'))
  mocks.advanceDecline.mockResolvedValue(advancePayload(D0))
  mocks.trend.mockResolvedValue(trendPayload(D0))
  mocks.limitPool.mockImplementation(async (type: 'broken' | 'down') =>
    poolPayload(type, type === 'broken' ? D0 : LATEST),
  )
  mocks.note.mockResolvedValue(notePayload(D0))
  renderTerminal()
  await waitForTerminalReady()

  expect(panel('overview').textContent).toContain('3200.50')
  expect(panel('heatmap').textContent).toContain('错日')
  expect(panel('heatmap').textContent).toContain('2026-11-06')
  expect(panel('heatmap').textContent).not.toContain('合成半导体')

  expect(panel('breadth').textContent).toContain('错日')
  expect(panel('breadth').textContent).toContain(D0)
  expect(panel('breadth').textContent).not.toContain('上涨')

  expect(panel('trend').textContent).toContain('错日')
  expect(panel('trend').textContent).toContain(D0)
  expect(panel('trend').textContent).not.toContain('300750')

  expect(panel('note').textContent).toContain('错日')
  expect(panel('note').textContent).toContain(D0)
  expect(panel('note').textContent).not.toContain('合成市场观点')

  expect(panel('risk').textContent).toContain('炸板池：错日（返回 2026-11-03）')
  expect(panel('risk').textContent).toContain(`跌停池：数据日 ${LATEST}`)
  expect(panel('risk').textContent).toContain(`合成跌停-${LATEST}`)
  expect(panel('risk').textContent).not.toContain(`合成炸板-${D0}`)
  expect(document.body.textContent).toContain('部分面板响应日期与复盘日不一致')
})

test('D04/D02：rotation 的 D 之后列被过滤且可诊断；全部列晚于 D 则该面板不可用', async () => {
  const rotation = rotationPayload(LATEST)
  mocks.sectorRotation.mockResolvedValue({
    ...rotation,
    columns: [
      { trade_date: '2026-11-07', cells: [{ code: 'BK9', name: '未来板块A', value: 99, pct_chg: 9.9 }] },
      { trade_date: '2026-11-06', cells: [{ code: 'BK8', name: '未来板块B', value: 98, pct_chg: 8.8 }] },
      { trade_date: LATEST, cells: [{ code: 'BK001', name: `合法板块-${LATEST}`, value: 88, pct_chg: 1.5 }] },
    ],
  })
  renderTerminal()
  await waitForTerminalReady()
  expect(panel('rotation').textContent).toContain(`合法板块-${LATEST}`)
  expect(panel('rotation').textContent).not.toContain('未来板块A')
  expect(panel('rotation').textContent).not.toContain('未来板块B')
  expect(panel('rotation').textContent).toContain('已隐藏 2 个晚于复盘日的列')
})

test('D04：rotation 全部列晚于复盘日时面板不可用且不渲染任何行情', async () => {
  mocks.sectorRotation.mockResolvedValue({
    taxonomy: 'kph_selected',
    metric: 'strength',
    metric_label: '板块强度',
    top: 8,
    columns: [{ trade_date: '2026-11-07', cells: [{ code: 'BK9', name: '未来板块A', value: 99, pct_chg: 9.9 }] }],
  })
  renderTerminal()
  await waitForTerminalReady()
  expect(panel('rotation').textContent).toContain('错日')
  expect(panel('rotation').textContent).toContain('2026-11-07')
  expect(panel('rotation').textContent).not.toContain('未来板块A')
})

test('D05：周末/未来/非法 URL 不请求行情面板，提供可用日期与前一有效交易日', async () => {
  const { unmount } = renderTerminal(`/terminal?date=2026-11-07`)
  await screen.findByText(/不是可用交易日/)
  expect(mocks.dates).toHaveBeenCalledTimes(1)
  expect(mocks.overview).not.toHaveBeenCalled()
  expect(mocks.advanceDecline).not.toHaveBeenCalled()
  expect(mocks.sectorRanking).not.toHaveBeenCalled()
  expect(mocks.rpsBoard).not.toHaveBeenCalled()
  expect(document.querySelectorAll('[data-terminal-panel]').length).toBe(0)
  const prevButton = screen.getByRole('button', { name: `选择前一有效交易日 ${LATEST}` })
  fireEvent.click(prevButton)
  await waitFor(() => expect(mocks.overview).toHaveBeenCalledWith(LATEST))
  unmount()

  vi.clearAllMocks()
  installDefaultMocks()
  mocks.dates.mockResolvedValue(DATES)
  const invalid = renderTerminal('/terminal?date=2026-02-30')
  await screen.findByText(/URL 日期格式无效/)
  expect(mocks.overview).not.toHaveBeenCalled()
  expect(mocks.advanceDecline).not.toHaveBeenCalled()
  invalid.unmount()

  vi.clearAllMocks()
  installDefaultMocks()
  const future = renderTerminal('/terminal?date=2026-12-31')
  await screen.findByText(/不是可用交易日/)
  expect(mocks.overview).not.toHaveBeenCalled()
  expect(mocks.sectorRotation).not.toHaveBeenCalled()
  future.unmount()
})

test('D06：dates 失败或与 overview 不一致时不确认最新完整日，RPS/自选不误入', async () => {
  mocks.dates.mockRejectedValue(new Error('dates boom'))
  const first = renderTerminal()
  await screen.findByText(/最新完整交易日未确认：交易日列表不可用/)
  await waitFor(() => {
    expect(mocks.overview).toHaveBeenCalledWith(null)
    expect(mocks.advanceDecline).toHaveBeenCalledWith(LATEST)
    expect(panel('overview').textContent).toContain('3200.50')
  })
  expect(mocks.rpsBoard).not.toHaveBeenCalled()
  expect(panel('bottom').textContent).not.toContain('10.50')
  expect(panel('bottom').textContent).toContain('—')
  fireEvent.click(screen.getByRole('button', { name: '全市场 RPS' }))
  expect(panel('bottom').textContent).toContain('最新完整交易日未确认')
  expect(panel('bottom').textContent).not.toContain('RPS50')
  first.unmount()

  vi.clearAllMocks()
  installDefaultMocks()
  mocks.dates.mockResolvedValue(DATES)
  mocks.overview.mockImplementation(async (date?: string | null) =>
    overviewPayload(date === null || date === undefined ? D1 : date),
  )
  renderTerminal()
  await screen.findByText(/最新完整交易日未确认：交易日列表最新 2026-11-05 与市场总览返回日 2026-11-04 不一致/)
  await waitFor(() => expect(mocks.advanceDecline).toHaveBeenCalledWith(D1))
  expect(mocks.advanceDecline).not.toHaveBeenCalledWith(LATEST)
  expect(mocks.rpsBoard).not.toHaveBeenCalled()
  expect(panel('overview').textContent).toContain('3150.50')
})

test('D07：最新 RPS 仅可信最新展示；历史/无效日期不显示数值；回到最新复用缓存', async () => {
  renderTerminal()
  await waitForTerminalReady()
  fireEvent.click(screen.getByRole('button', { name: '全市场 RPS' }))
  await screen.findByText(/快照交易日 2026-11-05（与复盘日一致）/)
  expect(panel('bottom').textContent).toContain('600000')
  expect(mocks.rpsBoard).toHaveBeenCalledTimes(1)

  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D0 } })
  await screen.findByText(/历史回放使用当前可用历史数据/)
  expect(panel('bottom').textContent).not.toContain('快照交易日 2026-11-05')
  expect(panel('bottom').textContent).not.toContain('RPS50')
  expect(mocks.rpsBoard).toHaveBeenCalledTimes(1)

  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: '2026-11-09' } })
  await screen.findByText(/不是可用交易日/)
  expect(document.body.textContent).not.toContain('快照交易日 2026-11-05')
  expect(document.querySelectorAll('[data-terminal-panel]').length).toBe(0)
  expect(mocks.rpsBoard).toHaveBeenCalledTimes(1)

  fireEvent.click(screen.getByRole('button', { name: '最新' }))
  await waitForTerminalReady()
  await screen.findByText(/快照交易日 2026-11-05/)
  expect(mocks.rpsBoard).toHaveBeenCalledTimes(1)
  expect(panel('bottom').textContent).toContain('600000')
})

test('D08 自选快照日期：晚于/未知遮蔽，等于/早于显示并标明日期的真实含义', async () => {
  mocks.watchRows = [
    { code: '600001', name: '晚于样本', latest_date: '2026-11-06', close: 11, pct_chg: 3, tags: null, note: null, added_at: '2026-11-01' },
    { code: '600002', name: '未知样本', latest_date: null, close: 12, pct_chg: 4, tags: null, note: null, added_at: '2026-11-01' },
    { code: '600003', name: '等于样本', latest_date: LATEST, close: 13, pct_chg: 5, tags: null, note: null, added_at: '2026-11-01' },
    { code: '600004', name: '早于样本', latest_date: D1, close: 14, pct_chg: 6, tags: null, note: null, added_at: '2026-11-01' },
  ]
  renderTerminal()
  await waitFor(() => expect(panel('bottom').textContent).toContain('等于样本'))
  const row = (code: string) => document.querySelector<HTMLElement>(`[data-watch-row="${code}"]`)
  expect(row('600001')?.textContent).toContain('—')
  expect(row('600001')?.textContent).toContain('晚于复盘日（2026-11-06）')
  expect(row('600001')?.textContent).not.toContain('11.00')
  expect(row('600002')?.textContent).toContain('日期未知')
  expect(row('600002')?.textContent).not.toContain('12.00')
  expect(row('600003')?.textContent).toContain('13.00')
  expect(row('600003')?.textContent).toContain(LATEST)
  expect(row('600004')?.textContent).toContain('14.00')
  expect(row('600004')?.textContent).toContain('早于复盘日')
  expect(panel('bottom').textContent).not.toContain('晚于/未知') // 最新确认视图提示文案不同
})

test('D09：复盘笔记 请求失败 / null / 空模板 / 错日 四种状态独立', async () => {
  mocks.note.mockRejectedValueOnce(new Error('note boom'))
  const first = renderTerminal()
  await waitForTerminalReady()
  expect(panel('note').textContent).toContain('盘后研究笔记不可用：note boom')
  expect(panel('note').textContent).not.toContain('暂无复盘笔记')
  fireEvent.click(within(panel('note')).getByRole('button', { name: '重试' }))
  await waitFor(() => expect(mocks.note.mock.calls.length).toBeGreaterThan(1))
  first.unmount()

  vi.clearAllMocks()
  installDefaultMocks()
  mocks.watchRows = watchlistPayload()
  mocks.note.mockResolvedValue(null as unknown as ReviewNote)
  const second = renderTerminal()
  await waitForTerminalReady()
  expect(panel('note').textContent).toContain('该交易日暂无复盘笔记')
  second.unmount()

  vi.clearAllMocks()
  installDefaultMocks()
  mocks.watchRows = watchlistPayload()
  mocks.note.mockResolvedValue({
    trade_date: LATEST,
    market_view: null,
    next_plan: null,
    mainlines: [],
    mistake_tags: [],
    good_tags: [],
    watch_points: null,
    plan_ids: [],
    updated_at: null,
  })
  const third = renderTerminal()
  await waitForTerminalReady()
  expect(panel('note').textContent).toContain('该交易日暂无复盘笔记')
  third.unmount()

  vi.clearAllMocks()
  installDefaultMocks()
  mocks.watchRows = watchlistPayload()
  mocks.note.mockResolvedValue(notePayload(D1))
  const fourth = renderTerminal()
  await waitForTerminalReady()
  expect(panel('note').textContent).toContain('盘后研究笔记错日')
  expect(panel('note').textContent).toContain(D1)
  expect(panel('note').textContent).not.toContain('合成市场观点')
  fourth.unmount()
})

test('D10：产品过滤 D 之后日线（含异常大成交量），不依赖 fixture 预过滤', async () => {
  mocks.stockDaily.mockResolvedValue([
    dailyRow('2026-11-02', 1000),
    dailyRow(D0, 1200),
    dailyRow(D1, 999999999),
    dailyRow('2026-11-06', 9999999999),
  ])
  renderTerminal(`/terminal?date=${D0}`)
  await waitForTerminalReady(D0, '2 bars')
  const chart = screen.getByTestId('kline-chart')
  expect(chart.getAttribute('data-dates')).toBe('2026-11-02,2026-11-03')
  expect(chart.getAttribute('data-volumes')).toBe('1000,1200')
  expect(chart.textContent).not.toContain('2026-11-04')
  expect(chart.textContent).not.toContain('2026-11-06')
  expect(panel('kline').textContent).toContain('已过滤 2 根晚于复盘日的日线')
  expect(panel('kline').textContent).toContain(`截止 ${D0}`)
})

test('D11/D12：终端只读 K 线 周/月不发 sync POST；历史周/月过滤未来周期柱并标注复权口径', async () => {
  const shortRows = Array.from({ length: 30 }, (_, index) => dailyRow(`2026-09-${String(index + 1).padStart(2, '0')}`))
  mocks.stockDaily.mockImplementation(async () => shortRows)
  renderTerminal(`/terminal?date=${D1}&workspace=kline`)
  await waitForTerminalReady(D1, '30 bars')

  fireEvent.click(screen.getByRole('radio', { name: '周K' }))
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledWith('600000', expect.objectContaining({ period: 'week' })))
  await waitFor(() => expect(screen.getByTestId('kline-chart').textContent).toMatch(/bars/))
  expect(mocks.syncStock).not.toHaveBeenCalled()

  // 历史周/月中途日期：后端返回一根未来周期柱（2026-11-06 > D1）应被产品过滤
  mocks.stockDaily.mockResolvedValue([
    dailyRow('2026-10-23'),
    dailyRow('2026-10-30'),
    dailyRow('2026-11-06'),
  ])
  fireEvent.click(screen.getByRole('radio', { name: '月K' }))
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledWith('600000', expect.objectContaining({ period: 'month' })))
  await waitFor(() => expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe('2026-10-23,2026-10-30'))
  expect(panel('kline').textContent).toContain('周期完整性未验证')
  expect(panel('kline').textContent).not.toContain('不含未完成周期')
  expect(panel('kline').textContent).toContain('已过滤 1 根晚于复盘日的周期柱')
  expect(panel('kline').textContent).toContain('复权锚定当前数据库')
  expect(mocks.syncStock).not.toHaveBeenCalled()

  // 三种复权均沿用后端既有 qfq/hfq/none 参数，且始终过滤未来柱
  fireEvent.click(screen.getByTitle('复权方式（Ctrl+Q 向前复权 / Ctrl+B 向后复权）'))
  fireEvent.click(screen.getByRole('menuitemradio', { name: /向后复权/ }))
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenLastCalledWith('600000', expect.objectContaining({ fq: 'hfq', period: 'month' })))
  fireEvent.click(screen.getByTitle('复权方式（Ctrl+Q 向前复权 / Ctrl+B 向后复权）'))
  fireEvent.click(screen.getByRole('menuitemradio', { name: /除权\(不复权\)/ }))
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenLastCalledWith('600000', expect.objectContaining({ fq: 'none', period: 'month' })))
  await waitFor(() => expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe('2026-10-23,2026-10-30'))

  // 空日线：周/月直接空态，不发 sync
  mocks.stockDaily.mockResolvedValue([])
  fireEvent.click(screen.getByRole('radio', { name: '周K' }))
  await waitFor(() => expect(panel('kline').textContent).toContain('之前没有可用周期柱'))
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('D13：历史回放的快速研究/详情静默跳转禁用，显式退出口可达最新；板块跳转携带历史日期', async () => {
  renderTerminal(`/terminal?workspace=kline&date=${D0}`)
  await waitForTerminalReady(D0, '2 bars')
  const trendPanel = panel('trend')
  expect(trendPanel.querySelector('a[href="/stock/300750"]')).toBeNull()
  expect(within(trendPanel).queryByRole('button', { name: '快速研究 300750' })).toBeNull()
  // D07：历史回放隐藏趋势结论（F05 时点可得性未证实），不再存在可点击/禁用的研究按钮
  expect(trendPanel.querySelector('[data-trend-pit-blocked]')).not.toBeNull()
  expect(trendPanel.querySelectorAll('[data-trend-row]').length).toBe(0)
  expect(panel('kline').textContent).toContain('历史回放：个股详情/分析/研究抽屉为最新口径，已禁止静默跳转')
  expect(within(panel('kline')).getByRole('link', { name: '退出历史回放，查看最新个股详情' }).getAttribute('href')).toBe('/stock/600000')
  expect(within(panel('kline')).getByRole('link', { name: '退出历史回放，查看最新个股分析' }).getAttribute('href')).toBe('/stock-analysis?code=600000')

  fireEvent.click(within(panel('kline')).getByRole('button', { name: '清除日期回到最新' }))
  await waitFor(() => expect(screen.getByTestId('location').textContent).not.toContain('date='))
  await waitForTerminalReady(LATEST, '4 bars')
  fireEvent.click(screen.getByRole('button', { name: '趋势候选' }))
  await waitFor(() => expect(document.querySelector('a[href="/stock/300750"]')).not.toBeNull())
  expect(within(panel('trend')).getByRole('button', { name: '快速研究 300750' })).toBeTruthy()
  fireEvent.click(within(panel('trend')).getByRole('button', { name: '快速研究 300750' }))
  expect(mocks.openStockResearch).toHaveBeenCalledWith('300750', { asOfDate: LATEST, tab: undefined })

  // 历史回放板块点击携带复盘日（回到总览工作区含热力图）
  fireEvent.click(screen.getByRole('button', { name: '总览' }))
  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D0 } })
  await screen.findByText(/历史回放使用当前可用历史数据/)
  await waitFor(() => expect(panel('heatmap').textContent).toContain('+3.50%'))
  const board = panel('heatmap').querySelector<HTMLButtonElement>(`[data-heat-board="BK001"]`)
  expect(board).not.toBeNull()
  fireEvent.click(board!)
  await waitFor(() =>
    expect(screen.getByTestId('location').textContent).toBe(`/sectors?date=${D0}&code=BK001`),
  )
})

test('D18：日期与股票快速切换乱序返回时，最终只呈现最后一次选择的数据', async () => {
  renderTerminal()
  await waitForTerminalReady()

  const p1 = deferred<MarketOverview>()
  const p2 = deferred<MarketOverview>()
  mocks.overview.mockImplementation((date?: string | null) => {
    if (date === D0) return p1.promise
    if (date === D1) return p2.promise
    return Promise.resolve(overviewPayload(LATEST))
  })
  // 快速切到 D0 再切到 D1；后发 D1 先返回，早起 D0 最后才返回
  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D0 } })
  await screen.findByText(/正在载入 2026-11-03 市场总览/)
  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D1 } })
  await screen.findByText(/正在载入 2026-11-04 市场总览/)
  p2.resolve(overviewPayload(D1))
  await waitFor(() => expect(panel('overview').textContent).toContain('3150.50'))
  p1.resolve(overviewPayload(D0))
  await new Promise((resolve) => setTimeout(resolve, 30))
  expect(panel('overview').textContent).toContain('3150.50')
  expect(panel('overview').textContent).not.toContain('3100.25')

  // 回到最新后测试股票乱序：先点 300750（慢）再点 600000（快）
  fireEvent.click(screen.getByRole('button', { name: '最新' }))
  await waitForTerminalReady()
  resetReadonlyKlineCache()
  const slowKline = deferred<StockDailyRow[]>()
  const fastKline = deferred<StockDailyRow[]>()
  mocks.stockDaily.mockImplementation((code: string) => (code === '300750' ? slowKline.promise : fastKline.promise))
  const trend = panel('trend')
  fireEvent.click(within(trend).getByRole('button', { name: /^300750/ }))
  await waitFor(() => expect(screen.getByTestId('location').textContent).toContain('code=300750'))
  fireEvent.click(within(trend).getByRole('button', { name: /^600000/ }))
  await waitFor(() => expect(screen.getByTestId('location').textContent).toContain('code=600000'))
  fastKline.resolve([dailyRow('2026-11-02'), dailyRow(LATEST)])
  await waitFor(() => expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe(`2026-11-02,${LATEST}`))
  slowKline.resolve([dailyRow('2026-11-02'), dailyRow(D0), dailyRow(D1), dailyRow(LATEST)])
  await new Promise((resolve) => setTimeout(resolve, 30))
  expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe(`2026-11-02,${LATEST}`)
  expect(panel('kline').textContent).toContain('600000')
})

test('错误恢复与自选股上下文：失败可重试，loading/error/empty 不伪装成没有数据', async () => {
  mocks.advanceDecline.mockRejectedValueOnce(new Error('breadth boom'))
  mocks.watchLoading = true
  const view = renderTerminal()
  await waitForTerminalReady()
  expect(panel('breadth').textContent).toContain('涨跌分布不可用：breadth boom')
  expect(panel('bottom').textContent).toContain('正在载入自选股…')
  const before = mocks.advanceDecline.mock.calls.length
  fireEvent.click(within(panel('breadth')).getByRole('button', { name: '重试' }))
  await waitFor(() => expect(mocks.advanceDecline.mock.calls.length).toBeGreaterThan(before))
  mocks.advanceDecline.mockImplementation(async (date?: string | null) => advancePayload(date || LATEST))
  view.unmount()

  vi.clearAllMocks()
  installDefaultMocks()
  mocks.watchRows = []
  mocks.watchLoading = false
  mocks.watchError = 'watch boom'
  const view2 = renderTerminal()
  await waitForTerminalReady()
  expect(panel('bottom').textContent).toContain('自选股不可用：watch boom')
  fireEvent.click(within(panel('bottom')).getByRole('button', { name: '重试' }))
  expect(mocks.refreshWatchlist).toHaveBeenCalled()
  view2.unmount()

  vi.clearAllMocks()
  installDefaultMocks()
  mocks.watchRows = []
  mocks.watchError = null
  const view3 = renderTerminal()
  await waitForTerminalReady()
  expect(panel('bottom').textContent).toContain('自选股为空')
  view3.unmount()
})

test('全市场 RPS 独立状态：错日/失败/空态不展示数值，重试可恢复', async () => {
  mocks.rpsBoard.mockResolvedValueOnce(rpsPayload('2026-11-06'))
  renderTerminal()
  await waitForTerminalReady()
  fireEvent.click(screen.getByRole('button', { name: '全市场 RPS' }))
  await waitFor(() => expect(panel('bottom').textContent).toContain('全市场 RPS 返回日期 2026-11-06 与复盘日 2026-11-05 不一致'))
  expect(panel('bottom').textContent).not.toContain('RPS50')
  expect(panel('bottom').textContent).not.toContain('600000')
  fireEvent.click(within(panel('bottom')).getByRole('button', { name: '重试' }))
  await waitFor(() => expect(mocks.rpsBoard.mock.calls.length).toBeGreaterThan(1))
  await screen.findByText(/快照交易日 2026-11-05（与复盘日一致）/)
})

test('D17：主题/布局/面板/工作区操作全程 0 额外行情请求', async () => {
  renderTerminal()
  await waitForTerminalReady()
  const before = callSnapshot()
  for (let i = 0; i < 6; i += 1) fireEvent.click(screen.getByRole('button', { name: /切换到/ }))
  for (let i = 0; i < 15; i += 1) {
    fireEvent.click(screen.getByRole('button', { name: '折叠板块热力图' }))
    fireEvent.click(screen.getByRole('button', { name: '展开板块热力图' }))
  }
  const labels = ['热力图', 'K线研究', '趋势候选', '板块轮动', '历史回放', '总览']
  for (let round = 0; round < 3; round += 1) for (const label of labels) fireEvent.click(screen.getByRole('button', { name: label }))
  expect(callSnapshot()).toEqual(before)
})

// ============================================================================
// R5.2 新反例与验收（N01–N13 / N18–N20）
// ============================================================================

function latestOverviewCallCount() {
  return mocks.overview.mock.calls.filter((call) => call[0] === null || call[0] === undefined).length
}

function expectResearchBlocked() {
  expect(document.querySelectorAll('button[aria-label^="快速研究"]').length).toBe(0)
  const trendPanel = panel('trend')
  expect(trendPanel.querySelector('a[href^="/stock/"]')).toBeNull()
  if (trendPanel.querySelector('[data-trend-pit-blocked]')) {
    // 历史回放（F05 未证实）：趋势结论整体隐藏，无研究入口
    expect(trendPanel.querySelectorAll('[data-trend-row]').length).toBe(0)
  } else {
    expect(within(trendPanel).getAllByText('研').some((el) => el.getAttribute('aria-disabled') === 'true')).toBe(true)
  }
}

test('N01a latest pending→history→latest（成功迟到）：可重新进入最新且不重复无参 overview', async () => {
  const pendingLatest = deferred<MarketOverview>()
  mocks.overview.mockImplementation((date?: string | null) => {
    if (date === null || date === undefined) return pendingLatest.promise
    return Promise.resolve(overviewPayload(date))
  })
  renderTerminal()
  await waitFor(() => expect(latestOverviewCallCount()).toBe(1))
  expect(document.querySelectorAll('[data-terminal-panel]').length).toBe(0)
  expect(document.body.textContent).toContain('正在确认复盘交易日')

  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D1 } })
  await waitForTerminalReady(D1, '3 bars')
  expect(panel('overview').textContent).toContain('3150.50')
  expect(latestOverviewCallCount()).toBe(1)

  pendingLatest.resolve(overviewPayload(LATEST))
  await new Promise((resolve) => setTimeout(resolve, 30))
  // 历史视图不被迟到/已缓存的最新响应污染
  expect(panel('overview').textContent).toContain('3150.50')
  expect(panel('overview').textContent).not.toContain('3200.50')

  fireEvent.click(screen.getByRole('button', { name: '最新' }))
  await waitForTerminalReady(LATEST, '4 bars')
  expect(panel('overview').textContent).toContain('3200.50')
  expect(latestOverviewCallCount()).toBe(1)
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('N01b latest pending→history→latest（拒绝）：不永久卡在 loading，按日期列表回退未确认最新', async () => {
  const pendingLatest = deferred<MarketOverview>()
  mocks.overview.mockImplementation((date?: string | null) => {
    if (date === null || date === undefined) return pendingLatest.promise
    return Promise.resolve(overviewPayload(date))
  })
  renderTerminal()
  await waitFor(() => expect(latestOverviewCallCount()).toBe(1))
  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D1 } })
  await waitForTerminalReady(D1, '3 bars')

  pendingLatest.reject(new Error('latest boom'))
  await new Promise((resolve) => setTimeout(resolve, 30))
  expect(panel('overview').textContent).toContain('3150.50')

  fireEvent.click(screen.getByRole('button', { name: '最新' }))
  await screen.findByText(/最新完整交易日未确认：市场总览最新取数失败（latest boom）/)
  await waitForTerminalReady(LATEST, '4 bars')
  expect(panel('overview').textContent).toContain('3200.50')
  expect(latestOverviewCallCount()).toBe(1)
})

test('N01c latest pending→history→latest（迟到在历史期间落地）：回到最新复用已完成结果', async () => {
  const pendingLatest = deferred<MarketOverview>()
  mocks.overview.mockImplementation((date?: string | null) => {
    if (date === null || date === undefined) return pendingLatest.promise
    return Promise.resolve(overviewPayload(date))
  })
  renderTerminal()
  await waitFor(() => expect(latestOverviewCallCount()).toBe(1))
  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D1 } })
  await waitForTerminalReady(D1, '3 bars')

  pendingLatest.resolve(overviewPayload(LATEST))
  await new Promise((resolve) => setTimeout(resolve, 20))
  fireEvent.click(screen.getByRole('button', { name: '最新' }))
  await waitForTerminalReady(LATEST, '4 bars')
  expect(panel('overview').textContent).toContain('3200.50')
  expect(latestOverviewCallCount()).toBe(1)
})

test('N02 StrictMode 双 setup + 快速卸载重挂：不死锁、重复请求与旧响应隔离', async () => {
  const first = renderTerminal('/terminal', { strict: true })
  await waitForTerminalReady(LATEST, '4 bars')
  expect(latestOverviewCallCount()).toBe(1)
  expect(mocks.dates).toHaveBeenCalledTimes(1)
  expect(panel('overview').textContent).toContain('3200.50')
  first.unmount()

  const slow = deferred<MarketOverview>()
  let call = 0
  mocks.overview.mockReset()
  mocks.overview.mockImplementation((date?: string | null) => {
    if (date === null || date === undefined) {
      call += 1
      return call === 1 ? slow.promise : Promise.resolve(overviewPayload(LATEST))
    }
    return Promise.resolve(overviewPayload(date))
  })
  const view = renderTerminal()
  await waitFor(() => expect(call).toBe(1))
  view.unmount()
  const view2 = renderTerminal()
  await waitForTerminalReady(LATEST, '4 bars')
  expect(call).toBe(2)
  slow.resolve(overviewPayload(LATEST))
  await new Promise((resolve) => setTimeout(resolve, 20))
  expect(panel('overview').textContent).toContain('3200.50')
  view2.unmount()
})

test('N03 旧 D1 与新 D2 results 反序/重试：显式刷新重新验证列表+overview，旧响应不覆盖', async () => {
  const oldRanking = deferred<SectorRanking>()
  let latestCall = 0
  mocks.dates.mockResolvedValueOnce([D0, D1])
  mocks.note.mockRejectedValue(new Error('note boom'))
  mocks.overview.mockImplementation((date?: string | null) => {
    if (date === null || date === undefined) {
      latestCall += 1
      return Promise.resolve(overviewPayload(latestCall === 1 ? D1 : LATEST))
    }
    return Promise.resolve(overviewPayload(date))
  })
  mocks.sectorRanking.mockImplementation((_taxonomy: string, date?: string | null) => {
    if (date === D1) return oldRanking.promise
    return Promise.resolve(rankingPayload(date || LATEST))
  })
  renderTerminal()
  await waitForTerminalReady(D1, '3 bars')
  expect(panel('overview').textContent).toContain('3150.50')
  expect(panel('heatmap').textContent).toContain(`正在载入 ${D1} 板块热力图`)

  // 新交易日出现：列表扩展到 LATEST，无参 overview 返回 LATEST
  mocks.dates.mockResolvedValue([D0, D1, LATEST])
  fireEvent.click(screen.getByRole('button', { name: '重试全部面板' }))
  await waitFor(() => expect(panel('overview').textContent).toContain('3200.50'))
  await waitFor(() => expect(panel('overview').textContent).toContain(`数据日 ${LATEST}`))
  await waitFor(() => expect(panel('heatmap').textContent).toContain('+1.50%'))
  expect(latestCall).toBe(2)
  expect(mocks.dates).toHaveBeenCalledTimes(2)

  // 旧 D1 结果迟到：不得覆盖 D2
  oldRanking.resolve(rankingPayload(D1))
  await new Promise((resolve) => setTimeout(resolve, 30))
  expect(panel('heatmap').textContent).toContain('+1.50%')
  expect(panel('heatmap').textContent).not.toContain('+2.50%')
  expect(panel('overview').textContent).toContain('3200.50')
  expect(panel('overview').textContent).not.toContain('3150.50')
})

test('N04 最新列表扩展到新交易日后显式刷新：overview/RPS/自选一致，旧缓存不冒充最新', async () => {
  let latestCall = 0
  mocks.dates.mockResolvedValueOnce([D0, D1])
  mocks.note.mockRejectedValue(new Error('note boom'))
  mocks.overview.mockImplementation((date?: string | null) => {
    if (date === null || date === undefined) {
      latestCall += 1
      return Promise.resolve(overviewPayload(latestCall === 1 ? D1 : LATEST))
    }
    return Promise.resolve(overviewPayload(date))
  })
  mocks.rpsBoard.mockImplementation(async () => rpsPayload(latestCall === 1 ? D1 : LATEST))
  mocks.watchRows = [
    { code: '600000', name: '合成银行', latest_date: D1, close: 10.5, pct_chg: 1.2, tags: null, note: null, added_at: '2026-11-01' },
  ]
  mocks.refreshWatchlist.mockImplementation(async () => {
    mocks.watchRows = [
      { code: '600000', name: '合成银行', latest_date: LATEST, close: 12.34, pct_chg: 2.5, tags: null, note: null, added_at: '2026-11-01' },
    ]
  })
  renderTerminal()
  await waitForTerminalReady(D1, '3 bars')
  expect(panel('overview').textContent).toContain('3150.50')
  await waitFor(() => expect(panel('bottom').textContent).toContain('10.50'))
  expect(panel('bottom').textContent).toContain(D1)

  mocks.dates.mockResolvedValue([D0, D1, LATEST])
  fireEvent.click(screen.getByRole('button', { name: '重试全部面板' }))
  await waitFor(() => expect(panel('overview').textContent).toContain('3200.50'))
  await waitFor(() => expect(panel('overview').textContent).toContain(`数据日 ${LATEST}`))
  expect(latestCall).toBe(2)
  expect(mocks.refreshWatchlist).toHaveBeenCalled()
  await waitFor(() => expect(panel('bottom').textContent).toContain('12.34'))
  expect(panel('bottom').textContent).toContain(LATEST)
  expect(panel('bottom').textContent).not.toContain('10.50')

  fireEvent.click(screen.getByRole('button', { name: '全市场 RPS' }))
  await screen.findByText(new RegExp(`快照交易日 ${LATEST}（与复盘日一致）`))
  expect(panel('bottom').textContent).toContain('600000')
  expect(mocks.rpsBoard.mock.calls.length).toBeGreaterThanOrEqual(2)
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('N05 历史直达/退出与浏览器前进后退：不下死锁、无 stale、0 非 GET', async () => {
  renderTerminal('/terminal', { entries: ['/terminal', `/terminal?date=${D1}`], initialIndex: 1 })
  await waitForTerminalReady(D1, '3 bars')
  expect(latestOverviewCallCount()).toBe(0)
  expect(panel('overview').textContent).toContain('3150.50')

  fireEvent.click(screen.getByTestId('nav-back'))
  await waitForTerminalReady(LATEST, '4 bars')
  expect(latestOverviewCallCount()).toBe(1)
  expect(panel('overview').textContent).toContain('3200.50')

  fireEvent.click(screen.getByTestId('nav-forward'))
  await waitForTerminalReady(D1, '3 bars')
  expect(panel('overview').textContent).toContain('3150.50')
  expect(panel('overview').textContent).not.toContain('3200.50')
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('N06 双显式日期切换：最早 layout commit 与连续 MutationObserver 均无旧数据/旧 tooltip', async () => {
  const pendingOverview = deferred<MarketOverview>()
  const pendingBreadth = deferred<AdvanceDecline>()
  const pendingRanking = deferred<SectorRanking>()
  const pendingRotation = deferred<SectorRotation>()
  const pendingTrend = deferred<ResearchTrendOut>()
  const pendingBroken = deferred<LimitPool>()
  const pendingDown = deferred<LimitPool>()
  const pendingNote = deferred<ReviewNote>()
  mocks.overview.mockImplementation((date?: string | null) => (date === D0 ? pendingOverview.promise : Promise.resolve(overviewPayload(date || D1))))
  mocks.advanceDecline.mockImplementation((date?: string | null) => (date === D0 ? pendingBreadth.promise : Promise.resolve(advancePayload(date || D1))))
  mocks.sectorRanking.mockImplementation((_t: string, date?: string | null) => (date === D0 ? pendingRanking.promise : Promise.resolve(rankingPayload(date || D1))))
  mocks.sectorRotation.mockImplementation((_t: string, _o: unknown, date?: string | null) => (date === D0 ? pendingRotation.promise : Promise.resolve(rotationPayload(date || D1))))
  mocks.trend.mockImplementation((params: { date?: string | null }) => (params.date === D0 ? pendingTrend.promise : Promise.resolve(trendPayload(params.date || D1))))
  mocks.limitPool.mockImplementation((type: 'broken' | 'down', date?: string | null) => {
    if (date === D0) return type === 'broken' ? pendingBroken.promise : pendingDown.promise
    return Promise.resolve(poolPayload(type, date || D1))
  })
  mocks.note.mockImplementation((date: string) => (date === D0 ? pendingNote.promise : Promise.resolve(notePayload(date))))

  renderTerminal(`/terminal?date=${D1}`)
  await waitForTerminalReady(D1, '3 bars')
  fireEvent.click(screen.getByRole('button', { name: '研究结果' }))
  await waitFor(() => expect(panel('bottom').textContent).toContain('F05 历史时点可得性未证实'))
  expect(panel('bottom').querySelector('[data-bottom-trend-pit-blocked]')).not.toBeNull()
  expect(panel('bottom').textContent).not.toContain(`合成电池-${D1}`)
  const board = panel('heatmap').querySelector<HTMLButtonElement>('[data-heat-board="BK001"]')
  expect(board).not.toBeNull()
  fireEvent.mouseEnter(board!)
  await waitFor(() => expect(panel('heatmap').querySelector('[role="tooltip"]')?.textContent).toContain(D1))
  const oldTooltip = `芯片 · ${D1} · 涨跌幅`

  const mutations: string[] = []
  const observer = new MutationObserver(() => {
    mutations.push(document.body.textContent ?? '')
  })
  observer.observe(document.body, { childList: true, subtree: true, characterData: true })
  commitSnapshots.length = 0
  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D0 } })

  const firstCommit = commitSnapshots.find((item) => item.search.includes(D0))
  expect(firstCommit).toBeTruthy()
  const firstText = firstCommit!.text
  const oldMarkers = ['3150.50', `合成电池-${D1}`, `合成市场观点-${D1}`, `合成炸板-${D1}`, `合成跌停-${D1}`, oldTooltip]
  expect(firstText).toContain(`复盘交易日 ${D0}`)
  expect(firstText).toContain(`正在载入 ${D0} 市场总览`)
  expect(firstText).toContain('页面加载 —')
  for (const marker of oldMarkers) expect(firstText).not.toContain(marker)
  expect(firstText).toContain('2 bars 2026-11-02..2026-11-03')

  await new Promise((resolve) => setTimeout(resolve, 40))
  observer.disconnect()
  for (const text of mutations) {
    for (const marker of oldMarkers) expect(text).not.toContain(marker)
  }

  await act(async () => {
    pendingOverview.resolve(overviewPayload(D0))
    pendingBreadth.resolve(advancePayload(D0))
    pendingRanking.resolve(rankingPayload(D0))
    pendingRotation.resolve(rotationPayload(D0))
    pendingTrend.resolve(trendPayload(D0))
    pendingBroken.resolve(poolPayload('broken', D0))
    pendingDown.resolve(poolPayload('down', D0))
    pendingNote.resolve(notePayload(D0))
  })
  await waitFor(() => expect(panel('overview').textContent).toContain('3100.25'))
  expect(panel('overview').textContent).toContain(`数据日 ${D0}`)
  expect(panel('trend').textContent).toContain(`复盘日 ${D0}`)
  expect(panel('trend').textContent).toContain('F05 历史时点可得性未证实')
  expect(panel('trend').querySelectorAll('[data-trend-row]').length).toBe(0)
  expect(panel('bottom').textContent).toContain(`复盘日 ${D0}`)
  expect(panel('bottom').textContent).not.toContain(`合成电池-${D0}`)
  expect(panel('heatmap').querySelector('[role="tooltip"]')).toBeNull()
  expect(panel('kline').textContent).toContain(`截止 ${D0}`)
  expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe('2026-11-02,2026-11-03')
})

test('N07 D1→D2→D3→D1 反序响应：终态只呈现最后一次选择', async () => {
  const d1Overview = deferred<MarketOverview>()
  const d1Trend = deferred<ResearchTrendOut>()
  const d2Overview = deferred<MarketOverview>()
  const d2Trend = deferred<ResearchTrendOut>()
  mocks.overview.mockImplementation((date?: string | null) => {
    if (date === D1) return d1Overview.promise
    if (date === LATEST) return d2Overview.promise
    return Promise.resolve(overviewPayload(date || D0))
  })
  mocks.trend.mockImplementation((params: { date?: string | null }) => {
    if (params.date === D1) return d1Trend.promise
    if (params.date === LATEST) return d2Trend.promise
    return Promise.resolve(trendPayload(params.date || D0))
  })
  renderTerminal(`/terminal?date=${D0}`)
  await waitForTerminalReady(D0, '2 bars')

  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D1 } })
  await waitFor(() => expect(mocks.overview).toHaveBeenLastCalledWith(D1))
  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: LATEST } })
  await waitFor(() => expect(mocks.overview).toHaveBeenLastCalledWith(LATEST))

  d2Overview.resolve(overviewPayload(LATEST))
  d2Trend.resolve(trendPayload(LATEST))
  await waitFor(() => expect(panel('overview').textContent).toContain('3200.50'))
  // 显式日期（即使等于最新交易日）仍为历史回放：F05 未证实 → 隐藏趋势结论，只保留复盘日标识
  await waitFor(() => expect(panel('trend').textContent).toContain(`复盘日 ${LATEST}`))
  expect(panel('trend').querySelectorAll('[data-trend-row]').length).toBe(0)

  d1Overview.resolve(overviewPayload(D1))
  d1Trend.resolve(trendPayload(D1))
  await new Promise((resolve) => setTimeout(resolve, 30))
  expect(panel('overview').textContent).toContain('3200.50')
  expect(panel('overview').textContent).not.toContain('3150.50')
  expect(panel('trend').textContent).toContain(`复盘日 ${LATEST}`)
  expect(panel('trend').textContent).not.toContain(`复盘日 ${D1}`)

  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D0 } })
  await waitForTerminalReady(D0, '2 bars')
  expect(panel('overview').textContent).toContain('3100.25')
  expect(panel('trend').textContent).toContain(`复盘日 ${D0}`)
  expect(panel('trend').textContent).not.toContain(`合成电池-${D0}`)
})

test('N08 无效日期、历史返回/浏览器导航：不隐藏为旧值、不请求面板', async () => {
  const invalid = renderTerminal('/terminal', {
    entries: [`/terminal?date=${D0}`, '/terminal?date=2026-02-30'],
    initialIndex: 1,
  })
  await screen.findByText(/URL 日期格式无效/)
  expect(document.querySelectorAll('[data-terminal-panel]').length).toBe(0)
  expect(document.body.textContent).not.toContain('3100.25')
  expect(latestOverviewCallCount()).toBe(0)
  fireEvent.click(screen.getByTestId('nav-back'))
  await waitForTerminalReady(D0, '2 bars')
  expect(panel('overview').textContent).toContain('3100.25')
  invalid.unmount()

  vi.clearAllMocks()
  installDefaultMocks()
  mocks.watchRows = watchlistPayload()
  mocks.watchLoading = false
  mocks.watchError = null
  mocks.refreshWatchlist.mockResolvedValue(undefined)
  const view = renderTerminal(`/terminal?date=${D0}`)
  await waitForTerminalReady(D0, '2 bars')
  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: '2026-11-07' } })
  await screen.findByText(/不是可用交易日/)
  expect(document.querySelectorAll('[data-terminal-panel]').length).toBe(0)
  expect(document.body.textContent).not.toContain('3100.25')
  expect(mocks.overview.mock.calls.every((c) => c[0] !== '2026-11-07')).toBe(true)
  fireEvent.click(screen.getByRole('button', { name: `选择前一有效交易日 ${LATEST}` }))
  await waitForTerminalReady(LATEST, '4 bars')
  expect(panel('overview').textContent).toContain('3200.50')
  expect(latestOverviewCallCount()).toBe(0)
  view.unmount()
})

test('N09 热图悬停/键盘焦点切日后旧 tooltip 不复活；新日期可正常悬停', async () => {
  const pendingRanking = deferred<SectorRanking>()
  mocks.sectorRanking.mockImplementation((_t: string, date?: string | null) =>
    date === D0 ? pendingRanking.promise : Promise.resolve(rankingPayload(date || D1)),
  )
  renderTerminal(`/terminal?date=${D1}`)
  await waitForTerminalReady(D1, '3 bars')
  const board = panel('heatmap').querySelector<HTMLButtonElement>('[data-heat-board="BK001"]')
  expect(board).not.toBeNull()
  act(() => {
    board!.focus()
  })
  fireEvent.focus(board!)
  fireEvent.mouseEnter(board!)
  await waitFor(() => expect(panel('heatmap').querySelector('[role="tooltip"]')?.textContent).toContain(D1))

  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D0 } })
  await waitFor(() => expect(panel('heatmap').textContent).toContain(`正在载入 ${D0} 板块热力图`))
  expect(panel('heatmap').querySelector('[role="tooltip"]')).toBeNull()
  await act(async () => {
    pendingRanking.resolve(rankingPayload(D0))
  })
  await waitFor(() => expect(panel('heatmap').textContent).toContain('+3.50%'))
  expect(panel('heatmap').querySelector('[role="tooltip"]')).toBeNull()
  expect(panel('heatmap').textContent).not.toContain(`芯片 · ${D1}`)

  const nextBoard = panel('heatmap').querySelector<HTMLButtonElement>('[data-heat-board="BK001"]')
  expect(nextBoard).not.toBeNull()
  fireEvent.mouseEnter(nextBoard!)
  await waitFor(() => expect(panel('heatmap').querySelector('[role="tooltip"]')?.textContent).toContain(D0))
})

test('N10 RPS 最新→历史→未确认最新：旧快照全程不泄出，不额外请求', async () => {
  let latestCall = 0
  const baseRps = rpsPayload(LATEST)
  const markedRps = {
    ...baseRps,
    rows: [{ ...baseRps.rows[0], code: 'RPSMARK', name: 'RPS旧快照' }],
  }
  mocks.note.mockRejectedValue(new Error('note boom'))
  mocks.overview.mockImplementation((date?: string | null) => {
    if (date === null || date === undefined) {
      latestCall += 1
      return Promise.resolve(overviewPayload(latestCall === 1 ? LATEST : D1))
    }
    return Promise.resolve(overviewPayload(date))
  })
  mocks.rpsBoard.mockResolvedValue(markedRps)
  renderTerminal()
  await waitForTerminalReady(LATEST, '4 bars')
  fireEvent.click(screen.getByRole('button', { name: '全市场 RPS' }))
  await screen.findByText(/快照交易日 2026-11-05（与复盘日一致）/)
  expect(panel('bottom').textContent).toContain('RPS旧快照')
  expect(mocks.rpsBoard).toHaveBeenCalledTimes(1)

  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: D0 } })
  await waitForTerminalReady(D0, '2 bars')
  expect(panel('bottom').textContent).not.toContain('RPS旧快照')
  expect(panel('bottom').textContent).not.toContain('RPS50')
  expect(mocks.rpsBoard).toHaveBeenCalledTimes(1)

  fireEvent.click(screen.getByRole('button', { name: '最新' }))
  await waitForTerminalReady(LATEST, '4 bars')
  await screen.findByText(/快照交易日 2026-11-05（与复盘日一致）/)
  expect(panel('bottom').textContent).toContain('RPS旧快照')

  fireEvent.click(screen.getByRole('button', { name: '重试全部面板' }))
  await screen.findByText(/最新完整交易日未确认：交易日列表最新 2026-11-05 与市场总览返回日 2026-11-04 不一致/)
  await waitFor(() => expect(panel('overview').textContent).toContain('3150.50'))
  expect(panel('bottom').textContent).not.toContain('RPS旧快照')
  expect(panel('bottom').textContent).not.toContain('RPSMARK')
  expect(panel('bottom').textContent).not.toContain('RPS50')
  expect(panel('bottom').textContent).not.toContain('快照交易日 2026-11-05')
  expect(mocks.rpsBoard).toHaveBeenCalledTimes(1)
})

test('N11 未确认最新（dates D2 / overview D1）：当前口径入口全部阻断且无静默跳转', async () => {
  mocks.overview.mockImplementation((date?: string | null) =>
    Promise.resolve(overviewPayload(date === null || date === undefined ? D1 : date)),
  )
  renderTerminal()
  await screen.findByText(/最新完整交易日未确认：交易日列表最新 2026-11-05 与市场总览返回日 2026-11-04 不一致/)
  await waitForTerminalReady(D1, '3 bars')
  expectResearchBlocked()

  const klinePanel = panel('kline')
  expect(within(klinePanel).queryByRole('link', { name: '打开完整个股详情' })).toBeNull()
  expect(within(klinePanel).queryByRole('link', { name: '个股分析' })).toBeNull()
  const explicitLinks = within(klinePanel).getAllByRole('link', { name: /明确离开当前复盘/ })
  expect(explicitLinks).toHaveLength(2)
  expect(explicitLinks[0].getAttribute('data-explicit-leave-context')).toBe('true')
  expect(explicitLinks[0].textContent).toContain('非复盘日口径')
  expect(klinePanel.textContent).toContain('最新完整交易日未确认')
  expect(panel('trend').textContent).toContain('最新交易日未确认')

  const trendPanel = panel('trend')
  fireEvent.click(within(trendPanel).getAllByText('研')[0])
  fireEvent.keyDown(within(trendPanel).getAllByText('研')[0], { key: 'Enter' })
  expect(mocks.openStockResearch).not.toHaveBeenCalled()
  fireEvent.click(within(trendPanel).getByRole('button', { name: /^300750/ }))
  await waitFor(() => expect(screen.getByTestId('location').textContent).toContain('code=300750'))
  expect(mocks.openStockResearch).not.toHaveBeenCalled()
  expect(document.querySelectorAll('button[aria-label^="快速研究"]').length).toBe(0)

  expect(mocks.rpsBoard).not.toHaveBeenCalled()
  expect(mocks.syncStock).not.toHaveBeenCalled()
  expect(mocks.refreshWatchlist).not.toHaveBeenCalled()
})

test('N11b 非确认最新/历史上下文会关闭已打开的研究抽屉', async () => {
  mocks.researchOpen = true
  mocks.overview.mockImplementation((date?: string | null) =>
    Promise.resolve(overviewPayload(date === null || date === undefined ? D1 : date)),
  )
  renderTerminal()
  await waitFor(() => expect(mocks.closeStockResearch).toHaveBeenCalled())
})

test('N12 未确认最新全覆盖：dates 失败/空、overview 失败/非法 → 入口仍阻断', async () => {
  // 1) dates 失败
  mocks.dates.mockRejectedValue(new Error('dates boom'))
  const first = renderTerminal()
  await screen.findByText(/最新完整交易日未确认：交易日列表不可用（dates boom）/)
  await waitForTerminalReady(LATEST, '4 bars')
  expectResearchBlocked()
  expect(panel('bottom').textContent).not.toContain('10.50')
  expect(mocks.rpsBoard).not.toHaveBeenCalled()
  first.unmount()

  // 2) dates 空列表
  vi.clearAllMocks()
  installDefaultMocks()
  mocks.watchRows = watchlistPayload()
  mocks.watchLoading = false
  mocks.watchError = null
  mocks.refreshWatchlist.mockResolvedValue(undefined)
  mocks.dates.mockResolvedValue([])
  const second = renderTerminal()
  await screen.findByText(/最新完整交易日未确认：交易日列表为空/)
  await waitForTerminalReady(LATEST, '4 bars')
  expectResearchBlocked()
  expect(mocks.rpsBoard).not.toHaveBeenCalled()
  second.unmount()

  // 3) overview(null) 失败 → 按 dates 最新回退但未确认
  vi.clearAllMocks()
  installDefaultMocks()
  mocks.watchRows = watchlistPayload()
  mocks.watchLoading = false
  mocks.watchError = null
  mocks.refreshWatchlist.mockResolvedValue(undefined)
  mocks.overview.mockImplementation((date?: string | null) => {
    if (date === null || date === undefined) return Promise.reject(new Error('ov boom'))
    return Promise.resolve(overviewPayload(date))
  })
  const third = renderTerminal()
  await screen.findByText(/最新完整交易日未确认：市场总览最新取数失败（ov boom）/)
  await waitForTerminalReady(LATEST, '4 bars')
  expectResearchBlocked()
  expect(mocks.rpsBoard).not.toHaveBeenCalled()
  third.unmount()

  // 4) overview(null) 返回非法 trade_date → 未确认
  vi.clearAllMocks()
  installDefaultMocks()
  mocks.watchRows = watchlistPayload()
  mocks.watchLoading = false
  mocks.watchError = null
  mocks.refreshWatchlist.mockResolvedValue(undefined)
  mocks.overview.mockImplementation((date?: string | null) => {
    if (date === null || date === undefined) {
      return Promise.resolve({ ...overviewPayload(LATEST), trade_date: 'not-a-date', indexes: [], sentiment: null })
    }
    return Promise.resolve(overviewPayload(date))
  })
  const fourth = renderTerminal()
  await screen.findByText(/最新完整交易日未确认：市场总览未返回有效交易日/)
  await waitForTerminalReady(LATEST, '4 bars')
  expectResearchBlocked()
  expect(mocks.rpsBoard).not.toHaveBeenCalled()
  fourth.unmount()
})

test('N13 显式历史（含日期==最新）阻断、已确认最新恢复操作、未确认恢复路径', async () => {
  const view = renderTerminal(`/terminal?date=${LATEST}`)
  await waitForTerminalReady(LATEST, '4 bars')
  expect(latestOverviewCallCount()).toBe(0)
  expectResearchBlocked()
  expect(within(panel('kline')).getByRole('link', { name: '退出历史回放，查看最新个股详情' }).getAttribute('href')).toBe('/stock/600000')

  fireEvent.click(within(panel('kline')).getByRole('button', { name: '清除日期回到最新' }))
  await waitFor(() => expect(screen.getByTestId('location').textContent).not.toContain('date='))
  await waitForTerminalReady(LATEST, '4 bars')
  expect(latestOverviewCallCount()).toBe(1)
  expect(document.querySelectorAll('button[aria-label^="快速研究"]').length).toBeGreaterThan(0)
  expect(panel('kline').textContent).toContain('打开完整个股详情')
  fireEvent.click(within(panel('trend')).getByRole('button', { name: '快速研究 300750' }))
  expect(mocks.openStockResearch).toHaveBeenCalledWith('300750', { asOfDate: LATEST, tab: undefined })
  expect(mocks.closeStockResearch).not.toHaveBeenCalled()
  view.unmount()

  // 恢复路径：未确认 → 点击“重新确认最新交易日” → 数据对齐后入口恢复
  vi.clearAllMocks()
  installDefaultMocks()
  mocks.watchRows = watchlistPayload()
  mocks.watchLoading = false
  mocks.watchError = null
  mocks.refreshWatchlist.mockResolvedValue(undefined)
  mocks.closeStockResearch.mockReset()
  let latestCall = 0
  mocks.overview.mockImplementation((date?: string | null) => {
    if (date === null || date === undefined) {
      latestCall += 1
      return Promise.resolve(overviewPayload(latestCall === 1 ? D1 : LATEST))
    }
    return Promise.resolve(overviewPayload(date))
  })
  const view2 = renderTerminal()
  await screen.findAllByText(/最新完整交易日未确认/)
  await waitForTerminalReady(D1, '3 bars')
  expectResearchBlocked()
  fireEvent.click(within(panel('kline')).getByRole('button', { name: '重新确认最新交易日' }))
  await waitFor(() => expect(latestCall).toBe(2))
  await waitForTerminalReady(LATEST, '4 bars')
  expect(document.querySelectorAll('button[aria-label^="快速研究"]').length).toBeGreaterThan(0)
  expect(panel('kline').textContent).toContain('打开完整个股详情')
  expect(panel('overview').textContent).toContain('3200.50')
  view2.unmount()
})

test('N18 周/月周期完整性未验证：周中/月末尾柱标注可能未完成，不声称不含未完成周期', async () => {
  const weekly = [dailyRow('2026-10-23'), dailyRow('2026-10-30'), dailyRow('2026-11-04'), dailyRow('2026-11-06')]
  const monthly = [dailyRow('2026-09-30'), dailyRow('2026-10-30'), dailyRow('2026-11-04')]
  mocks.stockDaily.mockImplementation(async (_code: string, query: { period?: string }) =>
    query.period === 'week' ? weekly : query.period === 'month' ? monthly : [dailyRow(D0)],
  )
  renderTerminal(`/terminal?date=${D1}&workspace=kline`)
  await waitForTerminalReady(D1, '1 bars')

  fireEvent.click(screen.getByRole('radio', { name: '周K' }))
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledWith('600000', expect.objectContaining({ period: 'week' })))
  await waitFor(() =>
    expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe('2026-10-23,2026-10-30,2026-11-04'),
  )
  const weekText = panel('kline').textContent ?? ''
  expect(weekText).toContain(`按当前数据库聚合返回柱最后日期 ≤ ${D1} 筛选`)
  expect(weekText).toContain('周期完整性未验证')
  expect(weekText).not.toContain('不含未完成周期')
  expect(weekText).toContain('尾柱（2026-11-04）可能未完成')
  expect(weekText).toContain('已过滤 1 根晚于复盘日的周期柱')
  expect(weekText).toContain('复权锚定当前数据库')
  expect(screen.getByTestId('kline-chart').textContent).not.toContain('2026-11-06')
  expect(mocks.syncStock).not.toHaveBeenCalled()

  fireEvent.click(screen.getByRole('radio', { name: '月K' }))
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledWith('600000', expect.objectContaining({ period: 'month' })))
  await waitFor(() =>
    expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe('2026-09-30,2026-10-30,2026-11-04'),
  )
  expect(panel('kline').textContent).toContain('尾柱（2026-11-04）可能未完成')
  expect(panel('kline').textContent).not.toContain('不含未完成周期')
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('N19 节假日/跨年/跨月/未知日历：历史周月可研究，不把周五当唯一完整周期', async () => {
  mocks.dates.mockResolvedValue(['2025-12-26', '2025-12-31', '2026-01-02', '2026-01-15', '2026-01-30'])
  mocks.stockDaily.mockResolvedValue([
    dailyRow('2025-12-26'),
    dailyRow('2025-12-31'),
    dailyRow('2026-01-02'),
    dailyRow('2026-01-09'),
    dailyRow('2026-01-15'),
  ])
  renderTerminal('/terminal?date=2026-01-02&workspace=kline')
  await waitForTerminalReady('2026-01-02', '3 bars')
  fireEvent.click(screen.getByRole('radio', { name: '周K' }))
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledWith('600000', expect.objectContaining({ period: 'week' })))
  await waitFor(() =>
    expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe('2025-12-26,2025-12-31,2026-01-02'),
  )
  const crossYear = panel('kline').textContent ?? ''
  expect(crossYear).toContain('周期完整性未验证')
  expect(crossYear).not.toContain('不含未完成周期')
  expect(crossYear).toContain('尾柱（2026-01-02）可能未完成')
  expect(screen.getByTestId('kline-chart').textContent).not.toContain('2026-01-09')

  fireEvent.change(screen.getByLabelText('复盘交易日'), { target: { value: '2026-01-15' } })
  await waitFor(() => expect(panel('overview').textContent).toContain('数据日 2026-01-15'))
  fireEvent.click(screen.getByRole('radio', { name: '月K' }))
  await waitFor(() =>
    expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe(
      '2025-12-26,2025-12-31,2026-01-02,2026-01-09,2026-01-15',
    ),
  )
  const crossMonth = panel('kline').textContent ?? ''
  expect(crossMonth).toContain('周期完整性未验证')
  expect(crossMonth).not.toContain('不含未完成周期')
  expect(crossMonth).toContain('尾柱（2026-01-15）可能未完成')
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('N20 周/月三复权与成交量：参数正确、未来柱过滤、空返回空态、持续 0 sync POST', async () => {
  mocks.stockDaily.mockResolvedValue([dailyRow('2026-10-23'), dailyRow('2026-10-30'), dailyRow('2026-11-06')])
  renderTerminal(`/terminal?date=${D1}&workspace=kline`)
  await waitForTerminalReady(D1, '2 bars')
  fireEvent.click(screen.getByRole('radio', { name: '周K' }))
  await waitFor(() =>
    expect(mocks.stockDaily).toHaveBeenCalledWith('600000', expect.objectContaining({ period: 'week', fq: 'qfq', volAdjust: true })),
  )
  await waitFor(() => expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe('2026-10-23,2026-10-30'))

  const fqSeq: [RegExp, string][] = [
    [/向后复权/, 'hfq'],
    [/除权\(不复权\)/, 'none'],
  ]
  for (const [name, fq] of fqSeq) {
    fireEvent.click(screen.getByTitle('复权方式（Ctrl+Q 向前复权 / Ctrl+B 向后复权）'))
    fireEvent.click(screen.getByRole('menuitemradio', { name }))
    await waitFor(() => expect(mocks.stockDaily).toHaveBeenLastCalledWith('600000', expect.objectContaining({ period: 'week', fq })))
    await waitFor(() => expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe('2026-10-23,2026-10-30'))
    expect(mocks.syncStock).not.toHaveBeenCalled()
  }

  // 成交量复权独立开关：关闭后产生新的 GET 参数（volAdjust=false）；再切回复权也过滤未来柱
  fireEvent.click(screen.getByTitle('复权方式（Ctrl+Q 向前复权 / Ctrl+B 向后复权）'))
  fireEvent.click(screen.getByRole('menuitemcheckbox', { name: /成交量复权/ }))
  await waitFor(() =>
    expect(mocks.stockDaily).toHaveBeenLastCalledWith('600000', expect.objectContaining({ period: 'week', fq: 'none', volAdjust: false })),
  )
  fireEvent.click(screen.getByTitle('复权方式（Ctrl+Q 向前复权 / Ctrl+B 向后复权）'))
  fireEvent.click(screen.getByRole('menuitemradio', { name: /向前复权/ }))
  await waitFor(() =>
    expect(mocks.stockDaily).toHaveBeenLastCalledWith('600000', expect.objectContaining({ period: 'week', fq: 'qfq', volAdjust: false })),
  )
  await waitFor(() => expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe('2026-10-23,2026-10-30'))

  mocks.stockDaily.mockResolvedValue([dailyRow('2026-09-30'), dailyRow('2026-11-04'), dailyRow('2026-12-31')])
  fireEvent.click(screen.getByRole('radio', { name: '月K' }))
  await waitFor(() => expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe('2026-09-30,2026-11-04'))
  expect(panel('kline').textContent).toContain('已过滤 1 根晚于复盘日的周期柱')
  expect(panel('kline').textContent).not.toContain('不含未完成周期')

  resetReadonlyKlineCache()
  mocks.stockDaily.mockResolvedValue([])
  fireEvent.click(screen.getByRole('radio', { name: '周K' }))
  await waitFor(() => expect(panel('kline').textContent).toContain('之前没有可用周期柱'))
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

// ============================================================================
// R5.2-RC 末端收口：RC-01 真实页面 K 线刷新 / RC-02 同账户重登缓存生命周期
// ============================================================================

test('RC01a 真实终端 K 线首次失败后点击页面“刷新K线”重试成功（GET 参数一致，0 sync）', async () => {
  resetReadonlyKlineCache()
  mocks.stockDaily
    .mockRejectedValueOnce(new Error('kline boom'))
    .mockResolvedValueOnce([
      dailyRow('2026-11-02'),
      dailyRow(D0),
      dailyRow(D1),
      { ...dailyRow(LATEST), close: 22.22 },
    ])
  renderTerminal()
  await waitFor(() => expect(panel('kline').textContent).toContain('kline boom'))
  const button = within(panel('kline')).getByRole('button', { name: '刷新K线' })
  expect(button.tagName).toBe('BUTTON')
  act(() => {
    button.focus()
  })
  expect(document.activeElement).toBe(button)
  expect(button.getAttribute('disabled')).toBeNull()

  fireEvent.click(button)
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledTimes(2))
  expect(mocks.stockDaily.mock.calls[1]).toEqual(mocks.stockDaily.mock.calls[0])
  expect(mocks.stockDaily.mock.calls[0][1]).toEqual(
    expect.objectContaining({ days: 250, fq: 'qfq', volAdjust: true, period: 'day' }),
  )
  await waitFor(() =>
    expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe(`2026-11-02,${D0},${D1},${LATEST}`),
  )
  expect(screen.getByTestId('kline-chart').getAttribute('data-closes')).toContain('22.22')
  expect(panel('kline').textContent).not.toContain('kline boom')
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('RC01b 30s 缓存内数据变化：点击真实“刷新K线”绕过旧缓存出现新 marker', async () => {
  resetReadonlyKlineCache()
  mocks.stockDaily
    .mockResolvedValueOnce([dailyRow('2026-11-02'), dailyRow(D0)])
    .mockResolvedValueOnce([
      dailyRow('2026-11-02'),
      dailyRow(D0),
      dailyRow(D1),
      { ...dailyRow(LATEST), close: 33.33 },
    ])
  renderTerminal()
  await waitFor(() => expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe(`2026-11-02,${D0}`))
  expect(mocks.stockDaily).toHaveBeenCalledTimes(1)

  fireEvent.click(within(panel('kline')).getByRole('button', { name: '刷新K线' }))
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledTimes(2))
  await waitFor(() =>
    expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe(`2026-11-02,${D0},${D1},${LATEST}`),
  )
  expect(screen.getByTestId('kline-chart').getAttribute('data-closes')).toBe('10.4,10.4,10.4,33.33')
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('RC01c 历史复盘刷新仍按复盘日过滤：替换为新结果且不混入未来柱', async () => {
  resetReadonlyKlineCache()
  mocks.stockDaily
    .mockResolvedValueOnce([
      { ...dailyRow('2026-11-02'), close: 100 },
      { ...dailyRow(D0), close: 110 },
      { ...dailyRow(D1), close: 120 },
      { ...dailyRow(LATEST), close: 999 },
    ])
    .mockResolvedValueOnce([
      { ...dailyRow('2026-11-02'), close: 200 },
      { ...dailyRow(D0), close: 210 },
      { ...dailyRow(D1), close: 220 },
      { ...dailyRow('2026-11-06'), close: 88 },
      { ...dailyRow(LATEST), close: 99 },
    ])
  renderTerminal(`/terminal?date=${D1}&workspace=kline`)
  await waitForTerminalReady(D1, '3 bars')
  expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe(`2026-11-02,${D0},${D1}`)
  expect(screen.getByTestId('kline-chart').getAttribute('data-closes')).toBe('100,110,120')

  fireEvent.click(within(panel('kline')).getByRole('button', { name: '刷新K线' }))
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledTimes(2))
  await waitFor(() => expect(screen.getByTestId('kline-chart').getAttribute('data-closes')).toBe('200,210,220'))
  expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe(`2026-11-02,${D0},${D1}`)
  expect(panel('kline').textContent).toContain('已过滤 2 根晚于复盘日的日线')
  expect(screen.getByTestId('kline-chart').textContent).not.toContain('2026-11-06')
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('RC01d “重试全部面板”真实包含 K 线刷新（新 GET/新结果）且其他面板重试一致', async () => {
  resetReadonlyKlineCache()
  mocks.advanceDecline.mockRejectedValueOnce(new Error('breadth boom'))
  mocks.stockDaily
    .mockResolvedValueOnce([{ ...dailyRow('2026-11-02'), close: 10 }, { ...dailyRow(D0), close: 11 }])
    .mockResolvedValueOnce([
      { ...dailyRow('2026-11-02'), close: 10 },
      { ...dailyRow(D0), close: 11 },
      { ...dailyRow(D1), close: 44 },
    ])
  renderTerminal()
  await waitForTerminalReady(LATEST, '2 bars')
  expect(panel('breadth').textContent).toContain('breadth boom')
  expect(mocks.stockDaily).toHaveBeenCalledTimes(1)

  fireEvent.click(screen.getByRole('button', { name: '重试全部面板' }))
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledTimes(2))
  await waitFor(() => expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe(`2026-11-02,${D0},${D1}`))
  expect(screen.getByTestId('kline-chart').getAttribute('data-closes')).toContain('44')
  await waitFor(() => expect(panel('breadth').textContent).not.toContain('breadth boom'))
  expect(mocks.advanceDecline.mock.calls.length).toBeGreaterThanOrEqual(2)
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('RC02a 同账户退出/卸载后 TTL 内重进：新会话重新取数，旧在途不写新会话', async () => {
  resetReadonlyKlineCache()
  const oldRequest = deferred<StockDailyRow[]>()
  const newRequest = deferred<StockDailyRow[]>()
  mocks.stockDaily.mockReturnValueOnce(oldRequest.promise).mockReturnValueOnce(newRequest.promise)
  const first = renderTerminal()
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledTimes(1))
  first.unmount()
  // 终端离场清理在下一宏任务生效（StrictMode 安全延迟）
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 10))
  })

  const second = renderTerminal()
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledTimes(2))
  await act(async () => {
    newRequest.resolve([
      dailyRow('2026-11-02'),
      dailyRow(D0),
      dailyRow(D1),
      { ...dailyRow(LATEST), close: 55.55 },
    ])
  })
  await waitFor(() =>
    expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe(`2026-11-02,${D0},${D1},${LATEST}`),
  )
  await act(async () => {
    oldRequest.resolve([dailyRow('2026-11-02'), { ...dailyRow(D0), close: 9.99 }])
  })
  await new Promise((resolve) => setTimeout(resolve, 25))
  expect(screen.getByTestId('kline-chart').getAttribute('data-closes')).toContain('55.55')
  expect(screen.getByTestId('kline-chart').getAttribute('data-dates')).toBe(`2026-11-02,${D0},${D1},${LATEST}`)
  expect(screen.getByTestId('kline-chart').getAttribute('data-closes')).not.toContain('9.99')
  second.unmount()
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('RC02b 身份 A→B 切换：旧 A 在途不覆盖 B，新会话重新取数', async () => {
  resetReadonlyKlineCache()
  const pendingA = deferred<StockDailyRow[]>()
  const pendingB = deferred<StockDailyRow[]>()
  mocks.stockDaily.mockReturnValueOnce(pendingA.promise).mockReturnValueOnce(pendingB.promise)
  mocks.currentMe = { id: 1, username: '合成A' }
  renderTerminal()
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledTimes(1))

  mocks.currentMe = { id: 2, username: '合成B' }
  fireEvent.click(screen.getByRole('button', { name: '切换到浅色模式' }))
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledTimes(2))
  await act(async () => {
    pendingB.resolve([dailyRow('2026-11-02'), { ...dailyRow(D0), close: 77.77 }])
  })
  await waitFor(() => expect(screen.getByTestId('kline-chart').getAttribute('data-closes')).toContain('77.77'))
  await act(async () => {
    pendingA.resolve([dailyRow('2026-11-02'), { ...dailyRow(D0), close: 11.11 }])
  })
  await new Promise((resolve) => setTimeout(resolve, 25))
  expect(screen.getByTestId('kline-chart').getAttribute('data-closes')).toContain('77.77')
  expect(screen.getByTestId('kline-chart').getAttribute('data-closes')).not.toContain('11.11')
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('RC02b2 同会话工作区/换肤切换仍命中只读缓存（不重复 GET）', async () => {
  resetReadonlyKlineCache()
  mocks.stockDaily.mockResolvedValue([dailyRow('2026-11-02'), dailyRow(D0)])
  renderTerminal()
  await waitForTerminalReady(LATEST, '2 bars')
  expect(mocks.stockDaily).toHaveBeenCalledTimes(1)

  fireEvent.click(screen.getByRole('button', { name: '热力图' }))
  await waitFor(() => expect(document.querySelector('[data-heat-board]')).not.toBeNull())
  fireEvent.click(screen.getByRole('button', { name: '总览' }))
  await waitFor(() => expect(screen.getByTestId('kline-chart')).toBeTruthy())
  fireEvent.click(screen.getByRole('button', { name: '切换到浅色模式' }))
  await screen.findByRole('button', { name: '切换到深色模式' })
  expect(mocks.stockDaily).toHaveBeenCalledTimes(1)
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('R1 布局：总览九面板保留研究路径，完整性不虚报；辅助栏可折叠展开且零额外行情请求', async () => {
  renderTerminal()
  await waitForTerminalReady()
  for (const id of ['overview', 'breadth', 'rotation', 'trend', 'kline', 'heatmap', 'bottom', 'risk', 'note']) {
    expect(panel(id)).toBeTruthy()
  }
  expect(panel('overview').querySelector('[data-overview-completeness="PARTIAL"]')).not.toBeNull()
  expect(panel('overview').textContent).toContain('数据完整性：PARTIAL')
  expect(panel('overview').textContent).not.toContain('收盘快照字段可用')
  expect(document.querySelector('nav[aria-label="主要模块"]')).not.toBeNull()
  const before = callSnapshot()

  fireEvent.click(screen.getByRole('button', { name: '收起辅助栏' }))
  await screen.findByRole('button', { name: '展开辅助栏' })
  expect(document.querySelector('[aria-label="辅助研究栏"]')).toBeNull()
  expect(document.querySelector('[data-terminal-panel="risk"]')).toBeNull()
  expect(document.querySelector('[data-terminal-panel="note"]')).toBeNull()
  const stored = JSON.parse(localStorage.getItem('fupan.r5.terminal.layout.v1') ?? '{}')
  expect(stored.rightCollapsed).toBe(true)

  fireEvent.click(screen.getByRole('button', { name: '展开辅助栏' }))
  await screen.findByRole('button', { name: '收起辅助栏' })
  expect(panel('risk')).toBeTruthy()
  expect(panel('note')).toBeTruthy()
  expect(callSnapshot()).toEqual(before)

  fireEvent.click(screen.getByRole('button', { name: '收起辅助栏' }))
  await screen.findByRole('button', { name: '展开辅助栏' })
  fireEvent.click(screen.getByRole('button', { name: '面板布局 ▾' }))
  fireEvent.click(screen.getByRole('button', { name: '恢复默认布局' }))
  await screen.findByRole('button', { name: '收起辅助栏' })
  expect(panel('risk')).toBeTruthy()
  expect(callSnapshot()).toEqual(before)
})

test('R1 历史回放：交易日导航按月份分组、选中态高亮，选择历史日后各面板共享同一复盘日', async () => {
  renderTerminal('/terminal?workspace=history')
  await waitFor(() => expect(panel('bottom').textContent).toContain('SELECTED REVIEW DAY'))
  await waitFor(() => expect(panel('bottom').textContent).toContain(LATEST))
  const nav = panel('bottom')
  expect(nav.textContent).toContain('2026-11')
  expect(nav.textContent).toContain('3 日')
  const latestChip = within(nav).getByRole('button', { name: LATEST })
  expect(latestChip.getAttribute('aria-pressed')).toBe('true')
  expect(latestChip.className).toContain('zfj-date-chip')
  const d0Chip = within(nav).getByRole('button', { name: D0 })
  expect(d0Chip.getAttribute('aria-pressed')).toBe('false')

  fireEvent.click(d0Chip)
  await screen.findByText(/历史回放使用当前可用历史数据/)
  await waitFor(() => expect(panel('overview').textContent).toContain('数据日 2026-11-03'))
  await waitFor(() => expect(panel('overview').textContent).toContain('3100.25'))
  expect(within(panel('bottom')).getByRole('button', { name: D0 }).getAttribute('aria-pressed')).toBe('true')
  expect(within(panel('bottom')).getByRole('button', { name: LATEST }).getAttribute('aria-pressed')).toBe('false')
  expect(panel('heatmap').textContent).toContain(D0)
  expect(panel('kline').textContent).toContain(`历史回放仅展示 ${D0} 及之前的 K 线`)
  expect(mocks.syncStock).not.toHaveBeenCalled()
})

test('V5.4 总览同屏标明情绪快照与个股日线来源，保留 PARTIAL 与未确认项', async () => {
  renderTerminal()
  await waitForTerminalReady()
  const sources = panel('overview').querySelector('[data-overview-sources]') as HTMLElement
  expect(sources).not.toBeNull()
  expect(sources.textContent).toContain('IndexDaily')
  expect(sources.textContent).toContain('MarketSentiment')
  expect(sources.textContent).toContain('StockDaily')
  expect(sources.textContent).toContain('不可直接相减')
  expect(sources.textContent).toContain('可确认')
  expect(sources.textContent).toContain('未确认')
  expect(panel('overview').textContent).toContain('PARTIAL')
  expect(panel('overview').textContent).not.toContain('收盘快照字段可用')
  expect(panel('breadth').textContent).toContain('StockDaily 个股日线现算')
})

test('V5.4 热力图标明分类口径、行情来源与成分快照边界，缺失数可见', async () => {
  renderTerminal('/terminal?workspace=heatmap')
  await waitForTerminalReady()
  const cls = document.querySelector('[data-heat-classification]') as HTMLElement
  expect(cls).not.toBeNull()
  expect(cls.textContent).toContain('kph_selected')
  expect(cls.textContent).toContain('行情快照')
  expect(cls.textContent).toContain('不等同成分快照')
  expect(cls.textContent).toContain('缺失')
  expect(panel('heatmap').textContent).toContain('分类 kph_selected')
})

test('V5.4 趋势工作区展示分类仅过滤已返回行，不改请求上限与顺序；边界说明含 80/120/960', async () => {
  const base = trendPayload(LATEST)
  const custom: ResearchTrendOut = {
    ...base,
    rows: [
      { ...base.rows[0], code: '300750', state: '技术特征符合', rps60: 88.6 },
      { ...base.rows[1], code: '600000', state: '条件未满足', rps60: 70.2 },
      { ...base.rows[1], code: '000001', name: '合成数据不足', state: '数据不足', rps60: 61.0 },
    ],
  }
  mocks.trend.mockResolvedValue(custom)
  renderTerminal('/terminal?workspace=trend')
  await waitFor(() => expect(panel('trend').textContent).toContain('300750'))
  const callsBefore = mocks.trend.mock.calls.length
  expect(panel('trend').textContent).toContain('limit=80')
  expect(panel('trend').textContent).toContain('limit=120')
  expect(panel('trend').textContent).toContain('960')
  const codes = () =>
    Array.from(panel('trend').querySelectorAll('[data-trend-row]')).map((el) => el.getAttribute('data-trend-row'))
  expect(codes()).toEqual(['300750', '600000', '000001'])

  fireEvent.click(screen.getByRole('button', { name: /技术特征符合 1/ }))
  await waitFor(() => expect(codes()).toEqual(['300750']))
  expect(screen.getByRole('button', { name: /技术特征符合 1/ }).getAttribute('aria-pressed')).toBe('true')
  expect(mocks.trend.mock.calls.length).toBe(callsBefore)

  fireEvent.click(screen.getByRole('button', { name: /条件未满足 1/ }))
  await waitFor(() => expect(codes()).toEqual(['600000']))
  fireEvent.click(screen.getByRole('button', { name: /全部 3/ }))
  await waitFor(() => expect(codes()).toEqual(['300750', '600000', '000001']))
  expect(mocks.trend.mock.calls.length).toBe(callsBefore)
})

test('V5.4 板块轮动说明强度排名与涨跌幅含义不同，并标明成员快照未随接口返回', async () => {
  renderTerminal('/terminal?workspace=sector')
  await waitForTerminalReady()
  const notes = document.querySelector('[data-rotation-notes]') as HTMLElement
  expect(notes).not.toBeNull()
  expect(notes.textContent).toContain('强度排名 ≠ 涨跌幅排名')
  expect(notes.textContent).toContain('成员快照日期本接口不返回')
  expect(notes.textContent).toContain('缺失不按 0 计')
})

test('V5.4 K线周期/复权/截止日同组展示', async () => {
  renderTerminal('/terminal?workspace=kline')
  await waitForTerminalReady()
  const meta = document.querySelector('[data-kline-meta]') as HTMLElement
  expect(meta).not.toBeNull()
  expect(meta.textContent).toContain('周期 日')
  expect(meta.textContent).toContain('复权')
  expect(meta.textContent).toContain('截止')
})

test('V5.4 历史回放：键盘方向键移动日期焦点，固定/跟随模式明确，返回最新后焦点可预测', async () => {
  renderTerminal('/terminal?workspace=history')
  await waitFor(() => expect(panel('bottom').textContent).toContain('SELECTED REVIEW DAY'))
  await waitFor(() => expect(panel('bottom').textContent).toContain(LATEST))
  const nav = panel('bottom')
  const latestChip = within(nav).getByRole('button', { name: LATEST })
  const d1Chip = within(nav).getByRole('button', { name: D1 })
  const d0Chip = within(nav).getByRole('button', { name: D0 })
  expect(nav.querySelector('[data-history-mode="latest"]')).not.toBeNull()
  expect(nav.textContent).toContain('跟随最新交易日')
  expect(nav.textContent).toContain('最新数据日')

  latestChip.focus()
  fireEvent.keyDown(latestChip, { key: 'ArrowRight' })
  expect(document.activeElement).toBe(d1Chip)

  fireEvent.click(d0Chip)
  await waitFor(() => expect(nav.querySelector('[data-history-mode="fixed"]')).not.toBeNull())
  expect(nav.textContent).toContain('固定日期回放')
  expect(nav.textContent).toContain('严格 point-in-time 未证明')

  fireEvent.click(within(nav).getByRole('button', { name: '回到最新交易日' }))
  await waitFor(() => expect(nav.querySelector('[data-history-mode="latest"]')).not.toBeNull())
  await waitFor(() => expect(document.activeElement?.textContent).toContain('SELECTED REVIEW DAY'))
})

test('D07：历史回放时趋势候选因 F05 时点可得性未证实而隐藏结论并注明原因', async () => {
  renderTerminal(`/terminal?date=${D0}&workspace=trend`)
  await waitFor(() => expect(panel('trend').textContent).toContain('F05 历史时点可得性未证实'))
  expect(panel('trend').querySelector('[data-trend-pit-blocked]')).not.toBeNull()
  expect(panel('trend').querySelectorAll('[data-trend-row]').length).toBe(0)
  expect(panel('trend').textContent).not.toContain('技术特征符合')
})
