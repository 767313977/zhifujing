import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'
import { WatchlistContext } from '../../lib/watchlistContext'
import type {
  AuctionAnomaly,
  AuctionAnomalyFrame,
  AuctionAnomalyRow,
  PremarketSummary,
} from '../../api/types'

const mocks = vi.hoisted(() => ({
  dates: vi.fn(),
  auctionAnomaly: vi.fn(),
  premarketSummary: vi.fn(),
}))

vi.mock('../../api/client', () => ({
  api: {
    dates: mocks.dates,
    auctionAnomaly: mocks.auctionAnomaly,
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

import PremarketAuctionAcceptance from '../PremarketAuctionAcceptance'

const watchValue = {
  codes: new Set<string>(),
  isWatched: () => false,
  refresh: async () => {},
}

function row(code: string, overrides: Partial<AuctionAnomalyRow> = {}): AuctionAnomalyRow {
  return {
    trade_date: '2026-12-25',
    prev_trade_date: '2026-12-24',
    code,
    name: `票${code}`,
    industry: '计算机-软件开发',
    concept: '算力',
    concept_source: '开盘啦',
    concept_as_of: '2026-12-24',
    prev_limit_status: 'limit_up',
    prev_board_height: 2,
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
    ...overrides,
  }
}

function frame(hhmm: string, kind: string): AuctionAnomalyFrame {
  return {
    scheduled_frame: hhmm,
    frame_kind: kind,
    late: false,
    actual_started_at: `2026-12-25T${hhmm.slice(0, 2)}:${hhmm.slice(2)}:05+08:00`,
    source_quote_time: `20261225${hhmm}05`,
    source_quote_time_min: `20261225${hhmm}05`,
    raw_source_quote_time_min: `20261225${hhmm}05`,
    raw_source_quote_time_max: `20261225${hhmm}05`,
    requested_codes: 5200,
    returned_codes: 5200,
    valid_codes: 5180,
    dropped_old_quote: 0,
    dropped_stale_quote: 0,
    dropped_newer_quote: 0,
    dropped_unknown_quote: 0,
    source_time_unknown: 0,
    source_time_unknown_count: 0,
    source_time_unknown_codes_truncated: false,
    dropped_old_codes_truncated: false,
    dropped_stale_codes_truncated: false,
    dropped_newer_codes_truncated: false,
    dropped_unknown_codes_truncated: false,
    failed_batches: 0,
    total_batches: 26,
    written_codes: 5180,
    already_covered_codes: 0,
    ignored_not_newer_codes: 0,
    fetch_requested_codes: 5200,
    eligible_existing_codes: 5200,
    raw_returned_codes: 5200,
    missing_quote_codes: 20,
    filtered_out_codes: 0,
    coverage_ratio: hhmm === '0926' ? 0.98 : 0.95,
    coverage_status: 'PARTIAL',
    quote_times_count: 5180,
    noop: false,
    status: 'ok',
    reason: null,
    elapsed_ms: 120,
  }
}

function payload(overrides: Partial<AuctionAnomaly> = {}): AuctionAnomaly {
  const rows = [row('601127'), row('002230', { auction_price: 52.3, post_open_price: 53.9 })]
  const groups = [
    { group: 'prev_limit' as const, label: '昨日涨停', total: 2, valid: 2, auction_valid_count: 2, post_open_valid_count: 2, fully_valid_count: 2, quality_status: 'INCOMPLETE', quality_reasons: [] },
    { group: 'prev_broken' as const, label: '昨日炸板', total: 0, valid: 0, auction_valid_count: 0, post_open_valid_count: 0, fully_valid_count: 0, quality_status: 'INCOMPLETE', quality_reasons: [] },
    { group: 'prev_failed_relay' as const, label: '昨日断板', total: 0, valid: 0, auction_valid_count: 0, post_open_valid_count: 0, fully_valid_count: 0, quality_status: 'INCOMPLETE', quality_reasons: [] },
    { group: 'all' as const, label: '全部', total: 2, valid: 2, auction_valid_count: 2, post_open_valid_count: 2, fully_valid_count: 2, quality_status: 'INCOMPLETE', quality_reasons: [] },
  ]
  return {
    trade_date: '2026-12-25',
    prev_trade_date: '2026-12-24',
    group: 'prev_limit',
    sort: 'auction_amount',
    order: 'desc',
    limit: 300,
    total: rows.length,
    shown: rows.length,
    rows,
    groups,
    quality: {
      status: 'INCOMPLETE',
      reasons: ['POST_OPEN_MISSING'],
      warnings: [],
      frames: [frame('0926', 'result'), frame('0931', 'post_open')],
      auction_count: 5200,
      result_count: 5180,
      post_open_count: 4950,
      auction_coverage_ratio: 0.98,
      auction_coverage_status: 'PARTIAL',
      post_open_coverage_ratio: 0.95,
      post_open_coverage_status: 'PARTIAL',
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
    limit_up: [
      {
        code: '601127',
        name: '赛力斯',
        pool_type: '涨停',
        consecutive: 2,
        prev_close: 100.02,
        prev_high: 100.02,
        auction_price: 109,
        auction_pct: 8.98,
        post_open_pct: 12.48,
        status: '高开',
      },
    ],
    wudao: [],
    watchlist: [],
    ...overrides,
  }
}

function renderPage() {
  return render(
    <MemoryRouter>
      <WatchlistContext.Provider value={watchValue}>
        <PremarketAuctionAcceptance />
      </WatchlistContext.Provider>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  mocks.dates.mockResolvedValue(['2026-12-25', '2026-12-24'])
  mocks.auctionAnomaly.mockResolvedValue(payload())
  mocks.premarketSummary.mockResolvedValue(summaryPayload())
})

test('renders tabs, trade dates, quality, computed acceptance ratio and formula', async () => {
  renderPage()
  await waitFor(() => expect(screen.getByText('票601127')).toBeTruthy())
  expect(screen.getAllByText('竞价异动').length).toBeGreaterThan(0)
  expect(screen.getAllByText('竞价承接').length).toBeGreaterThan(0)
  expect(screen.getAllByText('2026-12-25').length).toBeGreaterThan(0)
  expect(screen.getAllByText(/2026-12-24/).length).toBeGreaterThan(0)
  expect(screen.getByText('+3.21%')).toBeTruthy()
  expect(screen.getByText('+3.06%')).toBeTruthy()
  expect(screen.getAllByText('+12.48%').length).toBeGreaterThan(0)
  expect(screen.getAllByText('+3.50pp').length).toBeGreaterThan(0)
  expect(screen.getAllByText(/09:31 观测价 ÷ 09:25 竞价价 − 1/).length).toBeGreaterThan(0)
  expect(screen.getByText('0926 覆盖率')).toBeTruthy()
  expect(screen.getByText('开盘状态')).toBeTruthy()
  await waitFor(() => expect(screen.getByText('高开')).toBeTruthy())
  expect(screen.getAllByText('98.0%（PARTIAL）').length).toBeGreaterThan(0)
  expect(screen.getByText(/帧级采集质量（2 帧）/)).toBeTruthy()
  await waitFor(() =>
    expect(mocks.premarketSummary).toHaveBeenCalledWith('2026-12-25'),
  )
  const link = screen.getByText('票601127').closest('a')
  expect(link?.getAttribute('href')).toBe('/stock/601127')
})

test('missing 09:31 shows 开盘观测数据缺失 / 待观察 and never fabricates values', async () => {
  mocks.auctionAnomaly.mockResolvedValue(
    payload({
      rows: [
        row('600001', {
          prev_limit_status: 'broken',
          post_open_price: null,
          post_open_pct: null,
          pct_change_after_auction: null,
          post_open_frame: null,
          post_open_quality_status: 'NO_QUOTE',
          data_quality_status: 'INCOMPLETE',
          quality_reasons: ['NO_POST_OPEN_QUOTE'],
        }),
        row('600002', {
          post_open_price: null,
          post_open_pct: null,
          pct_change_after_auction: null,
          post_open_frame: null,
          post_open_quality_status: 'PENDING',
          data_quality_status: 'PENDING',
          quality_reasons: ['POST_OPEN_PENDING'],
        }),
        row('600003', {
          post_open_price: 999.99,
          post_open_pct: null,
          pct_change_after_auction: null,
          post_open_quality_status: 'SOURCE_TIME_UNKNOWN',
          data_quality_status: 'SOURCE_TIME_UNKNOWN',
          quality_reasons: ['SOURCE_TIME_UNKNOWN'],
        }),
      ],
    }),
  )
  renderPage()
  await waitFor(() => expect(screen.getByText('票600001')).toBeTruthy())
  expect(screen.getAllByText('开盘观测数据缺失').length).toBeGreaterThanOrEqual(4)
  expect(screen.getAllByText('待观察（9:31 尚未到达）').length).toBeGreaterThanOrEqual(2)
  // SOURCE_TIME_UNKNOWN 的原始 09:31 价格不得作为有效观测展示
  expect(screen.queryByText('999.99')).toBeNull()
  expect(screen.queryByText('0.00%')).toBeNull()
  expect(screen.queryByText('-100.00%')).toBeNull()
  expect(screen.getAllByText(/没有 0931 开盘后报价/).length).toBeGreaterThan(0)
})

test('non-VALID auction quality blocks computed ratio but keeps valid post-open value', async () => {
  mocks.auctionAnomaly.mockResolvedValue(
    payload({
      rows: [
        row('600010', {
          auction_quality_status: 'INCOMPLETE',
          post_open_quality_status: 'VALID',
          post_open_price: 50,
          post_open_pct: 4,
          pct_change_after_auction: null,
          data_quality_status: 'INCOMPLETE',
          quality_reasons: ['FRAME_0926_PARTIAL'],
        }),
        row('600011', {
          auction_price: null,
          auction_pct: null,
          auction_amount: null,
          auction_amount_ratio: null,
          auction_frame: null,
          auction_quality_status: 'FRAME_MISSING',
          data_quality_status: 'FRAME_MISSING',
          quality_reasons: ['NO_0926_QUOTE'],
        }),
      ],
    }),
  )
  renderPage()
  await waitFor(() => expect(screen.getByText('票600010')).toBeTruthy())
  expect(screen.getByText('50.00')).toBeTruthy()
  // 09:31 观测涨幅仍按现有 post_open_pct 展示（VALID 承接）
  expect(screen.getByText('+4.00%')).toBeTruthy()
  // 竞价质量非 VALID 时承接变化率列为「—」，不计算伪造数值（50/109−1=-54.13% 不得出现）
  expect(screen.queryByText('-54.13%')).toBeNull()
  expect(screen.getAllByText('—').length).toBeGreaterThan(0)
  expect(screen.getAllByText(/缺少 0926 竞价终值|缺少 0926 帧/).length).toBeGreaterThan(0)
})

test('group tabs request the selected anomaly group', async () => {
  mocks.auctionAnomaly.mockImplementation((options: { group?: string }) =>
    Promise.resolve(payload({ group: options.group === 'prev_broken' ? 'prev_broken' : 'prev_limit' })),
  )
  renderPage()
  await waitFor(() => expect(mocks.auctionAnomaly).toHaveBeenCalled())
  fireEvent.click(screen.getByRole('button', { name: /昨日炸板/ }))
  await waitFor(() =>
    expect(mocks.auctionAnomaly).toHaveBeenLastCalledWith(
      expect.objectContaining({ group: 'prev_broken' }),
    ),
  )
  fireEvent.click(screen.getByRole('button', { name: /^全部/ }))
  await waitFor(() =>
    expect(mocks.auctionAnomaly).toHaveBeenLastCalledWith(
      expect.objectContaining({ group: 'all' }),
    ),
  )
})

test('sortable headers request server-side sort both directions', async () => {
  renderPage()
  await waitFor(() => expect(mocks.auctionAnomaly).toHaveBeenCalled())
  fireEvent.click(screen.getByRole('button', { name: /09:25 竞价涨幅/ }))
  await waitFor(() =>
    expect(mocks.auctionAnomaly).toHaveBeenLastCalledWith(
      expect.objectContaining({ sort: 'auction_pct', order: 'desc' }),
    ),
  )
  fireEvent.click(screen.getByRole('button', { name: /09:25 竞价涨幅/ }))
  await waitFor(() =>
    expect(mocks.auctionAnomaly).toHaveBeenLastCalledWith(
      expect.objectContaining({ sort: 'auction_pct', order: 'asc' }),
    ),
  )
  fireEvent.click(screen.getByRole('button', { name: /9:25→9:31 涨幅变化/ }))
  await waitFor(() =>
    expect(mocks.auctionAnomaly).toHaveBeenLastCalledWith(
      expect.objectContaining({ sort: 'post_open_change', order: 'desc' }),
    ),
  )
})

test('empty and error states are explicit', async () => {
  mocks.auctionAnomaly.mockResolvedValueOnce(
    payload({
      rows: [],
      total: 0,
      shown: 0,
      groups: [
        { group: 'prev_limit', label: '昨日涨停', total: 0, valid: 0, auction_valid_count: 0, post_open_valid_count: 0, fully_valid_count: 0, quality_status: 'NOT_COLLECTED', quality_reasons: ['PREV_LIMIT_POOL_MISSING'] },
        { group: 'prev_broken', label: '昨日炸板', total: 0, valid: 0, auction_valid_count: 0, post_open_valid_count: 0, fully_valid_count: 0, quality_status: 'NOT_COLLECTED', quality_reasons: [] },
        { group: 'prev_failed_relay', label: '昨日断板', total: 0, valid: 0, auction_valid_count: 0, post_open_valid_count: 0, fully_valid_count: 0, quality_status: 'NOT_COLLECTED', quality_reasons: [] },
        { group: 'all', label: '全部', total: 0, valid: 0, auction_valid_count: 0, post_open_valid_count: 0, fully_valid_count: 0, quality_status: 'NOT_COLLECTED', quality_reasons: [] },
      ],
      quality: {
        ...payload().quality,
        status: 'NOT_COLLECTED',
        reasons: ['NO_AUCTION_SNAPSHOT'],
        frames: [],
        auction_count: 0,
        result_count: 0,
        post_open_count: 0,
        auction_coverage_ratio: null,
        auction_coverage_status: null,
        post_open_coverage_ratio: null,
        post_open_coverage_status: null,
      },
    }),
  )
  const first = renderPage()
  await waitFor(() => expect(screen.getByText('该分类暂无可信样本。')).toBeTruthy())
  expect(screen.getAllByText('未采集').length).toBeGreaterThan(0)
  first.unmount()

  mocks.auctionAnomaly.mockRejectedValueOnce(new Error('接口炸了'))
  renderPage()
  await waitFor(() => expect(screen.getByText(/加载失败/)).toBeTruthy())
  expect(screen.getAllByText(/接口炸了/).length).toBeGreaterThan(0)
})

test('date change clears old rows and late stale response cannot overwrite', async () => {
  let resolveFirst: (value: AuctionAnomaly) => void = () => {}
  let resolveSecond: (value: AuctionAnomaly) => void = () => {}
  mocks.auctionAnomaly
    .mockImplementationOnce(() => new Promise((resolve) => (resolveFirst = resolve)))
    .mockImplementationOnce(() => new Promise((resolve) => (resolveSecond = resolve)))

  renderPage()
  await waitFor(() => expect(mocks.auctionAnomaly).toHaveBeenCalledTimes(1))
  fireEvent.change(screen.getByLabelText('交易日期'), { target: { value: '2026-12-24' } })
  await waitFor(() => expect(mocks.auctionAnomaly).toHaveBeenCalledTimes(2))

  resolveSecond(payload({ trade_date: '2026-12-24', rows: [row('600009')] }))
  await waitFor(() => expect(screen.getByText('票600009')).toBeTruthy())
  resolveFirst(payload({ trade_date: '2026-12-25', rows: [row('601127')] }))
  await waitFor(() => expect(screen.getByText('票600009')).toBeTruthy())
  expect(screen.queryByText('票601127')).toBeNull()
})
