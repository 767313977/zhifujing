/**
 * 路由与导航验收（ZFJ-PREMARKET-AUCTION-MIGRATION-R1）：
 * - 全局导航原「盘前」入口已替换为「竞价异动」「竞价承接」两个并列入口；
 * - /premarket 旧链接兼容重定向到 /premarket/auction-movers；
 * - 新两个路由可渲染各自页面；
 * - 原 /auction 路由与页面仍可打开（未删除、未改写）。
 */
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import App from '../../App'
import { ThemeProvider } from '../theme'

const summary = {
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
}

const auctionList = {
  trade_date: '2026-12-25',
  total: 1,
  shown: 1,
  rows: [
    {
      code: '601127',
      name: '赛力斯',
      price: 109,
      pre_close: 100.02,
      pct_chg: 8.98,
      open: 109,
      amount: 1_050_000_000,
      volume: 9_620_000,
      turnover: 1.82,
      volume_ratio: 5.4,
      float_mv: 164_000_000_000,
      total_mv: 192_000_000_000,
      limit_up: 110.02,
      limit_down: 90.02,
      consecutive: 3,
      auction_ratio: 4.21,
      amplitude: 2.6,
      free_float_mv: 82_000_000_000,
      free_turnover: 2.64,
      amount_ratio: 18.6,
      rank: 2,
      industry_rank: 1,
      prev_broken: false,
      prev_turnover: 8.4,
      committee_diff: 320_000,
      cancel_rate: 2.1,
      seal_ratio: 4.52,
      post_open_pct: 12.48,
      free_float_ratio: 42.7,
    },
  ],
  summary: {
    trade_date: '2026-12-25',
    prev_trade_date: '2026-12-24',
    prev_limit_count: 1,
    prev_limit_avg_pct: 8.98,
    prev_board_1: 0,
    prev_board_2: 0,
    prev_board_3plus: 1,
    prev_max_board: 3,
    up_count: 3000,
    down_count: 1800,
    flat_count: 300,
    limit_count: 1,
  },
}

const anomaly = {
  trade_date: '2026-12-25',
  prev_trade_date: '2026-12-24',
  group: 'prev_limit',
  sort: 'auction_amount',
  order: 'desc',
  limit: 300,
  total: 1,
  shown: 1,
  rows: [
    {
      trade_date: '2026-12-25',
      prev_trade_date: '2026-12-24',
      code: '601127',
      name: '赛力斯',
      industry: '汽车-汽车整车',
      concept: '华为汽车',
      concept_source: '开盘啦',
      concept_as_of: '2026-12-24',
      prev_limit_status: 'limit_up',
      prev_board_height: 3,
      auction_price: 109,
      auction_pct: 8.98,
      auction_amount: 1_050_000_000,
      yesterday_amount: 5_650_000_000,
      auction_amount_ratio: 18.58,
      post_open_price: 112.5,
      post_open_pct: 12.48,
      pct_change_after_auction: 3.5,
      auction_frame: '0926',
      post_open_frame: '0931',
      auction_quality_status: 'VALID',
      post_open_quality_status: 'VALID',
      data_quality_status: 'VALID',
      quality_reasons: [],
    },
  ],
  groups: [
    { group: 'prev_limit', label: '昨日涨停', total: 1, valid: 1, auction_valid_count: 1, post_open_valid_count: 1, fully_valid_count: 1, quality_status: 'INCOMPLETE', quality_reasons: [] },
    { group: 'prev_broken', label: '昨日炸板', total: 0, valid: 0, auction_valid_count: 0, post_open_valid_count: 0, fully_valid_count: 0, quality_status: 'INCOMPLETE', quality_reasons: [] },
    { group: 'prev_failed_relay', label: '昨日断板', total: 0, valid: 0, auction_valid_count: 0, post_open_valid_count: 0, fully_valid_count: 0, quality_status: 'INCOMPLETE', quality_reasons: [] },
    { group: 'all', label: '全部', total: 1, valid: 1, auction_valid_count: 1, post_open_valid_count: 1, fully_valid_count: 1, quality_status: 'INCOMPLETE', quality_reasons: [] },
  ],
  quality: {
    status: 'INCOMPLETE',
    reasons: ['POST_OPEN_MISSING'],
    warnings: [],
    frames: [],
    auction_count: 5200,
    result_count: 5180,
    post_open_count: 4950,
    auction_coverage_ratio: 0.98,
    auction_coverage_status: 'PARTIAL',
    post_open_coverage_ratio: 0.95,
    post_open_coverage_status: 'PARTIAL',
  },
}

function okResponse(data: unknown) {
  return {
    ok: true,
    status: 200,
    statusText: 'OK',
    json: async () => data,
  }
}

function notFound() {
  return {
    ok: false,
    status: 404,
    statusText: 'Not Found',
    json: async () => ({ detail: 'not found' }),
  }
}

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const raw = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
      const path = new URL(raw, 'http://localhost').pathname
      if (path === '/api/auth/me') return okResponse({ id: 1, username: 'review', is_admin: false })
      if (path === '/api/watchlist') return okResponse([])
      if (path === '/api/market/dates') return okResponse(['2026-12-25', '2026-12-24'])
      if (path === '/api/premarket/summary') return okResponse(summary)
      if (path === '/api/auction') return okResponse(auctionList)
      if (path === '/api/auction/anomaly') return okResponse(anomaly)
      if (path === '/api/auction/boards') return okResponse({ trade_date: '2026-12-25', items: [] })
      return notFound()
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderApp() {
  return render(
    <ThemeProvider>
      <App />
    </ThemeProvider>,
  )
}

test('全局导航用「竞价异动」「竞价承接」两个并列入口替换原「盘前」', async () => {
  window.history.pushState({}, '', '/premarket/auction-movers')
  renderApp()
  await waitFor(() => expect(screen.getByText('赛力斯')).toBeTruthy())
  const nav = screen.getByRole('navigation', { name: '主导航' })
  const labels = [...nav.querySelectorAll('a')].map((a) => a.textContent?.trim())
  expect(labels).toContain('竞价异动')
  expect(labels).toContain('竞价承接')
  expect(labels).not.toContain('盘前')
  const links = [...nav.querySelectorAll('a')]
  expect(links.find((a) => a.textContent?.includes('竞价异动'))?.getAttribute('href')).toBe(
    '/premarket/auction-movers',
  )
  expect(links.find((a) => a.textContent?.includes('竞价承接'))?.getAttribute('href')).toBe(
    '/premarket/auction-acceptance',
  )
})

test('旧 /premarket 链接重定向到竞价异动且不 404', async () => {
  window.history.pushState({}, '', '/premarket')
  renderApp()
  await waitFor(() => expect(window.location.pathname).toBe('/premarket/auction-movers'))
  await waitFor(() => expect(screen.getByText('赛力斯')).toBeTruthy())
  expect(screen.getAllByText('竞价异动').length).toBeGreaterThan(0)
})

test('/premarket/auction-acceptance 渲染竞价承接并显示承接变化率', async () => {
  window.history.pushState({}, '', '/premarket/auction-acceptance')
  renderApp()
  await waitFor(() => expect(screen.getByText('赛力斯')).toBeTruthy())
  expect(screen.getAllByText('竞价承接').length).toBeGreaterThan(0)
  expect(screen.getByText('+3.21%')).toBeTruthy()
})

test('原 /auction 路由与竞价强度/竞价异动行为保留', async () => {
  window.history.pushState({}, '', '/auction')
  renderApp()
  await waitFor(() => expect(screen.getByText('赛力斯')).toBeTruthy())
  expect(screen.getAllByText('竞价强度').length).toBeGreaterThan(0)
  expect(screen.getByRole('button', { name: '竞价异动' })).toBeTruthy()
})
