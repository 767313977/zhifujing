import { useCallback, useEffect, useRef, useState } from 'react'
import { writeClipboard } from '../lib/clipboard'
import { buildCodeClipboardText } from '../lib/limitCodes'
import { buildTableTsv } from '../lib/tableClipboard'
import type { TableColumn } from '../lib/tableClipboard'

type Phase = 'idle' | 'copying' | 'success' | 'error' | 'empty'

interface CopyPayload {
  text: string
  count: number
  skipped: number
}

interface ActionConfig {
  rowCount: number
  idleText: string
  idleAria: (rowCount: number) => string
  title: string
  /** 返回 null 表示没有可复制的内容（不碰剪贴板） */
  build: () => CopyPayload | null
  successText: (count: number) => string
  successStatus: (count: number, skipped: number) => string
  errorText: string
  emptyText: string
}

/**
 * 一个复制按钮的完整状态机：idle / copying / success / error / empty，
 * 成功后 1.8 秒、失败与空列表 3 秒复原。两个按钮各用一份，互不干扰。
 */
function useCopyAction(config: ActionConfig) {
  const [phase, setPhase] = useState<Phase>('idle')
  const [count, setCount] = useState(0)
  const [skipped, setSkipped] = useState(0)
  const timer = useRef<number | null>(null)
  const busy = useRef(false)
  const alive = useRef(true)

  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
      if (timer.current !== null) window.clearTimeout(timer.current)
    }
  }, [])

  const settle = useCallback((next: Phase, copied: number, skippedCount: number) => {
    if (!alive.current) return
    setPhase(next)
    setCount(copied)
    setSkipped(skippedCount)
    if (timer.current !== null) window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => {
      timer.current = null
      if (alive.current) setPhase('idle')
    }, next === 'success' ? 1800 : 3000)
  }, [])

  /**
   * 每次渲染都拿到最新的 `config`（行与列），点击时再同步取快照；
   * 异步写入用到的只有局部 `payload`，不会混进后来切换的筛选数据。
   */
  const run = async () => {
    if (busy.current) return
    const payload = config.build()
    if (payload === null || payload.count === 0) {
      settle('empty', 0, payload?.skipped ?? 0)
      return
    }
    busy.current = true
    if (alive.current) setPhase('copying')
    const ok = await writeClipboard(payload.text)
    busy.current = false
    settle(ok ? 'success' : 'error', payload.count, payload.skipped)
  }

  const label =
    phase === 'copying'
      ? '复制中…'
      : phase === 'success'
        ? config.successText(count)
        : phase === 'error'
          ? config.errorText
          : phase === 'empty'
            ? config.emptyText
            : config.idleText

  const ariaLabel =
    phase === 'idle' ? config.idleAria(config.rowCount) : label

  const status =
    phase === 'success'
      ? config.successStatus(count, skipped)
      : phase === 'error' || phase === 'empty'
        ? label
        : ''

  return {
    label,
    ariaLabel,
    status,
    title:
      phase === 'success' && skipped > 0
        ? `已跳过 ${skipped} 条没有有效代码的记录`
        : phase === 'idle'
          ? config.title
          : undefined,
    run,
    disabled: phase === 'copying',
  }
}

interface TableCopyActionsProps<T> {
  /** 当前筛选 + 排序后的完整行（复制范围就是它） */
  rows: readonly T[]
  /** 导出列，顺序与表头一致 */
  columns: readonly TableColumn<T>[]
  /** 取股票代码。默认读 `row.code`，没有代码列的表格不要用这个组件 */
  getCode?: (row: T) => string | null | undefined
  className?: string
  /**
   * 可选展示范围（如「本页 50 / 共 126」）。提供时按钮文案明确为「本页」，
   * 复制内容仍只来自传入的 rows，不额外拉取分页。
   */
  scopeLabel?: string
}

const BUTTON_CLASS =
  'border border-line px-2 py-[2px] text-[12px] text-fg-dim transition-colors outline-none hover:border-fg-dim hover:text-fg focus:border-fg-dim disabled:cursor-not-allowed disabled:opacity-60'

/**
 * 表格标题行上的两个复制按钮：
 * - 复制代码：一行一个 6 位代码（保留前导零），方便粘进同花顺「导入自选股」
 * - 复制整表：TSV（表头 + 全部列），可直接粘进 Excel / WPS
 *
 * 只从传入的 `rows` 取数，**不读 DOM**：表格做截断 / 虚拟滚动时，
 * 调用方传完整结果进来即可复制全部，而不是只复制屏幕上那几行。
 */
export default function TableCopyActions<T>({
  rows,
  columns,
  getCode,
  className = '',
  scopeLabel,
}: TableCopyActionsProps<T>) {
  const scoped = Boolean(scopeLabel)
  const codeAction = useCopyAction({
    rowCount: rows.length,
    idleText: scoped ? '复制本页代码' : '复制代码',
    idleAria: (rowCount) =>
      scoped
        ? `复制本页 ${rowCount} 只股票的代码（${scopeLabel}）`
        : `复制当前列表全部 ${rowCount} 只股票的代码`,
    title: '每行一个代码，可直接粘进同花顺的「导入自选股」',
    build: () => {
      const result = buildCodeClipboardText(
        rows,
        getCode ?? ((row) => (row as { code?: string | null }).code),
      )
      return { text: result.text, count: result.copiedCount, skipped: result.skippedCount }
    },
    successText: (copied) => `已复制 ${copied} 只`,
    successStatus: (copied, skippedCount) =>
      `已复制 ${copied} 只${skippedCount > 0 ? `，跳过 ${skippedCount} 条无效代码` : ''}`,
    errorText: '复制失败，请检查浏览器权限',
    emptyText: '当前列表没有可复制的股票代码',
  })

  const tableAction = useCopyAction({
    rowCount: rows.length,
    idleText: scoped ? '复制本页整表' : '复制整表',
    idleAria: (rowCount) =>
      scoped
        ? `复制本页 ${rowCount} 行为表格文本（${scopeLabel}）`
        : `复制当前列表全部 ${rowCount} 行为表格文本`,
    title: '带表头的制表符分隔文本，可直接粘进 Excel / WPS',
    build: () => {
      if (rows.length === 0) return null
      return { text: buildTableTsv(rows, columns), count: rows.length, skipped: 0 }
    },
    successText: (copied) => `已复制 ${copied} 行`,
    successStatus: (copied) => `已复制 ${copied} 行表格文本`,
    errorText: '复制整表失败，请检查浏览器权限',
    emptyText: '当前列表没有可复制的内容',
  })

  return (
    <span className={`inline-flex flex-wrap items-center gap-1.5 ${className}`}>
      {scopeLabel ? (
        <span className="num text-[12px] text-fg-muted">{scopeLabel}</span>
      ) : null}
      <button
        type="button"
        data-copy="codes"
        onClick={codeAction.run}
        disabled={codeAction.disabled}
        aria-label={codeAction.ariaLabel}
        title={codeAction.title}
        className={BUTTON_CLASS}
      >
        {codeAction.label}
      </button>
      <button
        type="button"
        data-copy="table"
        onClick={tableAction.run}
        disabled={tableAction.disabled}
        aria-label={tableAction.ariaLabel}
        title={tableAction.title}
        className={BUTTON_CLASS}
      >
        {tableAction.label}
      </button>
      <span role="status" aria-live="polite" className="sr-only">
        {codeAction.status}
      </span>
      <span role="status" aria-live="polite" className="sr-only">
        {tableAction.status}
      </span>
    </span>
  )
}
