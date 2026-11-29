import { describe, expect, test } from 'vitest'
import { buildTableTsv } from '../tableClipboard'
import type { TableColumn } from '../tableClipboard'

interface Row {
  code: string
  name: string | null
  pct: number | null
  note?: string
}

const COLUMNS: TableColumn<Row>[] = [
  { label: '代码', value: (row) => row.code },
  { label: '名称', value: (row) => row.name },
  { label: '涨跌幅', value: (row) => row.pct },
]

describe('buildTableTsv 复制整表', () => {
  test('表头 + 每行，列之间制表符、行之间换行', () => {
    const tsv = buildTableTsv(
      [
        { code: '002077', name: '大港股份', pct: 10.01 },
        { code: '600000', name: '浦发银行', pct: -1.2 },
      ],
      COLUMNS,
    )
    expect(tsv).toBe(
      '代码\t名称\t涨跌幅\n002077\t大港股份\t10.01\n600000\t浦发银行\t-1.2',
    )
  })

  test('空值导出为空串，不写 null / undefined', () => {
    const tsv = buildTableTsv([{ code: '002077', name: null, pct: null }], COLUMNS)
    expect(tsv).toBe('代码\t名称\t涨跌幅\n002077\t\t')
  })

  test('空表只导出表头', () => {
    expect(buildTableTsv([], COLUMNS)).toBe('代码\t名称\t涨跌幅')
  })

  test('含制表符 / 换行 / 双引号的单元格按 RFC 4180 转义', () => {
    const tsv = buildTableTsv(
      [{ code: '002077', name: '甲\t乙', pct: 1, note: '' }],
      [
        { label: '代码', value: (row) => row.code },
        { label: '名称', value: (row) => row.name },
      ],
    )
    expect(tsv).toBe('代码\t名称\n002077\t"甲\t乙"')

    const quoted = buildTableTsv(
      [{ code: '1', name: '说"好"', pct: 0 }],
      [{ label: '名称', value: (row) => row.name }],
    )
    expect(quoted).toBe('名称\n"说""好"""')
  })

  test('6 位代码保留前导零（按字符串导出）', () => {
    const tsv = buildTableTsv([{ code: '002077', name: 'x', pct: 1 }], [
      { label: '代码', value: (row) => row.code },
    ])
    expect(tsv).toBe('代码\n002077')
  })
})
