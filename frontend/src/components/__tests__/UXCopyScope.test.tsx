import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'
import type { LimitStock } from '../../api/types'

const mocks = vi.hoisted(() => ({ writeClipboard: vi.fn() }))
vi.mock('../../lib/clipboard', () => ({
  copyText: vi.fn(),
  writeClipboard: mocks.writeClipboard,
}))

import LimitTable from '../LimitTable'
import TableCopyActions from '../TableCopyActions'

function stock(code: string, overrides: Partial<LimitStock> = {}): LimitStock {
  return {
    code,
    name: `票${code}`,
    pct_chg: 10,
    price: 10,
    amount: 100000000,
    float_mv: 1000000000,
    total_mv: 2000000000,
    turnover: 5,
    seal_amount: 100000000,
    first_seal_time: '093101',
    last_seal_time: '093101',
    open_times: 0,
    consecutive: 1,
    industry: '半导体',
    board: '芯片',
    reason: '测试',
    board_days: null,
    board_count: null,
    ...overrides,
  }
}

beforeEach(() => {
  mocks.writeClipboard.mockReset()
  mocks.writeClipboard.mockResolvedValue(true)
})

test('A12：工作台使用 scopeLabel 时按钮明确本页并显示范围', async () => {
  render(
    <TableCopyActions
      rows={[{ code: '000001' }, { code: '600000' }]}
      columns={[{ label: '代码', value: (row: { code: string }) => row.code }]}
      scopeLabel="本页 2 / 共 126"
    />,
  )
  expect(screen.getByText('本页 2 / 共 126')).toBeTruthy()
  fireEvent.click(screen.getByText('复制本页代码'))
  await waitFor(() => expect(mocks.writeClipboard).toHaveBeenCalledWith('000001\n600000'))
  expect(screen.getAllByText(/本页 2 \/ 共 126/).length).toBeGreaterThan(0)
})

test('A12：未传 scopeLabel 时保留原复制整表文案与全部传入行', async () => {
  render(
    <TableCopyActions
      rows={[{ code: '000001', v: 1 }, { code: '600000', v: 2 }, { code: '600001', v: 3 }]}
      columns={[
        { label: '代码', value: (row: { code: string; v: number }) => row.code },
        { label: '值', value: (row: { code: string; v: number }) => row.v },
      ]}
    />,
  )
  expect(screen.getByText('复制代码')).toBeTruthy()
  fireEvent.click(screen.getByText('复制整表'))
  await waitFor(() => expect(mocks.writeClipboard).toHaveBeenCalled())
  const text = mocks.writeClipboard.mock.calls[0][0] as string
  expect(text.split('\n')).toHaveLength(4)
})

test('A12：涨停 417 条筛到 64 条后复制只包含当前筛选列表', async () => {
  const all = Array.from({ length: 417 }, (_, index) =>
    stock(String(600000 + index), { industry: index < 64 ? '半导体' : '银行' }),
  )
  const { rerender } = render(
    <MemoryRouter>
      <LimitTable type="up" stocks={all} />
    </MemoryRouter>,
  )
  const codeButton = () => {
    const button = document.querySelector('[data-copy="codes"]')
    if (!(button instanceof HTMLButtonElement)) throw new Error('缺少复制代码按钮')
    return button
  }
  fireEvent.click(codeButton())
  await waitFor(() => expect(mocks.writeClipboard).toHaveBeenCalledTimes(1))
  const fullText = mocks.writeClipboard.mock.calls[0][0] as string
  expect(fullText.split('\n')).toHaveLength(417)

  const filtered = all.filter((row) => row.industry === '半导体')
  rerender(
    <MemoryRouter>
      <LimitTable type="up" stocks={filtered} />
    </MemoryRouter>,
  )
  fireEvent.click(codeButton())
  await waitFor(() => expect(mocks.writeClipboard).toHaveBeenCalledTimes(2))
  const filteredText = mocks.writeClipboard.mock.calls[1][0] as string
  expect(filteredText.split('\n')).toHaveLength(64)
  expect(filteredText.split('\n')[0]).toBe('600000')
  expect(filteredText.split('\n')[63]).toBe('600063')
})

test('A12：窄屏隐藏列在表头与数据行使用同一断点类，保持同列同断点', () => {
  render(
    <MemoryRouter>
      <LimitTable type="up" stocks={[stock('600000'), stock('600001')]} />
    </MemoryRouter>,
  )
  const hiddenHeaders = Array.from(document.querySelectorAll('th.max-xl\\:hidden'))
  expect(hiddenHeaders.length).toBeGreaterThanOrEqual(2)
  const firstRow = document.querySelector('tbody tr')
  expect(firstRow).not.toBeNull()
  const hiddenCells = firstRow!.querySelectorAll('td.max-xl\\:hidden')
  expect(hiddenCells.length).toBe(hiddenHeaders.length)
})
