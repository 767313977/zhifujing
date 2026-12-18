import { Link } from 'react-router-dom'
import type { WatchlistRow } from '../api/types'
import { hasStockPage, isBondCode, isEtfCode } from '../lib/bondCode'
import { fmtNum, fmtPct, toneOf } from '../lib/format'
import { useSort } from '../lib/sort'
import type { SortSpecs } from '../lib/sort'
import { rememberStockList } from '../lib/stockNav'
import type { TableColumn } from '../lib/tableClipboard'
import Panel from './Panel'
import SortTh from './SortTh'
import QuickResearch from './QuickResearch'
import StockLink from './StockLink'
import TableCopyActions from './TableCopyActions'

interface WatchlistPanelProps {
  rows: WatchlistRow[]
  delay?: number
  /**
   * 取数中。必须传：自选股是独立请求，没有这个标志时「还没到」与「真的没有自选股」
   * 都走空态，有自选股的用户每次打开首页都会先看到「还没有自选股」（2026-10-22 体检 #8）。
   */
  loading?: boolean
}

const WATCH_SORTS: SortSpecs<WatchlistRow> = {
  code: { value: (row) => row.code, first: 'asc' },
  name: { value: (row) => row.name, first: 'asc' },
  close: { value: (row) => row.close },
  pct_chg: { value: (row) => row.pct_chg },
}

/** 「复制整表」的列口径：与表头一一对应，取原始数字方便在 Excel 里再算 */
const COPY_COLUMNS: TableColumn<WatchlistRow>[] = [
  { label: '代码', value: (row) => row.code },
  { label: '名称', value: (row) => row.name },
  { label: '最新价', value: (row) => row.close },
  { label: '涨跌幅', value: (row) => row.pct_chg },
]

/**
 * 首页自选股表现。
 *
 * 放在首页最靠后的复盘内容里：先看大盘与方向（指数 / 情绪 / 板块 / 涨停），
 * 再回到自己的票，最后写笔记 —— 个人持仓放在最前面会把大盘视野挤掉。
 * 备注不在这里显示，编辑去自选股页，首页只回答「今天我的票怎么样」。
 */
export default function WatchlistPanel({ rows, delay = 0, loading = false }: WatchlistPanelProps) {
  // 首屏不排，保持后端顺序（按代码）；点列头才排
  const [sort, shown] = useSort(rows, WATCH_SORTS, { key: null })
  const latest = rows.find((row) => row.latest_date)?.latest_date ?? '—'
  const rising = rows.filter((row) => (row.pct_chg ?? 0) > 0).length
  const falling = rows.filter((row) => (row.pct_chg ?? 0) < 0).length

  return (
    <Panel
      title="自选股表现"
      meta={
        <span className="num">
          {rows.length > 0
            ? `${rows.length} 只 · ${rising} 涨 / ${falling} 跌 · ${latest}`
            : loading
              ? '加载中…'
              : '—'}
          {rows.length > 0 && (
            <TableCopyActions rows={shown} columns={COPY_COLUMNS} className="ml-3" />
          )}
        </span>
      }
      delay={delay}
    >
      {rows.length === 0 ? (
        <div className="px-4 py-8 text-center text-[14px] text-fg-dim">
          {loading ? '加载中…' : '还没有自选股，在个股详情页点「加入自选」'}
        </div>
      ) : (
        <div className="max-h-[300px] overflow-auto">
          <table className="grid-table">
            <thead>
              <tr>
                <SortTh sortKey="code" align="left" {...sort}>代码</SortTh>
                <SortTh sortKey="name" align="left" {...sort}>名称</SortTh>
                <SortTh sortKey="close" {...sort}>最新价</SortTh>
                <SortTh sortKey="pct_chg" {...sort}>涨跌幅</SortTh>
              </tr>
            </thead>
            <tbody>
              {shown.map((row) => (
                <tr
                  key={row.code}
                  onClick={() => {
                    // 点行时把自选列表存下，个股页就能 ← → 前后翻。
                    // 转债 / ETF 剔掉：它们没有个股页，← → 走到只会打开「代码不存在」
                    rememberStockList(
                      shown.filter((item) => hasStockPage(item.code)).map((item) => item.code),
                    )
                  }}
                >
                  <td className="!text-left">
                    {isBondCode(row.code) ? (
                      <Link
                        to={`/cb/${encodeURIComponent(row.code)}`}
                        className="num text-fg-muted hover:text-accent"
                      >
                        {row.code}
                      </Link>
                    ) : isEtfCode(row.code) ? (
                      // ETF 没有单只页面，纯文本（别做 `/stock/510300` 的假跳转）
                      <span className="num text-fg-muted">{row.code}</span>
                    ) : (
                      <StockLink code={row.code} className="num text-fg-muted">
                        {row.code}
                      </StockLink>
                    )}
                  </td>
                  <td className="!text-left">
                    {isBondCode(row.code) ? (
                      <span className="text-fg">
                        {row.name ?? row.code}
                        <span className="ml-1.5 text-[11px] text-warn">债</span>
                      </span>
                    ) : isEtfCode(row.code) ? (
                      <span className="text-fg">
                        {row.name ?? row.code}
                        <span className="ml-1.5 text-[11px] text-accent">ETF</span>
                      </span>
                    ) : (
                      <>
                        <StockLink code={row.code}>{row.name ?? row.code}</StockLink>
                        <QuickResearch code={row.code} />
                      </>
                    )}
                  </td>
                  <td>
                    <span className={`num ${toneOf(row.pct_chg)}`}>
                      {fmtNum(row.close, 2)}
                    </span>
                  </td>
                  <td>
                    <span className={`num ${toneOf(row.pct_chg)}`}>{fmtPct(row.pct_chg)}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  )
}
