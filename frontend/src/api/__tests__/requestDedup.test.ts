import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { api, inFlightReadCount, resetAuthScope } from '../client'

type Deferred<T> = {
  promise: Promise<T>
  resolve: (value: T) => void
  reject: (reason?: unknown) => void
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function okResponse(payload: unknown, status = 200) {
  return {
    ok: true,
    status,
    statusText: 'OK',
    json: async () => payload,
  } as unknown as Response
}

function errorResponse(detail: string, status = 500) {
  return {
    ok: false,
    status,
    statusText: 'ERR',
    json: async () => ({ detail }),
  } as unknown as Response
}

beforeEach(() => {
  resetAuthScope()
  vi.restoreAllMocks()
})

afterEach(() => {
  vi.unstubAllGlobals()
  resetAuthScope()
})

test('H21：相同只读 GET 并发共享同一个在途请求；settle 后不缓存，手动刷新重新请求', async () => {
  const gate = deferred<Response>()
  const fetchMock = vi.fn(() => gate.promise)
  vi.stubGlobal('fetch', fetchMock)

  const p1 = api.watchlist()
  const p2 = api.watchlist()
  expect(fetchMock).toHaveBeenCalledTimes(1)
  expect(inFlightReadCount()).toBe(1)

  gate.resolve(okResponse([{ code: '600000', name: '浦发银行' }]))
  const [r1, r2] = await Promise.all([p1, p2])
  expect(r1).toEqual([{ code: '600000', name: '浦发银行' }])
  expect(r2).toBe(r1)
  await Promise.resolve()
  expect(inFlightReadCount()).toBe(0)

  // 手动刷新/再次打开：不在缓存里，一定重新请求
  fetchMock.mockResolvedValueOnce(okResponse([{ code: '000001', name: '平安银行' }]))
  const r3 = await api.watchlist()
  expect(fetchMock).toHaveBeenCalledTimes(2)
  expect(r3).toEqual([{ code: '000001', name: '平安银行' }])
})

test('H21：失败不长期缓存，下一次调用重新发起请求并可恢复', async () => {
  const gate = deferred<Response>()
  const fetchMock = vi.fn(() => gate.promise)
  vi.stubGlobal('fetch', fetchMock)

  const p1 = api.watchlist()
  const p2 = api.watchlist()
  expect(fetchMock).toHaveBeenCalledTimes(1)
  gate.resolve(errorResponse('boom'))
  await expect(p1).rejects.toThrow('boom')
  await expect(p2).rejects.toThrow('boom')
  await Promise.resolve()
  expect(inFlightReadCount()).toBe(0)

  fetchMock.mockResolvedValueOnce(okResponse([]))
  await expect(api.watchlist()).resolves.toEqual([])
  expect(fetchMock).toHaveBeenCalledTimes(2)
})

test('H21：不同参数（月摘要 / 风险角标代码）不共享；白名单外 GET 保持原行为', async () => {
  const fetchMock = vi.fn(async () => okResponse({ rows: [], notes: 0 }))
  vi.stubGlobal('fetch', fetchMock)

  await Promise.all([api.noteSummary('2026-12'), api.noteSummary('2026-11')])
  expect(fetchMock).toHaveBeenCalledTimes(2)

  await Promise.all([api.riskBadges(['600000']), api.riskBadges(['000001'])])
  expect(fetchMock).toHaveBeenCalledTimes(4)

  // /market/dates 可能不是纯读/不在白名单 → 不合并，保留原行为
  await Promise.all([api.dates(), api.dates()])
  expect(fetchMock).toHaveBeenCalledTimes(6)
})

test('H22：身份代次切换（登出/重登/换账号）后不复用旧会话在途响应', async () => {
  const a = deferred<Response>()
  const b = deferred<Response>()
  const fetchMock = vi.fn().mockImplementationOnce(() => a.promise).mockImplementationOnce(() => b.promise)
  vi.stubGlobal('fetch', fetchMock)

  const oldCall = api.watchlist()
  expect(fetchMock).toHaveBeenCalledTimes(1)
  // 同账号重登/换账号：AuthProvider 会派发同一事件
  window.dispatchEvent(new Event('fupan:auth-scope-reset'))
  const newCall = api.watchlist()
  expect(fetchMock).toHaveBeenCalledTimes(2)

  // 新会话先返回，旧会话后返回：各自调用拿到各自数据，旧响应不污染新请求
  b.resolve(okResponse([{ code: 'NEW001' }]))
  await expect(newCall).resolves.toEqual([{ code: 'NEW001' }])
  a.resolve(okResponse([{ code: 'OLD001' }]))
  await expect(oldCall).resolves.toEqual([{ code: 'OLD001' }])
  await Promise.resolve()
  expect(inFlightReadCount()).toBe(0)
})

test('H22：新代次发起请求时不会挂到旧代次在途 Promise 上', async () => {
  const a = deferred<Response>()
  const fetchMock = vi.fn().mockImplementationOnce(() => a.promise)
  vi.stubGlobal('fetch', fetchMock)

  const oldCall = api.watchlist()
  resetAuthScope()
  fetchMock.mockResolvedValueOnce(okResponse([{ code: 'S2' }]))
  const newCall = api.watchlist()
  expect(fetchMock).toHaveBeenCalledTimes(2)
  a.resolve(okResponse([{ code: 'S1' }]))
  await expect(oldCall).resolves.toEqual([{ code: 'S1' }])
  await expect(newCall).resolves.toEqual([{ code: 'S2' }])
})
