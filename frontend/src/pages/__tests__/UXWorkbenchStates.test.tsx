import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'
import type { Workbench } from '../../api/types'
import { ThemeProvider } from '../../lib/theme'

const mocks = vi.hoisted(() => ({
  workbench: vi.fn(),
  openStockResearch: vi.fn(),
}))

vi.mock('../../api/client', () => ({
  api: { workbench: mocks.workbench },
  isNoDataError: (err: { status?: number }) => err?.status === 404,
}))
vi.mock('../../lib/watchlistContext', () => ({
  useWatchlist: () => ({ isWatched: () => false }),
}))
vi.mock('../../lib/authContext', () => ({
  useAuth: () => ({ me: { id: 1, username: 'tester', is_admin: false }, checking: false }),
}))
vi.mock('../../lib/stockResearchContext', () => ({
  useStockResearch: () => ({ openStockResearch: mocks.openStockResearch }),
}))

import PostMarketWorkbench from '../PostMarketWorkbench'

function row(code: string, overrides: Record<string, unknown> = {}) {
  return {
    code,
    name: `合成${code}`,
    sector_codes: ['A01'],
    sector_count: 1,
    state: 'first_board',
    state_label: '首板',
    consecutive: 1,
    first_seal_time: '09:35',
    pct_chg: 10,
    outcome_pct_chg: 5,
    outcome_close: 10.5,
    limit_up_again: true,
    ...overrides,
  }
}

function payload(overrides: Partial<Workbench> = {}): Workbench {
  return {
    as_of: '2026-11-04',
    data_as_of: '2026-11-05',
    quality_version: 'workbench-quality-v1',
    scope: { sector_codes: ['A01'], mode: 'AND', market: 'all', view: 'overview' },
    sentiment: {
      status: 'PARTIAL',
      as_of: '2026-11-04',
      summary: { limit_up_count: 50, broken_rate: 20, max_consecutive: 3, advance_ratio: 60 },
      reasons: [],
    },
    promotion: {
      status: 'VERIFIED',
      prev_date: '2026-11-03',
      levels: [],
      reasons: [],
    },
    resonance: {
      status: 'PARTIAL',
      coverage: {
        member_observed_rows: 100,
        member_unique_count: 20,
        member_completion_proof: false,
        observed_sectors: 1,
        expected_sectors: 1,
        observed_limit_up_count: 3,
        observed_limit_up_ratio: 15,
        ratio_scope: 'OBSERVED_SAMPLE_ONLY',
      },
      state_counts: { first_board: 2 },
      member_snapshot_date: '2026-11-04',
      pit: { member_snapshot_known_by: 'PRIOR_DAY' },
      reasons: [],
      warnings: [],
    },
    outcome: {
      status: 'VERIFIED',
      outcome_date: '2026-11-05',
      stats: {
        sample_count: 1,
        valid_count: 1,
        missing_count: 0,
        avg_pct: 5,
        median_pct: 5,
        outcome_up_count: 1,
        outcome_down_count: 0,
        outcome_flat_count: 0,
        up_ratio: 100,
        limit_up_again_count: 1,
        limit_up_again_ratio: 100,
        not_limit_up_count: 0,
        unverifiable_count: 0,
      },
      by_state: {},
      reasons: [],
    },
    quality: {
      version: 'data-quality-v2',
      sources: [
        {
          source: 'limit_pool',
          status: 'VERIFIED_SOURCE',
          combined_view_status: 'VERIFIED_SOURCE',
          completion_proof: true,
          reason_codes: [],
        },
      ],
      warnings: [],
    },
    pagination: { total: 1, shown: 1, has_more: false },
    rows: [row('600000')],
    warnings: [],
    notes: [],
    ...overrides,
  }
}

function renderPage(url = '/research/workbench?date=2026-11-04&sector_codes=A01') {
  return render(
    <ThemeProvider>
      <MemoryRouter initialEntries={[url]}>
        <PostMarketWorkbench />
      </MemoryRouter>
    </ThemeProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  mocks.workbench.mockResolvedValue(payload())
})

test('A03：NOT_SELECTED 不显示已观测 0 只 / D+1 未成熟，保留原状态码', async () => {
  const data = payload()
  data.scope.sector_codes = []
  data.resonance = { ...data.resonance, status: 'NOT_SELECTED', coverage: null, member_snapshot_date: null }
  data.outcome = { ...data.outcome, status: 'NOT_SELECTED', stats: null, outcome_date: null, by_state: {} }
  mocks.workbench.mockResolvedValue(data)
  renderPage('/research/workbench?date=2026-11-04')
  await screen.findByText('盘后主线研究工作台')
  await waitFor(() => expect(screen.getAllByText(/未选板块，暂无对应统计/).length).toBeGreaterThan(0))
  expect(screen.queryByText(/已观测 0 只/)).toBeNull()
  expect(screen.queryByText(/待观察（D\+1 未成熟/)).toBeNull()
  expect(document.querySelector('[data-quality-status="NOT_SELECTED"]')).not.toBeNull()
})

test('A03：PENDING / NOT_COLLECTED / UNVERIFIABLE / SOURCE_ERROR 各自给出明确含义', async () => {
  const data = payload()
  data.outcome = { ...data.outcome, status: 'PENDING', stats: null }
  mocks.workbench.mockResolvedValue(data)
  const { unmount } = renderPage()
  await screen.findByText(/待观察（D\+1 未成熟，不显示 0%）/)
  expect(document.querySelector('[data-quality-status="PENDING"]')).not.toBeNull()
  unmount()

  const cases: [string, RegExp][] = [
    ['NOT_COLLECTED', /未采集：当前样本未采集/],
    ['UNVERIFIABLE', /不可验证（UNVERIFIABLE）/],
    ['UNVERIFIED', /不可验证（UNVERIFIED）/],
    ['SOURCE_ERROR', /查询异常：未取得统计结果/],
  ]
  for (const [status, text] of cases) {
    const next = payload()
    next.outcome = { ...next.outcome, status, stats: null }
    mocks.workbench.mockResolvedValue(next)
    const view = renderPage()
    await view.findByText(text)
    expect(document.querySelector(`[data-quality-status="${status}"]`)).not.toBeNull()
    view.unmount()
  }
})

test('A03：显式 0 仍按原义展示，不被当成缺失', async () => {
  const data = payload()
  data.resonance = {
    ...data.resonance,
    coverage: {
      ...data.resonance.coverage!,
      member_unique_count: 0,
      observed_limit_up_count: 0,
      observed_limit_up_ratio: 0,
    },
  }
  mocks.workbench.mockResolvedValue(data)
  renderPage()
  await screen.findByText(/已观测 0 只/)
})

test('A02 / A12：等待新条件时旧行与旧复制入口不展示；逐券复制标明本页范围', async () => {
  let resolveSecond: (value: Workbench) => void = () => {}
  const first = payload({
    as_of: '2026-11-04',
    pagination: { total: 126, shown: 1, has_more: true },
  })
  mocks.workbench
    .mockResolvedValueOnce(first)
    .mockImplementationOnce(
      () => new Promise<Workbench>((resolve) => { resolveSecond = resolve }),
    )
  renderPage('/research/workbench?date=2026-11-04&sector_codes=A01')
  await screen.findByText('合成600000')
  expect(screen.getByText('本页 1 / 共 126')).toBeTruthy()
  expect(screen.getByText('复制本页整表')).toBeTruthy()
  expect(screen.getByText('复制本页代码')).toBeTruthy()

  fireEvent.change(screen.getByDisplayValue('2026-11-04'), { target: { value: '2026-11-03' } })
  await waitFor(() => expect(screen.getAllByText(/正在更新/).length).toBeGreaterThan(0))
  expect(screen.queryByText('合成600000')).toBeNull()
  expect(screen.queryByRole('button', { name: /复制本页/ })).toBeNull()

  resolveSecond(payload({ as_of: '2026-11-03', rows: [row('600001')] }))
  await screen.findByText('合成600001')
  expect(screen.queryByText('合成600000')).toBeNull()
})

test('A07：可信状态使用蓝色文字而非行情红，原始状态码保留', async () => {
  renderPage()
  await screen.findByRole('link', { name: '合成600000' })
  const badge = document.querySelector('[data-quality-status="VERIFIED"]')
  expect(badge).not.toBeNull()
  expect(badge!.className).toContain('text-accent')
  expect(badge!.className).not.toContain('text-up')
  expect(badge!.textContent).toContain('VERIFIED')
})
