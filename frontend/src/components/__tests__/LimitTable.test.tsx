import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { ComponentProps } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, test, vi } from 'vitest'
import type { LimitStock } from '../../api/types'

const mocks = vi.hoisted(() => ({ copyText: vi.fn(), writeClipboard: vi.fn() }))
vi.mock('../../lib/clipboard', () => ({
  copyText: mocks.copyText,
  writeClipboard: mocks.writeClipboard,
}))

import LimitTable from '../LimitTable'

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

function renderTable(
  stocks: LimitStock[],
  overrides: Partial<ComponentProps<typeof LimitTable>> = {},
) {
  return render(
    <MemoryRouter>
      <LimitTable type="up" stocks={stocks} {...overrides} />
    </MemoryRouter>,
  )
}

function copyButton() {
  const button = document.querySelector('[data-copy="codes"]')
  if (!(button instanceof HTMLButtonElement)) throw new Error('没有复制代码按钮')
  return button
}

beforeEach(() => {
  mocks.copyText.mockReset()
  mocks.writeClipboard.mockReset()
  mocks.writeClipboard.mockImplementation(async (text: string) => mocks.copyText(text))
})

describe('LimitTable 一键复制全部代码', () => {
  test('代码与整表两个复制按钮都在标题行', () => {
    mocks.copyText.mockReturnValue(true)
    renderTable([stock('002077'), stock('002843')])
    const button = copyButton()
    expect(button.closest('.panel-title')).not.toBeNull()
    expect(screen.getAllByRole('button', { name: /复制/ })).toHaveLength(2)
  })

  test('炸板明细 / 跌停明细同样提供复制按钮', () => {
    render(
      <MemoryRouter>
        <LimitTable type="broken" stocks={[stock('002077')]} />
      </MemoryRouter>,
    )
    expect(screen.getByRole('button', { name: /只股票的代码/ })).toBeTruthy()
    expect(screen.getByRole('button', { name: /行为表格文本/ })).toBeTruthy()
  })

  test('loading 或空列表时不渲染按钮', () => {
    const { unmount } = renderTable([stock('002077')], { loading: true })
    expect(screen.queryByRole('button', { name: /复制/ })).toBeNull()
    unmount()

    renderTable([])
    expect(screen.queryByRole('button', { name: /复制/ })).toBeNull()
  })

  test('成功：复制当前完整列表，提示实际条数', async () => {
    mocks.copyText.mockReturnValue(true)
    renderTable([stock('002077'), stock('002843'), stock('002081')])

    fireEvent.click(copyButton())

    await waitFor(() => expect(screen.getByRole('button', { name: '已复制 3 只' })).toBeTruthy())
    expect(mocks.copyText).toHaveBeenCalledWith('002077\n002843\n002081')
    // 点复制不会顺带触发表头排序
    expect(screen.getByRole('columnheader', { name: /代码/ }).getAttribute('aria-sort')).toBe(
      'none',
    )
  })

  test('失败：显示失败提示，绝不显示成功', async () => {
    mocks.copyText.mockReturnValue(false)
    renderTable([stock('002077')])

    fireEvent.click(copyButton())

    await screen.findByRole('button', { name: '复制失败，请检查浏览器权限' })
    expect(screen.queryByText('已复制 1 只')).toBeNull()
  })

  test('没有有效代码时不调用剪贴板，提示空列表', async () => {
    mocks.copyText.mockReturnValue(true)
    renderTable([stock('ABC'), stock('12345')])

    fireEvent.click(copyButton())

    await screen.findByRole('button', { name: '当前列表没有可复制的股票代码' })
    expect(mocks.copyText).not.toHaveBeenCalled()
  })

  test('排序后复制顺序与表格一致', async () => {
    mocks.copyText.mockReturnValue(true)
    renderTable([stock('002843'), stock('002077')])

    fireEvent.click(screen.getByRole('columnheader', { name: /代码/ }))
    fireEvent.click(copyButton())

    await waitFor(() => expect(mocks.copyText).toHaveBeenCalledWith('002077\n002843'))
  })

  test('分类切换后复制的是新列表，不混入旧数据', async () => {
    mocks.copyText.mockReturnValue(true)
    const { rerender } = renderTable([stock('002077')])

    fireEvent.click(copyButton())
    await waitFor(() => expect(mocks.copyText).toHaveBeenCalledWith('002077'))

    rerender(
      <MemoryRouter>
        <LimitTable type="up" stocks={[stock('002843'), stock('600000')]} />
      </MemoryRouter>,
    )
    fireEvent.click(copyButton())
    await waitFor(() => expect(mocks.copyText).toHaveBeenLastCalledWith('002843\n600000'))
  })

  test('重复记录保留，不静默去重', async () => {
    mocks.copyText.mockReturnValue(true)
    renderTable([stock('002077'), stock('002077')])

    fireEvent.click(copyButton())

    await waitFor(() => expect(mocks.copyText).toHaveBeenCalledWith('002077\n002077'))
    expect(screen.getByRole('button', { name: '已复制 2 只' })).toBeTruthy()
  })

  test('无效代码被跳过后，成功条数与跳过数都准确', async () => {
    mocks.copyText.mockReturnValue(true)
    renderTable([stock('002077'), stock('---')])

    fireEvent.click(copyButton())

    const button = await screen.findByRole('button', { name: '已复制 1 只' })
    expect(button.getAttribute('title')).toBe('已跳过 1 条没有有效代码的记录')
  })

  test('复制整表：带表头的 TSV，使用当前排序后的完整列表', async () => {
    mocks.copyText.mockReturnValue(true)
    renderTable([stock('002843'), stock('002077')])

    fireEvent.click(screen.getByRole('columnheader', { name: /代码/ }))
    const tableButton = document.querySelector('[data-copy="table"]')
    if (!(tableButton instanceof HTMLButtonElement)) throw new Error('没有复制整表按钮')
    fireEvent.click(tableButton)

    await waitFor(() => expect(mocks.writeClipboard).toHaveBeenCalledTimes(1))
    const text = mocks.writeClipboard.mock.calls[0][0] as string
    const lines = text.split('\n')
    expect(lines[0].startsWith('代码\t名称\t行业')).toBe(true)
    expect(lines[1].startsWith('002077\t票002077')).toBe(true)
    expect(lines[2].startsWith('002843\t票002843')).toBe(true)
  })

  test('异步写入期间显示「复制中…」且按钮禁用，完成后显示结果', async () => {
    let resolveWrite: (() => void) | undefined
    mocks.writeClipboard.mockImplementation(
      () =>
        new Promise<boolean>((resolve) => {
          resolveWrite = () => resolve(true)
        }),
    )
    renderTable([stock('002077'), stock('002843')])
    fireEvent.click(copyButton())

    const busy = screen.getByRole('button', { name: '复制中…' })
    expect((busy as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(busy)
    expect(mocks.writeClipboard).toHaveBeenCalledTimes(1)

    resolveWrite?.()
    await waitFor(() => expect(screen.getByRole('button', { name: '已复制 2 只' })).toBeTruthy())
    expect(mocks.writeClipboard).toHaveBeenCalledWith('002077\n002843')
  })
})

describe('LimitTable 概念分组', () => {
  test('组头显示概念名与家数，排序只在组内生效，复制顺序与展示一致', async () => {
    mocks.copyText.mockReturnValue(true)
    const robot = [
      stock('002002', { board: '机器人概念' }),
      stock('001001', { board: '机器人概念' }),
    ]
    const digital = [stock('003003', { board: '数字经济' })]
    renderTable([...robot, ...digital], {
      groups: [
        { key: '机器人概念', label: '机器人概念', meta: <span>强度 27650</span>, stocks: robot },
        { key: '数字经济', label: '数字经济', stocks: digital },
      ],
    })

    const headers = [...document.querySelectorAll('tbody td[colspan]')].map(
      (cell) => cell.textContent ?? '',
    )
    expect(headers).toHaveLength(2)
    expect(headers[0]).toContain('机器人概念')
    expect(headers[0]).toContain('2 家')
    expect(headers[0]).toContain('强度 27650')
    expect(headers[1]).toContain('数字经济')
    expect(headers[1]).toContain('1 家')

    // 点代码排序：只在各自组内重排，组与组的先后不变
    fireEvent.click(screen.getByRole('columnheader', { name: /代码/ }))
    fireEvent.click(copyButton())
    await waitFor(() =>
      expect(mocks.copyText).toHaveBeenCalledWith('001001\n002002\n003003'),
    )
  })
})
