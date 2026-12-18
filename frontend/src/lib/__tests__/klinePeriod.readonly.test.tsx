import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, test, vi } from 'vitest'
import type { StockDailyRow } from '../../api/types'

const mocks = vi.hoisted(() => ({
  stockDaily: vi.fn(),
  syncStock: vi.fn(),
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
      stockDaily: mocks.stockDaily,
      syncStock: mocks.syncStock,
    },
  }
})

import { resetReadonlyKlineCache, useKLine } from '../klinePeriod'

function rows(days: number): StockDailyRow[] {
  return Array.from({ length: days }, (_, index) => ({
    trade_date: `2026-09-${String((index % 28) + 1).padStart(2, '0')}`,
    open: 10,
    high: 10.5,
    low: 9.5,
    close: 10.2,
    pct_chg: 1,
    volume: 100,
    amount: 1000,
    turnover: 1,
    is_limit_up: false,
    is_limit_down: false,
  }))
}

function Probe({ code, readonly }: { code: string; readonly?: boolean }) {
  const kline = useKLine(code, readonly === undefined ? {} : { readonly, strictLoading: true })
  return (
    <div>
      <div data-testid={`bars-${code}`}>{`${kline.view}:${kline.bars.length}:${kline.loading ? 'loading' : 'ready'}`}</div>
      <button type="button" onClick={() => kline.setView('week')}>
        周K-{code}
      </button>
      <button type="button" onClick={() => kline.setView('month')}>
        月K-{code}
      </button>
    </div>
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  resetReadonlyKlineCache()
  mocks.syncStock.mockResolvedValue({ rows: 0 })
})

test('旧页面默认行为保持不变：周K 短历史仍按既有逻辑补长历史（POST /sync）', async () => {
  mocks.stockDaily.mockResolvedValue(rows(20))
  render(<Probe code="COMPAT01" />)
  await waitFor(() => expect(screen.getByTestId('bars-COMPAT01').textContent).toBe('day:20:ready'))
  fireEvent.click(screen.getByRole('button', { name: '周K-COMPAT01' }))
  await waitFor(() => expect(mocks.syncStock).toHaveBeenCalledWith('COMPAT01', 500))
  await waitFor(() => expect(mocks.stockDaily.mock.calls.length).toBeGreaterThanOrEqual(3))
})

test('readonly=true：周/月/空日线均不发 syncStock，短历史只展示已有数据；同 key 在途请求去重', async () => {
  mocks.stockDaily.mockResolvedValue(rows(20))
  render(
    <>
      <Probe code="READONLY01" readonly />
      <Probe code="READONLY01" readonly />
    </>,
  )
  await waitFor(() => expect(screen.getAllByTestId('bars-READONLY01')[0].textContent).toBe('day:20:ready'))
  expect(mocks.syncStock).not.toHaveBeenCalled()
  const dayCalls = mocks.stockDaily.mock.calls.length
  expect(dayCalls).toBe(1)

  for (const button of screen.getAllByRole('button', { name: '周K-READONLY01' })) fireEvent.click(button)
  await waitFor(() =>
    expect(screen.getAllByTestId('bars-READONLY01').every((el) => el.textContent === 'week:20:ready')).toBe(true),
  )
  expect(mocks.syncStock).not.toHaveBeenCalled()
  expect(mocks.stockDaily.mock.calls.filter((call) => call[1]?.period === 'week')).toHaveLength(1)

  mocks.stockDaily.mockResolvedValue([])
  for (const button of screen.getAllByRole('button', { name: '月K-READONLY01' })) fireEvent.click(button)
  await waitFor(() =>
    expect(screen.getAllByTestId('bars-READONLY01').every((el) => el.textContent === 'month:0:ready')).toBe(true),
  )
  expect(mocks.syncStock).not.toHaveBeenCalled()
})
