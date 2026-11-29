import { describe, expect, test } from 'vitest'
import type { LimitStock } from '../../api/types'
import { buildStockCodeClipboardText } from '../limitCodes'

/** 只关心 code，其余列在本函数里用不到 */
const rows = (codes: (string | null | undefined)[]) =>
  codes.map((code) => ({ code }) as unknown as LimitStock)

describe('buildStockCodeClipboardText', () => {
  test('417 条有效代码 → 417 行，顺序不变', () => {
    const codes = Array.from({ length: 417 }, (_, index) =>
      String(600000 + index).padStart(6, '0'),
    )
    const result = buildStockCodeClipboardText(rows(codes))
    const lines = result.text.split('\n')
    expect(lines).toHaveLength(417)
    expect(lines[0]).toBe('600000')
    expect(lines[416]).toBe(codes[416])
    expect(result.copiedCount).toBe(417)
    expect(result.skippedCount).toBe(0)
  })

  test('筛选后的 64 条只输出这 64 条', () => {
    const codes = Array.from({ length: 64 }, (_, index) => `002${String(index).padStart(3, '0')}`)
    const result = buildStockCodeClipboardText(rows(codes))
    expect(result.copiedCount).toBe(64)
    expect(result.text.split('\n')).toEqual(codes)
  })

  test('前导零保留，不转数字', () => {
    const result = buildStockCodeClipboardText(rows(['002077', '000001', '002843']))
    expect(result.text).toBe('002077\n000001\n002843')
  })

  test('非法字符与长度不合规的代码跳过并计数', () => {
    const result = buildStockCodeClipboardText(
      rows(['002077', 'ABC077', '2077', '0020770', '00207X', '']),
    )
    expect(result.text).toBe('002077')
    expect(result.copiedCount).toBe(1)
    expect(result.skippedCount).toBe(5)
  })

  test('null / undefined / 纯空白跳过并计数', () => {
    const result = buildStockCodeClipboardText(rows([null, undefined, '   ', '\t', '002843']))
    expect(result.text).toBe('002843')
    expect(result.copiedCount).toBe(1)
    expect(result.skippedCount).toBe(4)
  })

  test('空列表 → 空文本、0 条', () => {
    expect(buildStockCodeClipboardText([])).toEqual({
      text: '',
      copiedCount: 0,
      skippedCount: 0,
    })
  })

  test('重复记录不静默去重', () => {
    const result = buildStockCodeClipboardText(rows(['002077', '002077', '002843']))
    expect(result.text).toBe('002077\n002077\n002843')
    expect(result.copiedCount).toBe(3)
  })

  test('带交易所后缀的代码按项目规范跳过（表格「代码」列是纯 6 位）', () => {
    const result = buildStockCodeClipboardText(rows(['002077.SZ', '600000.SH']))
    expect(result.text).toBe('')
    expect(result.copiedCount).toBe(0)
    expect(result.skippedCount).toBe(2)
  })

  test('代码外层空白会被 trim 后接受', () => {
    const result = buildStockCodeClipboardText(rows([' 002077 ']))
    expect(result.text).toBe('002077')
  })

  test('大列表（5000 条）完整输出', () => {
    const codes = Array.from({ length: 5000 }, (_, index) =>
      String(100000 + index).padStart(6, '0'),
    )
    const result = buildStockCodeClipboardText(rows(codes))
    expect(result.copiedCount).toBe(5000)
    expect(result.text.split('\n')).toHaveLength(5000)
    expect(result.text.split('\n').at(-1)).toBe(codes.at(-1))
  })

  test('输入数组不被修改', () => {
    const input = rows(['002843', '002077'])
    const snapshot = input.map((row) => row.code)
    buildStockCodeClipboardText(input)
    expect(input.map((row) => row.code)).toEqual(snapshot)
  })
})
