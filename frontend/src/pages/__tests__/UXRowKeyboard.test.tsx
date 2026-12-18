import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'
import { AuthContext } from '../../lib/authContext'
import { ThemeContext } from '../../lib/themeContext'

const mocks = vi.hoisted(() => ({
  valuation: vi.fn(),
  valuationSeries: vi.fn(),
}))

vi.mock('../../api/client', () => ({
  api: {
    valuation: mocks.valuation,
    valuationSeries: mocks.valuationSeries,
  },
}))
vi.mock('../../components/EChart', () => ({ default: () => null }))

import Valuation from '../Valuation'

const TEST_AUTH = {
  me: { id: 1, username: 'tester', is_admin: false },
  checking: false,
  setUser: () => {},
  sessionExpired: false,
  logout: async () => true,
  logoutPending: false,
  retryLogout: async () => true,
  waitForLogoutIdle: async () => ({ status: 'clear' as const, live: 0, stale: 0 }),
}

function renderPage() {
  return render(
    <MemoryRouter>
      <ThemeContext.Provider value={{ theme: 'light', toggle: () => {} }}>
        <AuthContext.Provider value={TEST_AUTH as never}>
          <Valuation />
        </AuthContext.Provider>
      </ThemeContext.Provider>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  mocks.valuation.mockResolvedValue({
    as_of: '2026-11-04',
    market_tone: '偏冷',
    market_pct: 35,
    items: [
      {
        code: '000300.SH',
        name: '沪深300',
        as_of: '2026-11-04',
        pe_ttm: 12.3,
        pe_pct: 45,
        pb: 1.2,
        pb_pct: 40,
        tone: '偏冷',
        sample_years: 10,
      },
      {
        code: '000905.SH',
        name: '中证500',
        as_of: '2026-11-04',
        pe_ttm: 22.1,
        pe_pct: 70,
        pb: 1.8,
        pb_pct: 60,
        tone: '偏热',
        sample_years: 10,
      },
    ],
  })
  mocks.valuationSeries.mockResolvedValue({
    code: '000300.SH',
    name: '沪深300',
    points: [{ day: '2026-11-04', pe_ttm: 12.3, pb: 1.2 }],
  })
})

test('A09：估值行首列提供原生按钮，键盘/点击只触发一次请求且行点击仍有效', async () => {
  renderPage()
  await screen.findByText('沪深300')
  expect(mocks.valuationSeries).toHaveBeenCalledTimes(1)

  const button = screen.getByRole('button', { name: '中证500' })
  expect(button.getAttribute('aria-pressed')).toBe('false')
  fireEvent.click(button)
  await waitFor(() =>
    expect(mocks.valuationSeries).toHaveBeenLastCalledWith('000905.SH'),
  )
  // 按钮与行代理点击不会双触发
  expect(mocks.valuationSeries).toHaveBeenCalledTimes(2)
  await waitFor(() =>
    expect(screen.getByRole('button', { name: '中证500' }).getAttribute('aria-pressed')).toBe('true'),
  )

  fireEvent.click(screen.getByRole('button', { name: '沪深300' }).closest('td')!.parentElement!)
  await waitFor(() =>
    expect(mocks.valuationSeries).toHaveBeenLastCalledWith('000300.SH'),
  )
  expect(mocks.valuationSeries).toHaveBeenCalledTimes(3)
})
