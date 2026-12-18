import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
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

import * as klinePeriod from '../klinePeriod'
import { resetReadonlyKlineCache, useKLine } from '../klinePeriod'

function rows(dates: string[], close = 10): StockDailyRow[] {
  return dates.map((trade_date) => ({
    trade_date,
    open: close - 0.2,
    high: close + 0.5,
    low: close - 0.5,
    close,
    pct_chg: 1,
    volume: 100,
    amount: 1000,
    turnover: 1,
    is_limit_up: false,
    is_limit_down: false,
  }))
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function Probe({
  code,
  readonly = true,
  sessionKey,
}: {
  code: string
  readonly?: boolean
  sessionKey?: string
}) {
  const options = { readonly, strictLoading: true, sessionKey } as Parameters<typeof useKLine>[1]
  const kline = useKLine(code, options)
  return (
    <div>
      <div data-testid={`bars-${code}`}>
        {`${kline.view}:${kline.fq}:${kline.volAdjust ? 1 : 0}:${kline.bars.length}:${kline.loading ? 'loading' : 'ready'}:${kline.bars
          .map((bar) => `${bar.date}@${bar.close}`)
          .join('|')}`}
      </div>
      <button type="button" onClick={() => kline.reload()}>
        reload-{code}
      </button>
      <button type="button" onClick={() => kline.setView('day')}>
        day
      </button>
      <button type="button" onClick={() => kline.setView('week')}>
        week
      </button>
      <button type="button" onClick={() => kline.setView('month')}>
        month
      </button>
      <button type="button" onClick={() => kline.setFq('qfq')}>
        qfq
      </button>
      <button type="button" onClick={() => kline.setFq('hfq')}>
        hfq
      </button>
      <button type="button" onClick={() => kline.setFq('none')}>
        none
      </button>
    </div>
  )
}

beforeEach(() => {
  vi.restoreAllMocks()
  mocks.stockDaily.mockReset()
  mocks.syncStock.mockReset()
  resetReadonlyKlineCache()
  mocks.syncStock.mockResolvedValue({ rows: 0 })
})

test('N21 人工时钟：TTL 内复用/过期重取，显式重试绕过旧结果返回新 marker', async () => {
  let now = Date.parse('2026-12-18T02:00:00Z')
  vi.spyOn(Date, 'now').mockImplementation(() => now)
  mocks.stockDaily
    .mockResolvedValueOnce(rows(['2026-09-01'], 10))
    .mockResolvedValueOnce(rows(['2026-09-02'], 20))
    .mockResolvedValueOnce(rows(['2026-09-03'], 30))

  const first = render(<Probe code="CACHE21" />)
  await waitFor(() => expect(screen.getByTestId('bars-CACHE21').textContent).toContain('2026-09-01@10'))
  expect(mocks.stockDaily).toHaveBeenCalledTimes(1)

  // TTL 内第二个实例命中缓存，不重复 GET
  const second = render(<Probe code="CACHE21" />)
  await waitFor(() =>
    expect(screen.getAllByTestId('bars-CACHE21').every((el) => el.textContent?.includes('2026-09-01@10'))).toBe(true),
  )
  expect(mocks.stockDaily).toHaveBeenCalledTimes(1)

  // 显式重试：即使仍在 30s 内也必须绕过旧缓存，返回新 marker
  fireEvent.click(screen.getAllByRole('button', { name: 'reload-CACHE21' })[0])
  await waitFor(() =>
    expect(screen.getAllByTestId('bars-CACHE21')[0].textContent).toContain('2026-09-02@20'),
  )
  expect(mocks.stockDaily).toHaveBeenCalledTimes(2)
  second.unmount()
  first.unmount()

  // 人工时钟推进超过 TTL：陈旧项在读取/写入时淘汰并重新取数
  now += 30_001
  const third = render(<Probe code="CACHE21" />)
  await waitFor(() => expect(screen.getByTestId('bars-CACHE21').textContent).toContain('2026-09-03@30'))
  expect(mocks.stockDaily).toHaveBeenCalledTimes(3)
  third.unmount()
})

test('N22 快速 code/period/fq 切换乱序：终态只呈现最后一次；同 key 并发仅一次 GET', async () => {
  const shared = deferred<StockDailyRow[]>()
  mocks.stockDaily.mockReturnValueOnce(shared.promise)
  const pair = render(
    <>
      <Probe code="RACE01" />
      <Probe code="RACE01" />
    </>,
  )
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledTimes(1))
  expect(screen.getAllByTestId('bars-RACE01').every((el) => el.textContent?.includes('loading'))).toBe(true)
  await act(async () => {
    shared.resolve(rows(['2026-09-01'], 10))
  })
  await waitFor(() =>
    expect(screen.getAllByTestId('bars-RACE01').every((el) => el.textContent?.includes('2026-09-01@10'))).toBe(true),
  )
  expect(mocks.stockDaily).toHaveBeenCalledTimes(1)
  pair.unmount()

  const slowA = deferred<StockDailyRow[]>()
  const fastB = deferred<StockDailyRow[]>()
  mocks.stockDaily.mockReset()
  mocks.stockDaily.mockImplementation((code: string) => (code === 'RACEA' ? slowA.promise : fastB.promise))
  const codeView = render(<Probe code="RACEA" />)
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledWith('RACEA', expect.anything()))
  codeView.rerender(<Probe code="RACEB" />)
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledWith('RACEB', expect.anything()))
  await act(async () => {
    fastB.resolve(rows(['2026-09-02'], 20))
  })
  await waitFor(() => expect(screen.getByTestId('bars-RACEB').textContent).toContain('2026-09-02@20'))
  await act(async () => {
    slowA.resolve(rows(['2026-09-01'], 10))
  })
  await new Promise((resolve) => setTimeout(resolve, 20))
  expect(screen.getByTestId('bars-RACEB').textContent).toContain('2026-09-02@20')
  expect(screen.getByTestId('bars-RACEB').textContent).not.toContain('2026-09-01@10')
  codeView.unmount()

  const weekSlow = deferred<StockDailyRow[]>()
  const monthSlow = deferred<StockDailyRow[]>()
  const monthHfqFast = deferred<StockDailyRow[]>()
  mocks.stockDaily.mockReset()
  mocks.stockDaily.mockImplementation((_code: string, query: { period?: string; fq?: string }) => {
    if (query.period === 'week') return weekSlow.promise
    if (query.period === 'month' && query.fq === 'hfq') return monthHfqFast.promise
    if (query.period === 'month') return monthSlow.promise
    return Promise.resolve(rows(['2026-09-01'], 10))
  })
  const periodView = render(<Probe code="RACEP" />)
  await waitFor(() => expect(screen.getByTestId('bars-RACEP').textContent).toContain('2026-09-01@10'))
  fireEvent.click(screen.getByRole('button', { name: 'week' }))
  fireEvent.click(screen.getByRole('button', { name: 'month' }))
  fireEvent.click(screen.getByRole('button', { name: 'hfq' }))
  await waitFor(() =>
    expect(mocks.stockDaily).toHaveBeenCalledWith('RACEP', expect.objectContaining({ period: 'month', fq: 'hfq' })),
  )
  await act(async () => {
    monthHfqFast.resolve(rows(['2026-09-03'], 30))
  })
  await waitFor(() => expect(screen.getByTestId('bars-RACEP').textContent).toContain('2026-09-03@30'))
  await act(async () => {
    monthSlow.resolve(rows(['2026-09-02'], 20))
    weekSlow.resolve(rows(['2026-09-01'], 10))
  })
  await new Promise((resolve) => setTimeout(resolve, 20))
  const finalText = screen.getByTestId('bars-RACEP').textContent ?? ''
  expect(finalText).toContain('month:hfq')
  expect(finalText).toContain('2026-09-03@30')
  expect(finalText).not.toContain('2026-09-02@20')
  expect(finalText).not.toContain('2026-09-01@10')
  periodView.unmount()
})

test('N23 ≥300 个不同合成 key：只读缓存容量有界、最早 key 被淘汰需重新取数', async () => {
  mocks.stockDaily.mockImplementation(async (code: string) =>
    rows([`2026-09-${String((code.charCodeAt(5) % 28) + 1).padStart(2, '0')}`], 10),
  )
  const codes = Array.from({ length: 300 }, (_, index) => `KEY${String(index).padStart(3, '0')}`)
  const view = render(
    <>
      {codes.map((code) => (
        <Probe key={code} code={code} />
      ))}
    </>,
  )
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledTimes(300))
  await waitFor(() => expect(screen.getByTestId(`bars-${codes[299]}`).textContent).toContain('ready'))
  await waitFor(() =>
    expect(screen.getByTestId(`bars-${codes[0]}`).textContent).not.toContain('loading'),
  )
  const stats = (
    klinePeriod as unknown as {
      readonlyKlineCacheStats?: () => { size: number; maxEntries: number; ttlMs: number; inFlight: number }
    }
  ).readonlyKlineCacheStats?.()
  expect(stats).toBeTruthy()
  expect(stats!.size).toBeGreaterThan(0)
  expect(stats!.size).toBeLessThanOrEqual(stats!.maxEntries)
  expect(stats!.size).toBeLessThan(300)
  expect(stats!.maxEntries).toBeLessThanOrEqual(128)
  expect(stats!.ttlMs).toBe(30_000)
  view.unmount()

  const before = mocks.stockDaily.mock.calls.length
  const recheck = render(<Probe code={codes[0]} />)
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledTimes(before + 1))
  await waitFor(() => expect(screen.getByTestId(`bars-${codes[0]}`).textContent).toContain('ready'))
  recheck.unmount()
})

test('N24a 会话切换隔离：旧会话迟到响应不写新会话缓存/界面，新会话重新取数', async () => {
  const pendingA = deferred<StockDailyRow[]>()
  const pendingB = deferred<StockDailyRow[]>()
  mocks.stockDaily.mockReturnValueOnce(pendingA.promise).mockReturnValueOnce(pendingB.promise)
  const view = render(<Probe code="SESS01" sessionKey="A:1" />)
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledTimes(1))
  view.rerender(<Probe code="SESS01" sessionKey="B:2" />)
  await waitFor(() => expect(mocks.stockDaily).toHaveBeenCalledTimes(2))

  await act(async () => {
    pendingB.resolve(rows(['2026-09-02'], 20))
  })
  await waitFor(() => expect(screen.getByTestId('bars-SESS01').textContent).toContain('2026-09-02@20'))
  await act(async () => {
    pendingA.resolve(rows(['2026-09-01'], 10))
  })
  await new Promise((resolve) => setTimeout(resolve, 20))
  expect(screen.getByTestId('bars-SESS01').textContent).toContain('2026-09-02@20')
  expect(screen.getByTestId('bars-SESS01').textContent).not.toContain('2026-09-01@10')
  view.unmount()

  // 同会话 B 的新实例应命中 B 的缓存（旧会话 A 的迟到响应没有覆盖它）
  const callsAfterB = mocks.stockDaily.mock.calls.length
  const again = render(<Probe code="SESS01" sessionKey="B:2" />)
  await waitFor(() => expect(screen.getByTestId('bars-SESS01').textContent).toContain('2026-09-02@20'))
  expect(mocks.stockDaily.mock.calls.length).toBe(callsAfterB)
  again.unmount()

  // 再换会话 C：缓存清空、重新取数
  mocks.stockDaily.mockResolvedValueOnce(rows(['2026-09-03'], 30))
  const viewC = render(<Probe code="SESS01" sessionKey="C:3" />)
  await waitFor(() => expect(screen.getByTestId('bars-SESS01').textContent).toContain('2026-09-03@30'))
  expect(mocks.stockDaily.mock.calls.length).toBe(callsAfterB + 1)
  expect(mocks.syncStock).not.toHaveBeenCalled()
  viewC.unmount()
})

test('N24b 只读三周期×三复权参数正确且 0 非 GET；旧页面默认周K补历史行为不变', async () => {
  mocks.stockDaily.mockResolvedValue(rows(['2026-09-01'], 10))
  const view = render(<Probe code="MATRIX01" />)
  await waitFor(() => expect(screen.getByTestId('bars-MATRIX01').textContent).toContain('ready'))
  for (const viewKey of ['day', 'week', 'month']) {
    fireEvent.click(screen.getByRole('button', { name: viewKey }))
    for (const fq of ['qfq', 'hfq', 'none']) {
      fireEvent.click(screen.getByRole('button', { name: fq }))
      await waitFor(() =>
        expect(screen.getByTestId('bars-MATRIX01').textContent).toMatch(new RegExp(`^${viewKey}:${fq}:(1|0):1:(loading|ready)`)),
      )
    }
  }
  const requested = new Set(
    mocks.stockDaily.mock.calls
      .filter((call) => call[0] === 'MATRIX01')
      .map((call) => `${(call[1] as { period?: string }).period}:${(call[1] as { fq?: string }).fq}`),
  )
  for (const viewKey of ['day', 'week', 'month']) {
    for (const fq of ['qfq', 'hfq', 'none']) expect(requested.has(`${viewKey}:${fq}`)).toBe(true)
  }
  expect(mocks.syncStock).not.toHaveBeenCalled()
  view.unmount()

  // 旧页面 readonly=false 默认行为保持：周K 短历史仍按既有逻辑 POST /sync 一次
  mocks.stockDaily.mockClear()
  mocks.syncStock.mockReset()
  mocks.syncStock.mockResolvedValue({ rows: 0 })
  const oldView = render(<Probe code="OLD01" readonly={false} />)
  await waitFor(() => expect(screen.getByTestId('bars-OLD01').textContent).toContain('day'))
  fireEvent.click(screen.getByRole('button', { name: 'week' }))
  await waitFor(() => expect(mocks.syncStock).toHaveBeenCalledWith('OLD01', 500))
  oldView.unmount()
})

test('RC-Stress 持续刷新/周期复权切换/会话重建 120 轮：无泄漏、缓存有界、0 非 GET', async () => {
  let tick = 0
  mocks.stockDaily.mockImplementation(async () => {
    tick += 1
    return rows(['2026-09-01'], tick)
  })
  const view = render(<Probe code="STRESS01" sessionKey="A:1" />)
  await waitFor(() => expect(screen.getByTestId('bars-STRESS01').textContent).toContain('2026-09-01@1'))

  for (let i = 0; i < 120; i += 1) {
    const action = i % 6
    if (action === 0) fireEvent.click(screen.getByRole('button', { name: 'reload-STRESS01' }))
    else if (action === 1) fireEvent.click(screen.getByRole('button', { name: 'week' }))
    else if (action === 2) fireEvent.click(screen.getByRole('button', { name: 'hfq' }))
    else if (action === 3) fireEvent.click(screen.getByRole('button', { name: 'none' }))
    else if (action === 4) fireEvent.click(screen.getByRole('button', { name: 'month' }))
    else fireEvent.click(screen.getByRole('button', { name: 'day' }))
    if (i % 12 === 11) {
      await waitFor(() => expect(screen.getByTestId('bars-STRESS01').textContent).toContain('ready'))
    }
  }
  await waitFor(() => expect(screen.getByTestId('bars-STRESS01').textContent).toContain('ready'))
  const stats = klinePeriod.readonlyKlineCacheStats()
  expect(stats.size).toBeGreaterThan(0)
  expect(stats.size).toBeLessThanOrEqual(stats.maxEntries)
  expect(stats.inFlight).toBe(0)
  expect(stats.maxEntries).toBeLessThanOrEqual(128)
  expect(mocks.stockDaily.mock.calls.length).toBeGreaterThan(5)
  expect(mocks.syncStock).not.toHaveBeenCalled()
  view.unmount()
})
