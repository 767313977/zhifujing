import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'
import type { QualityOverview, QualityTimeline } from '../../api/types'
import { AuthContext } from '../../lib/authContext'
import { ThemeContext } from '../../lib/themeContext'

const mocks = vi.hoisted(() => ({
  qualityOverview: vi.fn(),
  qualityTimeline: vi.fn(),
}))

vi.mock('../../api/client', () => ({
  api: {
    qualityOverview: mocks.qualityOverview,
    qualityTimeline: mocks.qualityTimeline,
  },
}))

import DataQuality from '../DataQuality'

function item(overrides: Record<string, unknown>) {
  return {
    source: 'limit_pool',
    trade_date: '2026-09-24',
    status: 'VERIFIED_SOURCE',
    reason_codes: [],
    observed_rows: 42,
    expected_rows: null,
    observed_sectors: null,
    expected_sectors: null,
    completion_proof: true,
    latest_observation_date: '2026-09-24',
    latest_valid_snapshot: '2026-09-24',
    latest_attempt: null,
    note: null,
    ...overrides,
  }
}

function overview(): QualityOverview {
  return {
    database: 'test.db',
    as_of: '2026-09-24',
    days: 30,
    window_start: '2026-08-14',
    window_end: '2026-09-24',
    sources: ['stock_daily', 'limit_pool', 'sector_member', 'market_sentiment', 'auction_snapshot', 'trade_calendar'],
    items: [
      item({ source: 'stock_daily', observed_rows: 5000 }),
      item({
        source: 'limit_pool',
        status: 'PARTIAL',
        reasons: [],
        reason_codes: ['LATEST_ATTEMPT_FAILED_SNAPSHOT_RETAINED'],
        latest_attempt: { status: 'failed', created_at: '2026-09-24T20:00:00' },
        note: '旧快照保留',
      }),
      item({
        source: 'sector_member',
        status: 'PARTIAL',
        observed_rows: 1962,
        observed_sectors: 19,
        expected_sectors: 270,
        completion_proof: false,
        reason_codes: ['NO_MEMBERS_COMPLETION_LOG'],
        taxonomies: [{ taxonomy: 'kph_selected', observed_sectors: 19, expected_sectors: 270 }],
      }),
      item({ source: 'market_sentiment', status: 'NOT_COLLECTED', observed_rows: 0, reason_codes: ['SENTIMENT_NOT_COLLECTED'] }),
      item({ source: 'auction_snapshot', status: 'NOT_COLLECTED', observed_rows: 0, reason_codes: ['AUCTION_NOT_COLLECTED'] }),
      item({ source: 'trade_calendar', status: 'VERIFIED_SOURCE', observed_rows: 1 }),
    ],
  } as QualityOverview
}

function timeline(): QualityTimeline {
  return {
    database: 'test.db',
    source: 'limit_pool',
    days: 30,
    window_start: '2026-09-22',
    window_end: '2026-09-24',
    generated_at: '2026-09-24T20:00:00',
    points: [
      item({ trade_date: '2026-09-22', status: 'VERIFIED_SOURCE' }),
      item({ trade_date: '2026-09-23', status: 'PARTIAL' }),
      item({ trade_date: '2026-09-24', status: 'NOT_COLLECTED' }),
    ],
  } as QualityTimeline
}

beforeEach(() => {
  vi.clearAllMocks()
  mocks.qualityOverview.mockResolvedValue(overview())
  mocks.qualityTimeline.mockResolvedValue(timeline())
})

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

function renderPage(initialEntry = '/data-quality') {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <ThemeContext.Provider value={{ theme: 'light', toggle: () => {} }}>
        <AuthContext.Provider value={TEST_AUTH as never}>
          <DataQuality />
        </AuthContext.Provider>
      </ThemeContext.Provider>
    </MemoryRouter>,
  )
}

function table() {
  return within(screen.getByTestId('quality-table'))
}

test('renders sources, statuses and reason codes', async () => {
  renderPage()
  await waitFor(() => expect(table().getByText('个股日线')).toBeTruthy())
  expect(table().getByText('涨停 / 炸板池')).toBeTruthy()
  expect(table().getByText('板块成分快照')).toBeTruthy()
  expect(table().getByText('19 / 270')).toBeTruthy()
  expect(table().getByText(/LATEST_ATTEMPT_FAILED_SNAPSHOT_RETAINED/)).toBeTruthy()
  expect(screen.getByText(/只读诊断，不提供一键修复/)).toBeTruthy()
  expect(screen.getByText(/test\.db/)).toBeTruthy()
})

test('filter hides non-matching sources', async () => {
  renderPage()
  await waitFor(() => expect(table().getByText('个股日线')).toBeTruthy())
  fireEvent.click(screen.getByRole('button', { name: '未采集/不可验证' }))
  await waitFor(() => expect(table().queryByText('个股日线')).toBeNull())
  expect(table().getByText('市场情绪')).toBeTruthy()
  expect(table().getByText('集合竞价')).toBeTruthy()
})

test('expanding a row shows snapshot details', async () => {
  renderPage()
  await waitFor(() => expect(table().getByText('涨停 / 炸板池')).toBeTruthy())
  fireEvent.click(table().getByText('涨停 / 炸板池'))
  await waitFor(() => expect(screen.getByText('最近一次尝试')).toBeTruthy())
  expect(screen.getByText(/failed/)).toBeTruthy()
  expect(screen.getByText('旧快照保留')).toBeTruthy()
})

test('timeline renders one cell per trading day', async () => {
  renderPage()
  await waitFor(() => expect(mocks.qualityTimeline).toHaveBeenCalled())
  await waitFor(() => expect(screen.getByTitle('2026-09-24 · 未采集')).toBeTruthy())
})

test('V5.4 原因码同时显示中文短说明与英文原码供排查', async () => {
  renderPage()
  await waitFor(() => expect(table().getByText('涨停 / 炸板池')).toBeTruthy())
  const tableText = screen.getByTestId('quality-table').textContent ?? ''
  expect(tableText).toContain('最近一次采集失败，沿用旧快照')
  expect(tableText).toContain('LATEST_ATTEMPT_FAILED_SNAPSHOT_RETAINED')
  fireEvent.click(table().getByText('板块成分快照'))
  await waitFor(() => expect(screen.getAllByText(/缺成分完成证明/).length).toBeGreaterThan(0))
  expect(screen.getAllByText(/NO_MEMBERS_COMPLETION_LOG/).length).toBeGreaterThan(0)
})

test('V5.4 周末默认自然日给出提示，不把未采集误读为真实缺失；显式手选日期始终优先', async () => {
  mocks.qualityOverview.mockResolvedValue({ ...overview(), as_of: '2026-12-19' })
  renderPage()
  await waitFor(() => expect(document.querySelector('[data-quality-weekend-notice]')).not.toBeNull())
  const notice = document.querySelector('[data-quality-weekend-notice]') as HTMLElement
  expect(notice.textContent).toContain('2026-12-19')
  expect(notice.textContent).toContain('非交易日/周末')
  expect(notice.textContent).toContain('不等于采集失败')
  // 默认（未手选）仍按既有契约不传 date 参数
  expect(mocks.qualityOverview).toHaveBeenLastCalledWith(null, 30)
  // 显式选择日期后提示消失，且请求带上手选日期
  fireEvent.change(screen.getByLabelText('观察日') as HTMLInputElement, {
    target: { value: '2026-12-18' },
  })
  await waitFor(() => expect(mocks.qualityOverview).toHaveBeenLastCalledWith('2026-12-18', 30))
  await waitFor(() => expect(document.querySelector('[data-quality-weekend-notice]')).toBeNull())
  // 恢复默认观察日仍回到不传 date 的既有契约
  fireEvent.click(screen.getByRole('button', { name: '恢复默认观察日' }))
  await waitFor(() => expect(mocks.qualityOverview).toHaveBeenLastCalledWith(null, 30))
})

test('V5.4 时间线标题注明独立于观察日', async () => {
  renderPage()
  await waitFor(() => expect(screen.getByText(/时间线窗口/)).toBeTruthy())
  expect(screen.getByText(/独立于上方观察日，不随观察日变化/)).toBeTruthy()
})
