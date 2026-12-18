/**
 * 「一键复制股票代码」的纯逻辑：把当前列表的行转成剪贴板文本。
 *
 * 拆成独立函数而不是写在 `LimitTable` 的 onClick 里，是为了能单独测：
 * 顺序、前导零、空值/非法值、重复记录这些边界都不依赖 DOM 或浏览器。
 *
 * 复制范围由**调用方传入的行数组**决定 —— 传进来的是表格当前筛选 + 排序后的
 * 完整结果（`LimitTable` 内部的 `shown`），这里不再筛选、不再排序。
 */

import type { LimitStock } from '../api/types'
import { normalizeStockCode } from './stockResearchContext'

export interface StockCodeCopyResult {
  /** 每行一个代码，`\n` 分隔；全部无效时为空串 */
  text: string
  /** 实际写入文本的代码条数 */
  copiedCount: number
  /** 因缺失 / 空白 / 非法而跳过的行数（用于提示，不记录具体代码） */
  skippedCount: number
}

/**
 * 复用项目唯一的代码规范 `normalizeStockCode`（trim 后必须匹配 `^\d{6}$`）。
 * **不做去重**：一条列表记录对应一行文本，保持传入顺序；源数据若真有重复，
 * 由使用方自行判断，这里静默去重会让「复制 N 只」与实际行数对不上。
 */
export function buildStockCodeClipboardText(
  rows: readonly Pick<LimitStock, 'code'>[],
): StockCodeCopyResult {
  return buildCodeClipboardText(rows, (row) => row?.code)
}

/**
 * 通用版本：行对象不一定是 `LimitStock`（自选、龙虎榜、持仓……字段各不相同），
 * 由调用方给出取代码的方法。规则与上面完全一致。
 */
export function buildCodeClipboardText<T>(
  rows: readonly T[],
  getCode: (row: T) => string | null | undefined,
): StockCodeCopyResult {
  const codes: string[] = []
  let skippedCount = 0
  for (const row of rows) {
    const code = normalizeStockCode(getCode(row))
    if (code === null) {
      skippedCount += 1
      continue
    }
    codes.push(code)
  }
  return {
    text: codes.join('\n'),
    copiedCount: codes.length,
    skippedCount,
  }
}
