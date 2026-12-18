import { render, screen, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { beforeEach, expect, test, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  dates: vi.fn(),
  promotion: vi.fn(),
  limitPool: vi.fn(),
  limitThemes: vi.fn(),
  promotionFunnel: vi.fn(),
  promotionFunnelDates: vi.fn(),
}))

vi.mock('../../api/client', () => ({
  api: {
    dates: mocks.dates,
    promotion: mocks.promotion,
    limitPool: mocks.limitPool,
    limitThemes: mocks.limitThemes,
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
vi.mock('../../components/Alert', () => ({ default: ({ children }: { children: ReactNode }) => <div>{children}</div> }))
vi.mock('../../components/EChart', () => ({ default: () => null }))
vi.mock('../../components/LadderBoard', () => ({ default: () => null }))
vi.mock('../../components/LimitConclusion', () => ({ default: () => null }))
vi.mock('../../components/LoadState', () => ({ default: () => null }))
vi.mock('../../components/LimitTable', () => ({ default: () => null }))
vi.mock('../../components/PromotionFunnel', () => ({ default: () => null }))

import LimitReview from '../LimitReview'

function pool(tradeDate: string) {
  return { trade_date: tradeDate, pool_type: 'up', total: 0, ladder: [], stocks: [] }
}

beforeEach(() => {
  vi.clearAllMocks()
  window.history.pushState({}, '', '/limit-up')
  mocks.dates.mockResolvedValue(['2026-11-04', '2026-11-05'])
  mocks.promotion.mockResolvedValue(null)
  mocks.limitPool.mockResolvedValue(pool('2026-11-05'))
  mocks.limitThemes.mockResolvedValue(null)
})

test('A01：涨停复盘来源日与池 trade_date 不同显示未对齐，且首个请求仍不带 date', async () => {
  window.history.pushState({}, '', '/limit-up?date=2026-11-04')
  render(<LimitReview />)
  await screen.findByText(/来源日 2026-11-04 · 当前数据 2026-11-05 · 日期未对齐/)
  expect(mocks.limitPool).toHaveBeenCalledWith('up', null)
  expect(mocks.limitPool).toHaveBeenCalledWith('broken', null)
  expect(mocks.limitThemes).toHaveBeenCalledWith(null)
})

test('A01：涨停复盘来源日与池交易日一致时显示观察日；不在可选范围时提示', async () => {
  window.history.pushState({}, '', '/limit-up?date=2026-11-05')
  mocks.limitPool.mockResolvedValue(pool('2026-11-05'))
  const { unmount } = render(<LimitReview />)
  await screen.findByText('观察日 2026-11-05')
  unmount()

  window.history.pushState({}, '', '/limit-up?date=2026-10-01')
  render(<LimitReview />)
  await waitFor(() => expect(screen.getByText(/该日不在可选范围/)).toBeTruthy())
  expect(mocks.limitPool).toHaveBeenCalledWith('up', null)
  expect(mocks.limitPool).toHaveBeenCalledWith('broken', null)
})
