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

function item(overrides: Record<string, unknown> = {}) {
  return {
    source: 'limit_pool',
    trade_date: '2026-11-05',
    status: 'VERIFIED_SOURCE',
    reason_codes: [],
    observed_rows: 42,
    expected_rows: null,
    observed_sectors: null,
    expected_sectors: null,
    completion_proof: true,
    latest_observation_date: '2026-11-05',
    latest_valid_snapshot: '2026-11-05',
    latest_attempt: null,
    note: null,
    ...overrides,
  }
}

function overview(asOf = '2026-11-05'): QualityOverview {
  return {
    database: 'test.db',
    as_of: asOf,
    days: 30,
    window_start: '2026-10-08',
    window_end: asOf,
    sources: ['limit_pool'],
    items: [item({ trade_date: asOf, latest_observation_date: asOf })],
  } as QualityOverview
}

function timeline(start = '2026-11-03', end = '2026-11-05'): QualityTimeline {
  return {
    database: 'test.db',
    source: 'limit_pool',
    days: 30,
    window_start: start,
    window_end: end,
    generated_at: '2026-11-05T20:00:00',
    points: [
      item({ trade_date: '2026-11-04', status: 'VERIFIED_SOURCE' }),
      item({ trade_date: '2026-11-05', status: 'NOT_COLLECTED' }),
    ],
  } as QualityTimeline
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

function renderPage(url = '/data-quality') {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <ThemeContext.Provider value={{ theme: 'light', toggle: () => {} }}>
        <AuthContext.Provider value={TEST_AUTH as never}>
          <DataQuality />
        </AuthContext.Provider>
      </ThemeContext.Provider>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  mocks.qualityOverview.mockResolvedValue(overview())
  mocks.qualityTimeline.mockResolvedValue(timeline())
})

test('A01：来源日与数据日不一致时同屏提示，定位按钮只移焦点不额外请求', async () => {
  mocks.qualityOverview.mockResolvedValue(overview('2026-11-05'))
  renderPage('/data-quality?date=2026-11-04')
  await screen.findByText(/来源日 2026-11-04 · 当前数据 2026-11-05 · 日期未对齐/)
  // 本轮不自动把 URL 日期传给接口
  expect(mocks.qualityOverview).toHaveBeenCalledWith(null, 30)
  expect(mocks.qualityTimeline).toHaveBeenCalledWith('limit_pool', 30)
  expect(mocks.qualityTimeline.mock.calls[0]).toHaveLength(2)

  const before = mocks.qualityOverview.mock.calls.length
  fireEvent.click(screen.getByRole('button', { name: '定位到日期选择' }))
  expect(document.activeElement?.id).toBe('quality-date-input')
  expect(mocks.qualityOverview.mock.calls.length).toBe(before)

  // 手动选择日期走原有控件处理函数；返回的实际日期为 D 后才撤下差异提示
  fireEvent.change(document.getElementById('quality-date-input')!, { target: { value: '2026-11-04' } })
  await waitFor(() =>
    expect(mocks.qualityOverview).toHaveBeenLastCalledWith('2026-11-04', 30),
  )
})

test('A01：来源日与返回日一致时单行显示观察日；非法日期给出无效提示', async () => {
  mocks.qualityOverview.mockResolvedValue(overview('2026-11-04'))
  const { unmount } = renderPage('/data-quality?date=2026-11-04')
  await screen.findByText('观察日 2026-11-04')
  expect(screen.queryByText(/日期未对齐/)).toBeNull()
  unmount()

  renderPage('/data-quality?date=2026-13-40')
  await screen.findByText(/来源日期无效/)
  expect(mocks.qualityOverview).toHaveBeenCalledWith(null, 30)
})

test('A02：来源时间线切换来源时标明更新中，等待期间不展示旧来源点位', async () => {
  let resolveNext: (value: QualityTimeline) => void = () => {}
  mocks.qualityTimeline
    .mockResolvedValueOnce(timeline())
    .mockImplementationOnce(
      () => new Promise<QualityTimeline>((resolve) => { resolveNext = resolve }),
    )
  renderPage()
  await screen.findByTitle('2026-11-05 · 未采集')

  fireEvent.change(screen.getByLabelText('来源'), { target: { value: 'sector_member' } })
  await waitFor(() => expect(screen.getByText(/正在更新来源时间线/)).toBeTruthy())
  expect(screen.getByText(/正在更新「板块成分快照」的时间线/)).toBeTruthy()
  expect(screen.queryByTitle('2026-11-05 · 未采集')).toBeNull()

  resolveNext({ ...timeline('2026-11-01', '2026-11-05'), source: 'sector_member' })
  await screen.findByTitle('2026-11-05 · 未采集')
  expect(screen.queryByText(/正在更新来源时间线/)).toBeNull()
  expect(mocks.qualityTimeline).toHaveBeenLastCalledWith('sector_member', 30)
})

test('A09：质量行提供等价键盘按钮，时间线提供可读明细', async () => {
  renderPage()
  await screen.findByText('涨停 / 炸板池')
  const table = within(screen.getByTestId('quality-table'))
  const rowButton = table.getByRole('button', { name: '涨停 / 炸板池' })
  expect(rowButton.getAttribute('aria-expanded')).toBe('false')
  fireEvent.click(rowButton)
  await screen.findByText('最近一次尝试')
  expect(rowButton.getAttribute('aria-expanded')).toBe('true')

  await screen.findByTitle('2026-11-05 · 未采集')
  expect(screen.getByText(/可读明细（2 日）/)).toBeTruthy()
})

test('A07：可信状态用蓝色语义加原文案，保留原始状态码', async () => {
  renderPage()
  await screen.findByText('涨停 / 炸板池')
  const badge = document.querySelector('[data-quality-status="VERIFIED_SOURCE"]')
  expect(badge).not.toBeNull()
  expect(badge!.className).toContain('text-accent')
  expect(badge!.className).not.toContain('text-up')
  expect(badge!.textContent).toContain('VERIFIED_SOURCE')
})
