/**
 * 「复制整表」的纯逻辑：把表格当前显示的列与行转成制表符分隔文本（TSV）。
 *
 * 拆成纯函数是为了能单独测转义：单元格里出现制表符 / 换行 / 双引号时，
 * 直接拼 `\t` 会把一列拆成两列，粘进 Excel 就整张错位。
 *
 * 复制范围由**调用方传入的行数组**决定 —— 传进来的是表格当前筛选 + 排序后的
 * 完整结果，这里不再筛选、不再排序。列顺序也照调用方给的 `columns` 原样输出。
 */

export type TableCell = string | number | null | undefined

export interface TableColumn<T> {
  /** 表头文字，与页面上看到的一致 */
  label: string
  /** 取这一列的导出值。数字列给原始数字（Excel 可直接求和），文字列给文字 */
  value: (row: T) => TableCell
}

/**
 * 单个单元格的转义。
 *
 * 只在**真的含有** `\t` / `\n` / `\r` / `"` 时才包双引号并把内部 `"` 翻倍
 * （RFC 4180 的做法）。不含这些字符的普通值原样输出，粘进 Excel / WPS 不会被
 * 多套一层引号。空值统一成空串，不输出 `null` / `undefined`。
 */
function cell(value: TableCell): string {
  if (value == null) return ''
  const text = String(value)
  if (!/[\t\n\r"]/.test(text)) return text
  return `"${text.replace(/"/g, '""')}"`
}

/** 表头 + 每行；行之间 `\n`，列之间 `\t`。空表只返回表头。 */
export function buildTableTsv<T>(
  rows: readonly T[],
  columns: readonly TableColumn<T>[],
): string {
  const header = columns.map((column) => cell(column.label)).join('\t')
  const body = rows.map((row) =>
    columns.map((column) => cell(column.value(row))).join('\t'),
  )
  return [header, ...body].join('\n')
}
