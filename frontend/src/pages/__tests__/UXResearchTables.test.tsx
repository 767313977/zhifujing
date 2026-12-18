import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'

import { api, researchApi } from '../../api/client'
import type {
  ResearchLowStartOut,
  ResearchSectorOut,
  ResearchStrategy,
  ResearchTrendOut,
} from '../../api/types'
import { AuthContext } from '../../lib/authContext'
import { ThemeContext } from '../../lib/themeContext'
import { WatchlistContext } from '../../lib/watchlistContext'
import type { WatchlistValue } from '../../lib/watchlistContext'
import Research from '../Research'

vi.mock('../../api/client', () => ({
  api: { addWatchlist: vi.fn() },
  researchApi: { meta: vi.fn(), trend: vi.fn(), lowStart: vi.fn(), sectorState: vi.fn() },
}))

const STRATEGY: ResearchStrategy = {
  id: 'trend_template',
  version: 'p0.2-2026-11-09',
  status: '研究假设：统计稳定性不足，未通过正式策略有效性验证',
}

function trendOut(rows: ResearchTrendOut['rows']): ResearchTrendOut {
  return {
    trade_date: '2026-09-24',
    data_latest: '2026-09-24',
    rows,
    coverage: { candidates: rows.length, with_boards: 1, bars: rows.length },
    strategy: STRATEGY,
  }
}

function trendRow(overrides: Partial<ResearchTrendOut['rows'][number]> = {}): ResearchTrendOut['rows'][number] {
  return {
    code: '000001',
    name: '测试银行',
    industry: '银行',
    trade_date: '2026-09-24',
    close: 12.3,
    ma20: 11.8,
    ma60: 11.2,
    ma120: 10.9,
    trend_days: 8,
    rps20: 90,
    rps60: 88,
    rps120: 80,
    amount_ratio20: 1.2,
    off_high60: -3.5,
    reasons: ['依据一', '依据二', '依据三', '依据四：完整长依据'],
    unmet: [],
    missing: [],
    state: '技术特征符合',
    strategy: STRATEGY,
    ...overrides,
  }
}

const WATCHLIST: WatchlistValue = {
  codes: new Set<string>(),
  isWatched: () => false,
  refresh: vi.fn(),
}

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
    <MemoryRouter initialEntries={['/research']}>
      <ThemeContext.Provider value={{ theme: 'light', toggle: () => {} }}>
        <AuthContext.Provider value={TEST_AUTH as never}>
          <WatchlistContext.Provider value={WATCHLIST}>
            <Research />
          </WatchlistContext.Provider>
        </AuthContext.Provider>
      </ThemeContext.Provider>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(researchApi.trend).mockResolvedValue(
    trendOut([
      trendRow({ code: '000001', name: '测试银行', reasons: ['r1', 'r2', 'r3', 'r4'] }),
      trendRow({ code: '600000', name: '另一只票', rps60: 70 }),
      trendRow({ code: '600001', name: '第三只票', rps60: null }),
    ]),
  )
  vi.mocked(researchApi.lowStart).mockResolvedValue({
    trade_date: '2026-09-24',
    rows: [],
    coverage: { candidates: 0, bars: 0 },
    strategy: STRATEGY,
  } as ResearchLowStartOut)
  vi.mocked(researchApi.sectorState).mockResolvedValue({
    trade_date: '2026-09-24',
    requested_date: '2026-09-24',
    rows: [],
    coverage: { days: 1, boards: 0, with_members: 0 },
    strategy: STRATEGY,
  } as ResearchSectorOut)
})

test('A06：三表使用 grid-table，RPS 列写明按 60 日排序并保留 aria-sort', async () => {
  renderPage()
  await screen.findByText('测试银行')
  const table = document.querySelector('table.grid-table')
  expect(table).not.toBeNull()
  expect(document.querySelector('table.data-table')).toBeNull()
  expect(screen.getByText('按60日')).toBeTruthy()
  const header = screen.getByRole('columnheader', { name: /RPS20\/60\/120/ })
  expect(header.getAttribute('aria-sort')).toBe('none')
  const button = screen.getByRole('button', { name: /RPS20\/60\/120/ })
  fireEvent.click(button)
  expect(header.getAttribute('aria-sort')).toBe('descending')
  fireEvent.click(button)
  expect(header.getAttribute('aria-sort')).toBe('ascending')
})

test('A13：摘要显示返回 X · 命中 Y，加自选失败为局部提示且保留查询结果', async () => {
  vi.mocked(api.addWatchlist).mockRejectedValue(new Error('写入失败'))
  renderPage()
  await screen.findByText('测试银行')
  expect(screen.getByText(/返回 3 · 命中 3/)).toBeTruthy()

  fireEvent.change(screen.getByLabelText('搜索'), { target: { value: '600000' } })
  await waitFor(() => expect(screen.queryByText('测试银行')).toBeNull())
  expect(screen.getByText(/返回 3 · 命中 1/)).toBeTruthy()
  expect(screen.getByText(/搜索仅过滤当前返回的 1 条命中（返回 3 条，非全市场排名）/)).toBeTruthy()

  fireEvent.change(screen.getByLabelText('搜索'), { target: { value: '' } })
  await screen.findByText('测试银行')
  fireEvent.click(screen.getAllByRole('button', { name: '+自选' })[0])
  await screen.findByText(/加入自选失败/)
  // 查询结果仍在页面上，没有被操作失败清空
  expect(screen.getByText('测试银行')).toBeTruthy()
  expect(screen.getByRole('table')).toBeTruthy()
})

test('A16：长依据保留前三项并提供可展开全文', async () => {
  renderPage()
  await screen.findByText('测试银行')
  expect(screen.getByText('r1；r2；r3')).toBeTruthy()
  const details = screen.getAllByText('展开全文')
  expect(details.length).toBeGreaterThan(0)
  const container = details[0].closest('details')
  expect(container?.textContent).toContain('r1；r2；r3；r4')
})

test('A02：研究页等待新条件时不展示旧结果，返回后只展示当前结果', async () => {
  let resolveSecond: (value: ResearchTrendOut) => void = () => {}
  vi.mocked(researchApi.trend)
    .mockResolvedValueOnce(trendOut([trendRow({ code: '000001', name: '旧结果股票' })]))
    .mockImplementationOnce(
      () => new Promise<ResearchTrendOut>((resolve) => { resolveSecond = resolve }),
    )
  renderPage()
  await screen.findByText('旧结果股票')

  fireEvent.change(screen.getByLabelText('交易日'), { target: { value: '2026-09-23' } })
  await waitFor(() => expect(screen.getAllByText(/正在更新…/).length).toBeGreaterThan(0))
  // 等待期间不把旧结果放在新条件下
  expect(screen.queryByText('旧结果股票')).toBeNull()
  expect(screen.queryByRole('table')).toBeNull()

  resolveSecond(trendOut([trendRow({ code: '600000', name: '新结果股票' })]))
  await screen.findByText('新结果股票')
  expect(screen.queryByText('旧结果股票')).toBeNull()
  expect(screen.queryByText(/正在更新…/)).toBeNull()
})
