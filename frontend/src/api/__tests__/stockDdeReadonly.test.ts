import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../client'

function okResponse(payload: unknown) {
  return { ok: true, status: 200, statusText: 'OK', json: async () => payload } as unknown as Response
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('D06：stockDde 默认与普通调用显式 live=0（只读本地库，不触发现取/写入）', async () => {
  const fetchMock = vi.fn(async () => okResponse({ code: '600000', name: '合成', days: 60, rows: [], note: null }))
  vi.stubGlobal('fetch', fetchMock)
  await api.stockDde('600000')
  await api.stockDde('600000', 30)
  const calls = fetchMock.mock.calls as unknown as Array<[string]>
  expect(String(calls[0][0])).toContain('/api/stock/600000/dde?days=60&live=0')
  expect(String(calls[1][0])).toContain('/api/stock/600000/dde?days=30&live=0')
})

test('D06：仅显式 live=true 的调用方才省略 live=0（保留后端契约，不改默认值）', async () => {
  const fetchMock = vi.fn(async () => okResponse({ code: '600000', name: '合成', days: 60, rows: [], note: null }))
  vi.stubGlobal('fetch', fetchMock)
  await api.stockDde('600000', 60, true)
  const calls = fetchMock.mock.calls as unknown as Array<[string]>
  const url = String(calls[0][0])
  expect(url).toContain('/api/stock/600000/dde?days=60')
  expect(url).not.toContain('live=0')
})
