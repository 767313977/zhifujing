import { act, render, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'
import type { ChartOption } from '../../components/EChart'
import type { StockResearchValue } from '../../lib/stockResearchContext'

const mocks = vi.hoisted(() => ({
  stockProfile: vi.fn(),
  stockDde: vi.fn(),
  stockDaily: vi.fn(),
  options: [] as ChartOption[],
  echartMounts: vi.fn(),
  echartUnmounts: vi.fn(),
}))

vi.mock('../../api/client', () => ({
  api: {
    stockProfile: mocks.stockProfile,
    stockDde: mocks.stockDde,
    stockDaily: mocks.stockDaily,
    stockThemes: vi.fn(),
    stockLimitHistory: vi.fn(),
    stockLhb: vi.fn(),
    stockResearchContext: vi.fn(),
    syncStock: vi.fn(),
  },
  isNoDataError: (err: { status?: number }) => err?.status === 404,
}))

// 只替换画布宿主：真实 KLineChart / CHART 代理 / useChartThemeVersion 全程参与，
// 这里记录的是组件实际传入的 option（不是伪造换色）。
vi.mock('../../components/EChart', async () => {
  const React = await import('react')
  return {
    default: function FakeEChart({ option, height }: { option: ChartOption; height?: number }) {
      mocks.options.push(option)
      React.useEffect(() => {
        mocks.echartMounts()
        return () => mocks.echartUnmounts()
      }, [])
      return <div data-testid="fake-echart" data-height={height} />
    },
  }
})

vi.mock('../../lib/authContext', () => ({
  useAuth: () => ({ me: { id: 1, username: 'alice', is_admin: false }, checking: false }),
}))

import { clearResearchCache } from '../../lib/stockResearchCache'
import { StockResearchContext } from '../../lib/stockResearchContext'
import { WatchlistContext } from '../../lib/watchlistContext'
import StockResearchDrawer from '../../components/StockResearchDrawer'

const watchValue = { codes: new Set<string>(), isWatched: () => false, refresh: async () => {} }
const profile = {
  code: '600000', name: '合成银行', in_watchlist: false, note: null,
  latest: { trade_date: '2026-11-04', open: 10, high: 10.5, low: 9.9, close: 10.4, pct_chg: 2.5, volume: 1e6, amount: 1e9, turnover: 1.2, is_limit_up: false, is_limit_down: false },
  day_count: 120, first_date: '2026-05-01', last_date: '2026-11-04', limit_up_dates: [], lhb_count: 0,
  pct_chg_5d: 3.1, total_mv: 3e11, free_float_mv: 2e11, actual_turnover: 1.1, pe_forecast: 8.8, total_mv_asof: '2026-11-04', phase: null,
}
const dailyRows = Array.from({ length: 120 }, (_, i) => ({
  trade_date: `2026-${String(5 + Math.floor(i / 30)).padStart(2, '0')}-${String((i % 30) + 1).padStart(2, '0')}`,
  open: 10 + i * 0.01, high: 10.3 + i * 0.01, low: 9.8 + i * 0.01, close: 10.1 + i * 0.01,
  pct_chg: 1.2, volume: 1e6, amount: 1e7, turnover: 0.8, is_limit_up: i === 5, is_limit_down: false,
}))
const ddeRows = Array.from({ length: 30 }, (_, i) => ({
  trade_date: `2026-10-${String(i + 1).padStart(2, '0')}`, net_inflow: (i - 15) * 1e7, dde: i * 1e6,
}))

function value(overrides: Partial<StockResearchValue> = {}): StockResearchValue {
  return {
    code: '600000', sourcePage: '/research/workbench', selectedAsOfDate: '2026-11-04', open: true,
    activeTab: 'kline', openStockResearch: vi.fn(), closeStockResearch: vi.fn(),
    selectResearchTab: vi.fn(), multiWindowSync: true, setMultiWindowSync: vi.fn(), ...overrides,
  }
}

function renderDrawer(activeTab: 'kline' | 'funds') {
  return render(
    <MemoryRouter initialEntries={['/research/workbench']}>
      <WatchlistContext.Provider value={watchValue}>
        <StockResearchContext.Provider value={value({ activeTab })}>
          <StockResearchDrawer />
        </StockResearchContext.Provider>
      </WatchlistContext.Provider>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  mocks.options.length = 0
  clearResearchCache()
  document.documentElement.dataset.theme = 'light'
  mocks.stockProfile.mockResolvedValue(profile)
  mocks.stockDaily.mockResolvedValue(dailyRows)
  mocks.stockDde.mockResolvedValue({ code: '600000', name: '合成银行', days: 30, rows: ddeRows, note: null })
})

test('K 线页签：真实链路随 data-theme 重算色板，数据/加载次数/实例保持不变', async () => {
  renderDrawer('kline')
  await waitFor(() => expect(mocks.options.length).toBeGreaterThan(0))
  const latest = () => mocks.options.at(-1) as never
  const seriesOf = (option: never) => (option as { series: Array<Record<string, unknown>> }).series
  const lightCandle = seriesOf(latest())[0].itemStyle as Record<string, unknown>
  expect(lightCandle.color).toBe('transparent')
  expect(lightCandle.borderColor).toBe('#d92d20')
  expect(lightCandle.color0).toBe('#0a8458')
  const businessData = (option: never) =>
    (seriesOf(option)[0].data as Array<number[] | { value: number[]; itemStyle?: Record<string, unknown> }>).map(
      (item) => (Array.isArray(item) ? item : item.value),
    )
  const limitUpStyles = (option: never) =>
    (seriesOf(option)[0].data as Array<number[] | { value: number[]; itemStyle?: Record<string, unknown> }>)
      .filter((item) => !Array.isArray(item))
      .map((item) => (item as { itemStyle: Record<string, unknown> }).itemStyle)
  const lightData = JSON.stringify(businessData(latest()))
  expect(mocks.stockDaily).toHaveBeenCalledTimes(1)

  const before = mocks.options.length
  act(() => {
    document.documentElement.dataset.theme = 'dark'
    document.documentElement.setAttribute('data-theme', 'dark')
  })
  await waitFor(() => expect(mocks.options.length).toBeGreaterThan(before))
  const darkCandle = seriesOf(latest())[0].itemStyle as Record<string, unknown>
  expect(darkCandle.color).toBe('transparent')
  expect(darkCandle.borderColor).toBe('#ff7b72')
  expect(darkCandle.color0).toBe('#3fb950')
  // 业务数据逐字节一致；无额外加载；组件实例未销毁重建
  expect(JSON.stringify(businessData(latest()))).toBe(lightData)
  expect(limitUpStyles(latest())[0].borderColor).toBe('#ff4d40')
  expect(mocks.stockDaily).toHaveBeenCalledTimes(1)
  expect(mocks.stockDaily).toHaveBeenCalledWith('600000', { days: 120, fq: 'qfq', volAdjust: true, period: 'day' })
  expect(mocks.echartMounts).toHaveBeenCalledTimes(1)
  expect(mocks.echartUnmounts).not.toHaveBeenCalled()

  const afterDark = mocks.options.length
  act(() => {
    document.documentElement.dataset.theme = 'light'
    document.documentElement.setAttribute('data-theme', 'light')
  })
  await waitFor(() => expect(mocks.options.length).toBeGreaterThan(afterDark))
  const backCandle = seriesOf(latest())[0].itemStyle as Record<string, unknown>
  expect(backCandle.borderColor).toBe('#d92d20')
  expect(JSON.stringify(businessData(latest()))).toBe(lightData)
  expect(limitUpStyles(latest())[0].borderColor).toBe('#a11712')
  expect(mocks.stockDaily).toHaveBeenCalledTimes(1)
})

test('资金页签：真实链路随 data-theme 重算柱色，DDE 数据/加载次数/实例保持不变', async () => {
  renderDrawer('funds')
  await waitFor(() => expect(mocks.options.length).toBeGreaterThan(0))
  const optionOf = () => mocks.options.at(-1) as never
  const lightSeries = (optionOf() as { series: Array<Record<string, unknown>> }).series
  expect((lightSeries[0].itemStyle as Record<string, unknown>).color).toBe('#1b64da')
  const lightData = JSON.stringify(lightSeries[0].data)
  expect((lightSeries[0].data as number[]).length).toBe(10)
  expect(mocks.stockDde).toHaveBeenCalledTimes(1)
  expect(mocks.stockDde).toHaveBeenCalledWith('600000', 30, false)

  const before = mocks.options.length
  act(() => {
    document.documentElement.dataset.theme = 'dark'
    document.documentElement.setAttribute('data-theme', 'dark')
  })
  await waitFor(() => expect(mocks.options.length).toBeGreaterThan(before))
  const darkSeries = (optionOf() as { series: Array<Record<string, unknown>> }).series
  expect((darkSeries[0].itemStyle as Record<string, unknown>).color).toBe('#58a6ff')
  expect(JSON.stringify(darkSeries[0].data)).toBe(lightData)
  expect(mocks.stockDde).toHaveBeenCalledTimes(1)
  expect(mocks.echartMounts).toHaveBeenCalledTimes(1)
  expect(mocks.echartUnmounts).not.toHaveBeenCalled()
})

test('卸载时销毁图表一次，监听器随组件清理', async () => {
  const view = renderDrawer('kline')
  await waitFor(() => expect(mocks.options.length).toBeGreaterThan(0))
  view.unmount()
  expect(mocks.echartUnmounts).toHaveBeenCalledTimes(1)
})
test('图表 formatter 固定输入逐项输出一致，主题仅改变颜色属性', async () => {
  const strip = (html: string) => html.replace(/<[^>]+>/g, '|').replace(/\s+/g, ' ').trim()
  const view = renderDrawer('kline')
  await waitFor(() => expect(mocks.options.length).toBeGreaterThan(0))
  const opt = mocks.options.at(-1) as never as { tooltip: { formatter: (p: unknown) => string }; yAxis: Array<{ axisLabel?: { formatter?: (v: number) => string } }> }
  const htmlLight = opt.tooltip.formatter([{ dataIndex: 5 }])
  expect(htmlLight).toContain('开盘价')
  expect(htmlLight).toContain('收盘价')
  expect(htmlLight).toContain('成交量')
  expect(htmlLight).toContain('成交额')
  expect(htmlLight).toContain('换手')
  expect(htmlLight).toContain('2026-')
  expect(htmlLight).toContain('10.15')
  const yFmt = opt.yAxis[1].axisLabel?.formatter
  expect(yFmt).toBeTypeOf('function')
  expect(yFmt!(125000000)).toContain('股')
  expect(yFmt!(125000000)).toBe(yFmt!(125000000))
  const before = mocks.options.length
  act(() => { document.documentElement.dataset.theme = 'dark'; document.documentElement.setAttribute('data-theme', 'dark') })
  await waitFor(() => expect(mocks.options.length).toBeGreaterThan(before))
  const optDark = mocks.options.at(-1) as never as { tooltip: { formatter: (p: unknown) => string }; yAxis: Array<{ axisLabel?: { formatter?: (v: number) => string } }> }
  const htmlDark = optDark.tooltip.formatter([{ dataIndex: 5 }])
  expect(strip(htmlDark)).toBe(strip(htmlLight))
  expect(htmlDark).not.toBe(htmlLight)
  expect(htmlDark).toContain('#ff7b72')
  expect(htmlLight).toContain('#d92d20')
  expect(optDark.yAxis[1].axisLabel?.formatter?.(125000000)).toBe(yFmt!(125000000))
  view.unmount()

  renderDrawer('funds')
  await waitFor(() => expect(mocks.options.length).toBeGreaterThan(0))
  const f = mocks.options.at(-1) as never as { yAxis: { axisLabel: { formatter: (v: number) => string } }; series: Array<{ data: number[]; itemStyle: { color: string } }> }
  expect(f.yAxis.axisLabel.formatter(100000000)).toBe('1.0亿')
  expect(f.series[0].data).toEqual(ddeRows.slice(-10).map((r) => r.net_inflow))
  const beforeF = mocks.options.length
  act(() => { document.documentElement.dataset.theme = 'light'; document.documentElement.setAttribute('data-theme', 'light') })
  await waitFor(() => expect(mocks.options.length).toBeGreaterThan(beforeF))
  const f2 = mocks.options.at(-1) as never as { yAxis: { axisLabel: { formatter: (v: number) => string } }; series: Array<{ data: number[]; itemStyle: { color: string } }> }
  expect(f2.yAxis.axisLabel.formatter(100000000)).toBe(f.yAxis.axisLabel.formatter(100000000))
  expect(f2.series[0].data).toEqual(f.series[0].data)
  expect(f2.series[0].itemStyle.color).toBe('#1b64da')
  expect(f.series[0].itemStyle.color).toBe('#58a6ff')
})
