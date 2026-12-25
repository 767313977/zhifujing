import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'
import { WatchlistContext } from '../../lib/watchlistContext'
import type { AuctionList, AuctionRow, PremarketSummary } from '../../api/types'

const mocks = vi.hoisted(() => ({
  dates: vi.fn(),
  auctionList: vi.fn(),
  premarketSummary: vi.fn(),
}))

vi.mock('../../api/client', () => ({
  api: {
    dates: mocks.dates,
    auctionList: mocks.auctionList,
    premarketSummary: mocks.premarketSummary,
  },
  isNoDataError: (err: { status?: number }) => err?.status === 404,
}))

vi.mock('../../components/Layout', () => ({
  default: ({ children, toolbar }: { children: ReactNode; toolbar?: ReactNode }) => (
    <div>
      {toolbar}
      {children}
    </div>
  ),
}))

import PremarketAuctionMovers from '../PremarketAuctionMovers'

const watchValue = {
  codes: new Set<string>(),
  isWatched: () => false,
  refresh: async () => {},
}

function row(code: string, overrides: Partial<AuctionRow> = {}): AuctionRow {
  return {
    code,
    name: `票${code}`,
    price: 10.5,
    pre_close: 10,
    pct_chg: 5,
    open: 10.5,
    amount: 120_000_000,
    volume: 1_000_000,
    turnover: 1.2,
    volume_ratio: 2.1,
    float_mv: 20_000_000_000,
    total_mv: 21_000_000_000,
    limit_up: 11,
    limit_down: 9,
    consecutive: null,
    auction_ratio: 1.8,
    amplitude: 1.6,
    free_float_mv: 12_000_000_000,
    free_turnover: 1.5,
    amount_ratio: 6.4,
    rank: 12,
    industry_rank: 2,
    prev_broken: false,
    prev_turnover: 4.2,
    committee_diff: 12_000,
    cancel_rate: 3.2,
    seal_ratio: null,
    post_open_pct: 6.1,
    free_float_ratio: 60,
    ...overrides,
  }
}

function listPayload(overrides: Partial<AuctionList> = {}): AuctionList {
  const rows = [row('600000'), row('600001', { consecutive: 2, seal_ratio: 4.2 })]
  return {
    trade_date: '2026-12-25',
    total: rows.length,
    shown: rows.length,
    rows,
    summary: {
      trade_date: '2026-12-25',
      prev_trade_date: '2026-12-24',
      prev_limit_count: 5,
      prev_limit_avg_pct: 4.8,
      prev_board_1: 2,
      prev_board_2: 2,
      prev_board_3plus: 1,
      prev_max_board: 3,
      up_count: 3000,
      down_count: 1800,
      flat_count: 300,
      limit_count: 2,
    },
    ...overrides,
  }
}

function summaryPayload(overrides: Partial<PremarketSummary> = {}): PremarketSummary {
  return {
    trade_date: '2026-12-25',
    is_trade_day: true,
    prev_trade_date: '2026-12-24',
    auction_available: true,
    auction_count: 5200,
    auction_result_count: 5180,
    auction_updated_at: '2026-12-25T09:31:08',
    note: null,
    limit_up: [],
    wudao: [],
    watchlist: [],
    ...overrides,
  }
}

function renderPage() {
  return render(
    <MemoryRouter>
      <WatchlistContext.Provider value={watchValue}>
        <PremarketAuctionMovers />
      </WatchlistContext.Provider>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  mocks.dates.mockResolvedValue(['2026-12-25', '2026-12-24'])
  mocks.auctionList.mockResolvedValue(listPayload())
  mocks.premarketSummary.mockResolvedValue(summaryPayload())
})

test('renders two premarket tabs, header stats, table rows and stock links', async () => {
  renderPage()
  expect(screen.getAllByText('竞价异动').length).toBeGreaterThan(0)
  expect(screen.getAllByText('竞价承接').length).toBeGreaterThan(0)
  await waitFor(() => expect(screen.getByText('票600000')).toBeTruthy())
  expect(screen.getByRole('link', { name: '竞价承接' }).getAttribute('href')).toBe(
    '/premarket/auction-acceptance',
  )
  await waitFor(() => expect(screen.getAllByText('99.6%').length).toBeGreaterThan(0))
  expect(screen.getAllByText(/12-25 09:31/).length).toBeGreaterThan(0)
  expect(screen.getByText('盘后留存快照 · 非实时行情')).toBeTruthy()
  expect(screen.getByText('封成比')).toBeTruthy()
  expect(screen.getByText('撤单率')).toBeTruthy()
  expect(screen.getByText('委差')).toBeTruthy()
  await waitFor(() =>
    expect(mocks.premarketSummary).toHaveBeenCalledWith('2026-12-25'),
  )
  const link = screen.getByText('票600001').closest('a')
  expect(link?.getAttribute('href')).toBe('/stock/600001')
})

test('missing fields show dash, never 0', async () => {
  mocks.auctionList.mockResolvedValue(
    listPayload({
      rows: [
        row('600002', {
          name: null,
          pct_chg: null,
          amount: null,
          auction_ratio: null,
          turnover: null,
          free_turnover: null,
          amount_ratio: null,
          seal_ratio: null,
          cancel_rate: null,
          committee_diff: null,
          amplitude: null,
          price: null,
          pre_close: null,
          free_float_ratio: null,
          consecutive: null,
          prev_broken: false,
        }),
      ],
    }),
  )
  renderPage()
  await waitFor(() => expect(screen.getAllByText('600002').length).toBeGreaterThan(0))
  expect(screen.getAllByText('—').length).toBeGreaterThan(0)
  expect(screen.queryByText('0.00%')).toBeNull()
})

test('server-side sorting sends sort and order both directions', async () => {
  renderPage()
  await waitFor(() => expect(mocks.auctionList).toHaveBeenCalled())
  fireEvent.click(screen.getByRole('button', { name: /竞价涨幅/ }))
  await waitFor(() =>
    expect(mocks.auctionList).toHaveBeenLastCalledWith(
      expect.objectContaining({ sort: 'pct', order: 'desc' }),
    ),
  )
  fireEvent.click(screen.getByRole('button', { name: /竞价涨幅/ }))
  await waitFor(() =>
    expect(mocks.auctionList).toHaveBeenLastCalledWith(
      expect.objectContaining({ sort: 'pct', order: 'asc' }),
    ),
  )
  fireEvent.click(screen.getByRole('button', { name: /封成比/ }))
  await waitFor(() =>
    expect(mocks.auctionList).toHaveBeenLastCalledWith(
      expect.objectContaining({ sort: 'seal_ratio', order: 'desc' }),
    ),
  )
})

test('filters map to existing API params and can reset', async () => {
  renderPage()
  await waitFor(() => expect(mocks.auctionList).toHaveBeenCalled())
  fireEvent.click(screen.getByRole('button', { name: '≥5%' }))
  await waitFor(() =>
    expect(mocks.auctionList).toHaveBeenLastCalledWith(
      expect.objectContaining({ minPct: 5 }),
    ),
  )
  fireEvent.click(screen.getByRole('button', { name: '≥0.5亿' }))
  await waitFor(() =>
    expect(mocks.auctionList).toHaveBeenLastCalledWith(
      expect.objectContaining({ minPct: 5, minAmount: 50_000_000 }),
    ),
  )
  fireEvent.click(screen.getByRole('button', { name: '≥3板' }))
  await waitFor(() =>
    expect(mocks.auctionList).toHaveBeenLastCalledWith(
      expect.objectContaining({ minBoards: 3 }),
    ),
  )
  fireEvent.click(screen.getByRole('button', { name: '重置' }))
  await waitFor(() =>
    expect(mocks.auctionList).toHaveBeenLastCalledWith(
      expect.objectContaining({
        minPct: undefined,
        minAmount: undefined,
        minRatio: undefined,
        minBoards: undefined,
      }),
    ),
  )
})

test('empty, filtered-empty and API error states are distinguishable', async () => {
  mocks.auctionList.mockResolvedValueOnce(listPayload({ total: 0, shown: 0, rows: [] }))
  const { unmount } = renderPage()
  await waitFor(() => expect(screen.getByText(/当日还没有竞价数据/)).toBeTruthy())
  unmount()

  mocks.auctionList.mockResolvedValueOnce(listPayload({ total: 12, shown: 0, rows: [] }))
  const second = renderPage()
  await waitFor(() =>
    expect(screen.getByText('没有符合条件的票，放宽上面的筛选试试。')).toBeTruthy(),
  )
  second.unmount()

  mocks.auctionList.mockRejectedValueOnce(new Error('接口炸了'))
  renderPage()
  await waitFor(() => expect(screen.getByText(/加载失败/)).toBeTruthy())
  expect(screen.getAllByText(/接口炸了/).length).toBeGreaterThan(0)
})

test('summary failure is surfaced as non-fatal meta warning while rows still render', async () => {
  mocks.premarketSummary.mockRejectedValueOnce(new Error('摘要挂了'))
  renderPage()
  await waitFor(() => expect(screen.getByText('票600000')).toBeTruthy())
  await waitFor(() => expect(screen.getByText(/盘前摘要取数失败/)).toBeTruthy())
  expect(screen.getAllByText(/摘要挂了/).length).toBeGreaterThan(0)
})

test('date change clears old rows and late stale response cannot overwrite', async () => {
  let resolveFirst: (value: AuctionList) => void = () => {}
  let resolveSecond: (value: AuctionList) => void = () => {}
  mocks.auctionList
    .mockImplementationOnce(() => new Promise((resolve) => (resolveFirst = resolve)))
    .mockImplementationOnce(() => new Promise((resolve) => (resolveSecond = resolve)))

  renderPage()
  await waitFor(() => expect(mocks.auctionList).toHaveBeenCalledTimes(1))
  fireEvent.change(screen.getByLabelText('交易日期'), { target: { value: '2026-12-24' } })
  await waitFor(() => expect(mocks.auctionList).toHaveBeenCalledTimes(2))

  resolveSecond(listPayload({ trade_date: '2026-12-24', rows: [row('600009')] }))
  await waitFor(() => expect(screen.getByText('票600009')).toBeTruthy())
  resolveFirst(listPayload({ trade_date: '2026-12-25', rows: [row('600000')] }))
  await waitFor(() => expect(screen.getByText('票600009')).toBeTruthy())
  expect(screen.queryByText('票600000')).toBeNull()
})
