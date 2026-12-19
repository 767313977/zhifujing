import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../client'

function okResponse(payload: unknown) {
  return { ok: true, status: 200, statusText: 'OK', json: async () => payload } as unknown as Response
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('D06：stockDde 显式 live=false 发送 live=0（个股页默认/刷新只读本地库）', async () => {
  const fetchMock = vi.fn(async () => okResponse({ code: '600000', name: '合成', days: 60, rows: [], note: null }))
  vi.stubGlobal('fetch', fetchMock)
  await api.stockDde('600000', 60, false)
  await api.stockDde('600000', 30, false)
  const calls = fetchMock.mock.calls as unknown as Array<[string]>
  expect(String(calls[0][0])).toContain('/api/stock/600000/dde?days=60&live=0')
  expect(String(calls[1][0])).toContain('/api/stock/600000/dde?days=30&live=0')
})

test('D06：客户端签名默认值保持契约冻结（live=true 默认省略参数），仅显式 live=true 才走原 URL', async () => {
  const fetchMock = vi.fn(async () => okResponse({ code: '600000', name: '合成', days: 60, rows: [], note: null }))
  vi.stubGlobal('fetch', fetchMock)
  await api.stockDde('600000')
  await api.stockDde('600000', 60, true)
  const calls = fetchMock.mock.calls as unknown as Array<[string]>
  const url = String(calls[0][0])
  expect(url).toContain('/api/stock/600000/dde?days=60')
  expect(url).not.toContain('live=0')
})

test('D06：个股页默认加载显式传 live=false，不得再用省略 live 的调用', () => {
  const src = readFileSync(resolve(process.cwd(), 'src/pages/StockDetail.tsx'), 'utf8')
  expect(src).toContain('api.stockDde(target, 60, false)')
  expect(src).not.toContain('api.stockDde(target)')
})
