import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'
import type { MarketOverview, ResearchTrendOut, SectorQuote, SectorRanking } from '../../api/types'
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
  default: ({ bars }: { bars: { date: string }[] }) => (
    <div data-testid="kline-chart">
      {bars.length} bars {bars[0]?.date}..{bars[bars.length - 1]?.date}
    </div>
  ),
}))

vi.mock('../../lib/authContext', () => ({
  useAuth: () => ({ me: { id: 1, username: '审核员' }, logout: vi.fn() }),
}))

vi.mock('../../lib/watchlistContext', () => ({
  useWatchlist: () => ({
    isWatched: () => false,
    rows: [],
    loading: false,
    error: null,
    refresh: mocks.refreshWatchlist,
  }),
}))

vi.mock('../../lib/stockResearchContext', () => ({
  useStockResearch: () => ({ openStockResearch: mocks.openStockResearch }),
}))

import { resetReadonlyKlineCache } from '../../lib/klinePeriod'
import AfterMarketTerminal from '../AfterMarketTerminal'

const D = '2026-11-05'
const DATES = ['2026-11-03', '2026-11-04', D]

function makeBoards(count: number): SectorQuote[] {
  return Array.from({ length: count }, (_, index) => {
    const kind = index % 10
    let pct: number | null
    let amount: number | null
    if (kind === 0) {
      pct = null
      amount = null
    } else if (kind === 1) {
      pct = 0
      amount = 1e9 + index * 1e6
    } else if (kind === 2) {
      pct = null
      amount = 2e9 + index * 1e6
    } else {
      pct = Number((((index * 37) % 91) - 45) / 10 + (index % 3) * 0.01)
      amount = (index + 1) * 1e8 + (index % 7) * 1e7
    }
    return {
      code: `BK${String(index + 1).padStart(3, '0')}`,
      name: `合成板块${String(index + 1).padStart(3, '0')}`,
      taxonomy: 'kph_selected',
      strength: 100 - index,
      pct_chg: pct,
      pct_chg_5d: null,
      amount,
      net_inflow: null,
      up_count: null,
      down_count: null,
      member_count: null,
      leader_name: null,
      leader_pct_chg: null,
      limit_up_count: null,
    }
  })
}

function overviewPayload(): MarketOverview {
  return {
    trade_date: D,
    indexes: [],
    sentiment: null,
    divergence: null,
    turnover: null,
    fear_greed: null,
  }
}

function installBaseMocks(boards: SectorQuote[]) {
  mocks.dates.mockResolvedValue(DATES)
  mocks.overview.mockResolvedValue(overviewPayload())
  mocks.advanceDecline.mockResolvedValue({
    trade_date: D,
    total: 0,
    up: 0,
    flat: 0,
    down: 0,
    avg_pct: null,
    median_pct: null,
    buckets: [],
  })
  mocks.sectorRanking.mockResolvedValue({
    trade_date: D,
    taxonomy: 'kph_selected',
    total: boards.length,
    missing: boards.filter((b) => b.pct_chg == null).length,
    estimated: 0,
    boards,
  } satisfies SectorRanking)
  mocks.sectorRotation.mockResolvedValue({
    taxonomy: 'kph_selected',
    metric: 'strength',
    metric_label: '板块强度',
    top: 8,
    columns: [{ trade_date: D, cells: [{ code: boards[0]?.code ?? 'BK001', name: '合成板块001', value: 88, pct_chg: 1.2 }] }],
  })
  mocks.limitPool.mockImplementation(async (type: 'broken' | 'down') => ({
    trade_date: D,
    pool_type: type,
    total: 0,
    ladder: null,
    stocks: [],
  }))
  mocks.note.mockResolvedValue(null)
  mocks.rpsBoard.mockResolvedValue({
    trade_date: D,
    rows: [],
    industry_top: [],
    selection_scope: 'full_market',
    selection_cap: null,
    evaluated_count: 0,
  })
  mocks.trend.mockResolvedValue({
    trade_date: D,
    rows: [],
    coverage: { status: 'ok' },
    strategy: { id: 'trend', version: '1', status: 'active' },
  } satisfies ResearchTrendOut)
  mocks.stockDaily.mockResolvedValue([
    {
      trade_date: '2026-11-02',
      open: 10,
      high: 10.5,
      low: 9.8,
      close: 10.2,
      pct_chg: 1,
      volume: 100,
      amount: 1000,
      turnover: 1,
      is_limit_up: false,
      is_limit_down: false,
    },
    {
      trade_date: D,
      open: 10,
      high: 10.8,
      low: 9.9,
      close: 10.5,
      pct_chg: 2,
      volume: 120,
      amount: 1200,
      turnover: 1,
      is_limit_up: false,
      is_limit_down: false,
    },
  ])
}

function LocationProbe() {
  const location = useLocation()
  return <div data-testid="location">{location.pathname + location.search}</div>
}

function ThemeHarness({ children }: { children: React.ReactNode }) {
  const [theme, setTheme] = useState<'light' | 'dark'>('dark')
  return (
    <ThemeContext.Provider value={{ theme, toggle: () => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark')) }}>
      {children}
    </ThemeContext.Provider>
  )
}

function renderTerminal(url = '/terminal') {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <ThemeHarness>
        <Routes>
          <Route
            path="/terminal"
            element={
              <>
                <AfterMarketTerminal />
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
        </Routes>
      </ThemeHarness>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  resetReadonlyKlineCache()
})

const sizes = [24, 80, 200] as const

test.each(sizes)('D14：%i 个板块全量可达、筛选计数正确、排序等价、0 中性且缺失清晰', async (count) => {
  const boards = makeBoards(count)
  installBaseMocks(boards)
  renderTerminal()
  await waitFor(() => {
    const heat = document.querySelector<HTMLElement>('[data-terminal-panel="heatmap"]')
    expect(heat?.textContent).toContain('已显示')
  })
  const heat = () => document.querySelector<HTMLElement>('[data-terminal-panel="heatmap"]')!
  // 总览紧凑模式也不再 slice 裁切：全部板块都在 DOM 中可达
  expect(document.querySelectorAll('[data-heat-board]').length).toBe(count)
  expect(heat().textContent).toContain(`已显示 ${count} / 返回 ${count}`)

  const up = boards.filter((b) => b.pct_chg != null && b.pct_chg > 0).length
  const down = boards.filter((b) => b.pct_chg != null && b.pct_chg < 0).length
  const flat = boards.filter((b) => b.pct_chg === 0).length
  const missing = boards.filter((b) => b.pct_chg == null).length
  expect(heat().textContent).toContain(`上涨 ${up}`)
  expect(heat().textContent).toContain(`下跌 ${down}`)
  expect(heat().textContent).toContain(`平盘 ${flat}`)
  expect(heat().textContent).toContain(`缺失 ${missing}`)

  const boardCodes = () =>
    Array.from(document.querySelectorAll<HTMLElement>('[data-heat-board]')).map((el) => el.getAttribute('data-heat-board'))

  // 筛选：下跌 → 计数与 DOM 数量一致
  fireEvent.click(within(heat()).getByRole('button', { name: new RegExp(`^下跌`) }))
  await waitFor(() => expect(boardCodes().length).toBe(down))
  expect(heat().textContent).toContain(`已显示 ${down} / 返回 ${count}`)
  for (const code of boardCodes()) {
    const board = boards.find((b) => b.code === code)!
    expect(board.pct_chg).not.toBeNull()
    expect(board.pct_chg!).toBeLessThan(0)
  }

  // 缺失筛选包含 pct 缺失但 amount 有值 + amount 缺失两类
  fireEvent.click(within(heat()).getByRole('button', { name: new RegExp(`^缺失`) }))
  await waitFor(() => expect(boardCodes().length).toBe(missing))
  const missingEls = Array.from(document.querySelectorAll<HTMLElement>('[data-heat-board]'))
  expect(missingEls.length).toBe(missing)
  expect(missingEls.some((el) => el.textContent?.includes('缺失'))).toBe(true)

  // 平盘为 0 中性，且与涨/跌颜色语义区分
  fireEvent.click(within(heat()).getByRole('button', { name: new RegExp(`^平盘`) }))
  await waitFor(() => expect(boardCodes().length).toBe(flat))
  const flatEl = document.querySelector<HTMLElement>('[data-heat-board]')
  expect(flatEl?.textContent).toContain('0.00%')
  expect(flatEl?.querySelector('.text-fg-muted')?.textContent).toContain('0.00%')

  // 全部 + 涨跌幅升序：与期望排序等价（缺失始终排最后）
  fireEvent.click(within(heat()).getByRole('button', { name: /^全部/ }))
  await waitFor(() => expect(boardCodes().length).toBe(count))
  fireEvent.change(within(heat()).getByLabelText('热力图排序'), { target: { value: 'pct_asc' } })
  const expectedAsc = boards
    .map((board, index) => ({ board, index }))
    .sort((a, b) => {
      const av = a.board.pct_chg
      const bv = b.board.pct_chg
      if (av == null && bv == null) return 0
      if (av == null) return 1
      if (bv == null) return -1
      if (av === bv) return 0
      return av - bv
    })
    .sort((a, b) => {
      const av = a.board.pct_chg
      const bv = b.board.pct_chg
      if (av == null && bv == null) return a.index - b.index
      if (av == null || bv == null) return 0
      if (av === bv) return a.index - b.index
      return 0
    })
    .map((item) => item.board.code)
  expect(boardCodes()).toEqual(expectedAsc)

  // 成交额面积模式：全部板块依旧在 DOM 中（含无成交额/缺失成交额单列）
  fireEvent.click(within(heat()).getByRole('button', { name: '成交额面积' }))
  await waitFor(() => expect(boardCodes().length).toBe(count))
  expect(heat().textContent).toContain('成交额面积')
  expect(within(heat()).getByRole('button', { name: '成交额面积' }).getAttribute('aria-pressed')).toBe('true')

  // 清单模式：全部板块在表格中可达
  fireEvent.click(within(heat()).getByRole('button', { name: '清单' }))
  await waitFor(() => expect(boardCodes().length).toBe(count))
  expect(heat().textContent).toContain('清单模式：全量板块列表')
  expect(within(heat()).getByText('合成板块001')).toBeTruthy()
})

test('热力图 Tooltip / 点击跳转 / 排序筛选不产生额外 API 请求', async () => {
  const boards = makeBoards(24)
  installBaseMocks(boards)
  renderTerminal()
  await waitFor(() => expect(document.querySelectorAll('[data-heat-board]').length).toBe(24))
  const heat = document.querySelector<HTMLElement>('[data-terminal-panel="heatmap"]')!
  const before = [
    mocks.overview.mock.calls.length,
    mocks.sectorRanking.mock.calls.length,
    mocks.trend.mock.calls.length,
    mocks.stockDaily.mock.calls.length,
  ]
  const target = heat.querySelector<HTMLButtonElement>('[data-heat-board="BK005"]')!
  fireEvent.mouseEnter(target)
  const tooltip = await within(heat).findByRole('tooltip')
  expect(tooltip.textContent).toContain('合成板块005')
  expect(tooltip.textContent).toContain(D)
  expect(tooltip.textContent).toContain('涨跌幅')
  expect(tooltip.textContent).toContain('成交额')
  fireEvent.mouseLeave(target)

  fireEvent.change(within(heat).getByLabelText('热力图排序'), { target: { value: 'amount_desc' } })
  fireEvent.click(within(heat).getByRole('button', { name: /^上涨/ }))
  fireEvent.click(within(heat).getByRole('button', { name: /^全部/ }))
  fireEvent.click(within(heat).getByRole('button', { name: '成交额面积' }))
  fireEvent.click(within(heat).getByRole('button', { name: '清单' }))
  fireEvent.click(within(heat).getByRole('button', { name: '等面积' }))
  expect([
    mocks.overview.mock.calls.length,
    mocks.sectorRanking.mock.calls.length,
    mocks.trend.mock.calls.length,
    mocks.stockDaily.mock.calls.length,
  ]).toEqual(before)

  const button = heat.querySelector<HTMLButtonElement>('[data-heat-board="BK005"]')!
  fireEvent.click(button)
  await waitFor(() => expect(screen.getByTestId('location').textContent).toBe(`/sectors?date=${D}&code=BK005`))
  expect(screen.getByTestId('sectors-page')).toBeTruthy()
})

test('热力图成交额面积：全部 amount 缺失/为 0 时明确回退等面积并提示，不臆造面积', async () => {
  const boards = makeBoards(12).map((board) => ({ ...board, amount: null }))
  installBaseMocks(boards)
  renderTerminal()
  await waitFor(() => expect(document.querySelectorAll('[data-heat-board]').length).toBe(12))
  const heat = document.querySelector<HTMLElement>('[data-terminal-panel="heatmap"]')!
  fireEvent.click(within(heat).getByRole('button', { name: '成交额面积' }))
  await waitFor(() => expect(heat.textContent).toContain('没有有效成交额（amount）'))
  expect(document.querySelectorAll('[data-heat-board]').length).toBe(12)
})

test('D15：80 行趋势候选长文本与真实浮点位数不改排名、关键列可见、研究入口可达且滚动可用', async () => {
  const boards = makeBoards(4)
  installBaseMocks(boards)
  const rows = Array.from({ length: 80 }, (_, index) => ({
    code: `T${String(index + 1).padStart(5, '0')}`,
    name: `超长名称样本-${index + 1}-${'很长的行业描述'.repeat(4)}`,
    industry: '合成行业',
    trade_date: D,
    close: Number((10 + index * 1.23456).toFixed(5)),
    trend_days: 5 + (index % 60),
    rps60: Number((99.9 - index * 0.37).toFixed(4)),
    rps20: 90,
    rps120: 88,
    rps250: 77,
    state: index % 2 === 0 ? '启动' : '延续',
    reasons: [`原因-${index}`, '很长的原因说明'.repeat(3)],
    strategy: { id: 'trend', version: '1', status: 'active' },
  }))
  mocks.trend.mockResolvedValue({
    trade_date: D,
    data_latest: D,
    rows,
    coverage: { status: 'ok' },
    strategy: { id: 'trend', version: '1', status: 'active' },
  } satisfies ResearchTrendOut)
  renderTerminal('/terminal?workspace=trend')
  await waitFor(() => expect(document.querySelectorAll('[data-trend-row]').length).toBe(80))
  const renderedCodes = Array.from(document.querySelectorAll<HTMLElement>('[data-trend-row]')).map((el) =>
    el.getAttribute('data-trend-row'),
  )
  expect(renderedCodes).toEqual(rows.map((row) => row.code))
  const trendPanel = document.querySelector<HTMLElement>('[data-terminal-panel="trend"]')!
  expect(trendPanel.textContent).toContain('RPS60')
  expect(trendPanel.textContent).toContain('趋势天数')
  expect(trendPanel.textContent).toContain('收盘')
  expect(trendPanel.textContent).toContain('99.9')
  expect(trendPanel.textContent).toContain('98.8')
  expect(trendPanel.textContent).toContain('10.00')
  expect(trendPanel.querySelector('.max-h-\\[440px\\]')).not.toBeNull()
  expect(within(trendPanel).getAllByRole('button', { name: /^快速研究/ }).length).toBe(80)
  fireEvent.click(within(trendPanel).getByRole('button', { name: '快速研究 T00001' }))
  expect(mocks.openStockResearch).toHaveBeenCalledWith('T00001', { asOfDate: D, tab: undefined })
  // 行顺序保持不变
  expect(
    Array.from(document.querySelectorAll<HTMLElement>('[data-trend-row]')).map((el) => el.getAttribute('data-trend-row')),
  ).toEqual(rows.map((row) => row.code))
})
