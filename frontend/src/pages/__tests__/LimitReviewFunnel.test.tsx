import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { beforeEach, expect, test, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  dates: vi.fn(),
  promotion: vi.fn(),
  limitPool: vi.fn(),
  limitThemes: vi.fn(),
  sectorRanking: vi.fn(),
  promotionFunnel: vi.fn(),
  promotionFunnelDates: vi.fn(),
}))

vi.mock('../../api/client', () => ({
  api: {
    dates: mocks.dates,
    promotion: mocks.promotion,
    limitPool: mocks.limitPool,
    limitThemes: mocks.limitThemes,
    sectorRanking: mocks.sectorRanking,
    promotionFunnel: mocks.promotionFunnel,
    promotionFunnelDates: mocks.promotionFunnelDates,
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
vi.mock('../../components/Panel', () => ({
  default: ({ title, children }: { title: ReactNode; children: ReactNode }) => (
    <section>
      {title}
      {children}
    </section>
  ),
}))
vi.mock('../../components/Alert', () => ({
  default: ({ children }: { children: ReactNode }) => <div>{children}</div>,
}))
vi.mock('../../components/EChart', () => ({ default: () => null }))
vi.mock('../../components/LadderBoard', () => ({ default: () => null }))
vi.mock('../../components/LimitConclusion', () => ({ default: () => null }))
vi.mock('../../components/LoadState', () => ({ default: () => null }))
vi.mock('../../components/LimitTable', () => ({
  default: ({
    type,
    stocks,
    groups,
    header,
  }: {
    type: string
    stocks: unknown[]
    groups?: { key: string; label: ReactNode; stocks: unknown[] }[]
    header?: ReactNode
  }) => (
    <div data-testid={`table-${type}`}>
      {header}
      <span data-testid={`count-${type}`}>{stocks.length}</span>
      {groups?.map((group) => (
        <span key={group.key} data-testid={`group-${group.key}`}>
          {group.label}:{group.stocks.length}
        </span>
      ))}
    </div>
  ),
}))
vi.mock('../../components/PromotionFunnel', () => ({
  default: ({
    data,
    loading,
    error,
  }: {
    data: { trade_date: string } | null
    loading: boolean
    error: string | null
  }) => (
    <div data-testid="funnel">
      {error ?? (loading ? 'loading' : data ? `date:${data.trade_date}` : 'empty')}
    </div>
  ),
}))

import LimitReview from '../LimitReview'

const pool = {
  trade_date: '2026-09-24',
  pool_type: 'up',
  total: 0,
  ladder: [],
  stocks: [],
}

beforeEach(() => {
  vi.clearAllMocks()
  mocks.dates.mockResolvedValue(['2026-09-24'])
  mocks.promotion.mockResolvedValue(null)
  mocks.limitPool.mockResolvedValue(pool)
  mocks.limitThemes.mockResolvedValue(null)
  mocks.sectorRanking.mockResolvedValue(null)
  mocks.promotionFunnelDates.mockResolvedValue({
    dates: [
      {
        trade_date: '2026-09-24',
        prev_date: '2026-09-23',
        has_previous_pool: true,
        has_today_pool: true,
        quality_status: 'VERIFIED',
        can_calculate_verified_rate: true,
      },
    ],
  })
})

test('switching to funnel tab fetches and renders the funnel', async () => {
  mocks.promotionFunnel.mockResolvedValue({
    trade_date: '2026-09-24',
    prev_date: '2026-09-23',
    quality: {},
    levels: [],
  })
  render(<LimitReview />)
  fireEvent.click(screen.getByRole('button', { name: '晋级漏斗' }))
  await waitFor(() => expect(mocks.promotionFunnel).toHaveBeenCalled())
  await waitFor(() => expect(screen.getByTestId('funnel').textContent).toBe('date:2026-09-24'))
})

test('stale response cannot overwrite a newer date', async () => {
  let resolveFirst: (value: unknown) => void = () => {}
  let resolveSecond: (value: unknown) => void = () => {}
  mocks.promotionFunnel
    .mockImplementationOnce(() => new Promise((resolve) => (resolveFirst = resolve)))
    .mockImplementationOnce(() => new Promise((resolve) => (resolveSecond = resolve)))

  render(<LimitReview />)
  fireEvent.click(screen.getByRole('button', { name: '晋级漏斗' }))
  await waitFor(() => expect(mocks.promotionFunnel).toHaveBeenCalledTimes(1))
  await waitFor(() =>
    expect(screen.getByRole('option', { name: /2026-09-24/ })).toBeTruthy(),
  )

  fireEvent.change(screen.getByRole('combobox'), { target: { value: '2026-09-24' } })
  await waitFor(() => expect(mocks.promotionFunnel).toHaveBeenCalledTimes(2))

  resolveSecond({ trade_date: '2026-09-24', prev_date: '2026-09-23', quality: {}, levels: [] })
  await waitFor(() => expect(screen.getByTestId('funnel').textContent).toBe('date:2026-09-24'))

  resolveFirst({ trade_date: '2026-09-23', prev_date: '2026-09-22', quality: {}, levels: [] })
  await waitFor(() => expect(screen.getByTestId('funnel').textContent).toBe('date:2026-09-24'))
})

test('涨停明细按概念分类、按强度排序并分组，点概念可筛选', async () => {
  const stock = (code: string, board: string) => ({
    code,
    name: code,
    pct_chg: 10,
    price: 10,
    amount: 1,
    float_mv: 1,
    total_mv: 1,
    turnover: 1,
    seal_amount: 1,
    first_seal_time: '093101',
    last_seal_time: '093101',
    open_times: 0,
    consecutive: 1,
    industry: '测试行业',
    board,
    reason: null,
    board_days: null,
    board_count: null,
  })
  mocks.limitPool.mockImplementation((type: string) =>
    Promise.resolve(
      type === 'up'
        ? {
            ...pool,
            stocks: [
              stock('000001', '数字经济'),
              stock('000002', '机器人概念'),
              stock('000003', '机器人概念'),
            ],
            ladder: [],
          }
        : pool,
    ),
  )
  mocks.sectorRanking.mockResolvedValue({
    trade_date: '2026-09-24',
    taxonomy: 'kph_selected',
    total: 2,
    missing: 0,
    estimated: 0,
    boards: [
      { name: '数字经济', strength: 4269, pct_chg: 0.8 },
      { name: '机器人概念', strength: 27650, pct_chg: 2.07 },
    ],
  })

  render(<LimitReview />)

  // 分组顺序按概念强度：机器人概念（27650）在数字经济（4269）前面
  await waitFor(() => expect(screen.getByTestId('group-机器人概念').textContent).toBe('机器人概念:2'))
  const groups = screen.getAllByTestId(/^group-/).map((node) => node.getAttribute('data-testid'))
  expect(groups).toEqual(['group-机器人概念', 'group-数字经济'])

  // 分类条是概念（不是行业），且带家数
  const chip = screen.getByRole('button', { name: /机器人概念/ })
  fireEvent.click(chip)
  await waitFor(() => expect(screen.getByTestId('count-up').textContent).toBe('2'))
  expect(screen.queryByTestId('group-数字经济')).toBeNull()
})

test('API failure clears old funnel data', async () => {
  mocks.promotionFunnel
    .mockResolvedValueOnce({ trade_date: '2026-09-23', prev_date: '2026-09-22', quality: {}, levels: [] })
    .mockRejectedValueOnce(new Error('接口炸了'))

  render(<LimitReview />)
  fireEvent.click(screen.getByRole('button', { name: '晋级漏斗' }))
  await waitFor(() => expect(screen.getByTestId('funnel').textContent).toBe('date:2026-09-23'))

  fireEvent.change(screen.getByRole('combobox'), { target: { value: '2026-09-24' } })
  await waitFor(() => expect(screen.getByTestId('funnel').textContent).toBe('接口炸了'))
})
