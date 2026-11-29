import { Link } from 'react-router-dom'
import type { PatternStock, PatternSummary } from '../api/types'
import { fmtAmount, fmtPct, toneOf } from '../lib/format'
import { useSort } from '../lib/sort'
import type { SortSpecs } from '../lib/sort'
import { rememberStockList } from '../lib/stockNav'
import type { TableColumn } from '../lib/tableClipboard'
import Panel from './Panel'
import SortTh from './SortTh'
import TableCopyActions from './TableCopyActions'

/** 首页列几只。首页要的是「今天有什么值得看」，不是完整榜单 */
const TOP_SHOWN = 8

/** 首页形态表的排序口径：只在这 8 只里重排，不改变「前 8 是谁」。 */
const PATTERN_SORTS: SortSpecs<PatternStock> = {
  score: { value: (row) => row.score },
  name: { value: (row) => row.name ?? row.code, first: 'asc' },
  patterns: { value: (row) => row.patterns.map((item) => item.pattern_name).join(' · '), first: 'asc' },
  pct_chg: { value: (row) => row.pct_chg },
  avg_amount: { value: (row) => row.avg_amount },
  total_mv: { value: (row) => row.total_mv },
}

/** 「复制整表」的列口径：与表头一一对应，代码 / 名称拆成两列，取原始数字 */
const COPY_COLUMNS: TableColumn<PatternStock>[] = [
  { label: '评分', value: (row) => row.score },
  { label: '代码', value: (row) => row.code },
  { label: '名称', value: (row) => row.name },
  { label: '命中形态', value: (row) => row.patterns.map((item) => item.pattern_name).join(' · ') },
  { label: '涨跌幅', value: (row) => row.pct_chg },
  { label: '日均额', value: (row) => row.avg_amount },
  { label: '市值', value: (row) => row.total_mv },
]

interface PatternPanelProps {
  summary: PatternSummary | null
  stocks: PatternStock[]
  /**
   * 取数失败的原因。必须与「今天没有形态」分开 —— 否则面板里那句
   * 「当日没有命中的形态」会把接口报错说成「今天没有信号」。
   */
  error?: string | null
  delay?: number
}

/**
 * 首页「今日形态」。
 *
 * 排在大盘 / 情绪 / 板块 / 涨停 / 龙虎榜之后、自选股之前：前面几块回答
 * 「今天发生了什么」，这一块回答「明天盯什么」，最后才是自己的票。
 *
 * 个股标签只显示形态名、不显示各自的分数 —— 每行已经有最高分了，
 * 逐个标签再带分数会把这一列撑得很宽，而首页这一列的宽度还要让给涨跌幅。
 * 想看每个形态具体几分，点「全部」去形态页。
 */
export default function PatternPanel({
  summary,
  stocks,
  error = null,
  delay = 0,
}: PatternPanelProps) {
  const counts = summary?.by_pattern ?? []
  const [sort, rows] = useSort(stocks.slice(0, TOP_SHOWN), PATTERN_SORTS, { key: null })

  return (
    <Panel
      title="今日形态"
      meta={
        <span className="num">
          {summary?.trade_date
            ? `${summary.trade_date} · ${summary.total_hits} 条 / ${summary.total_stocks} 只命中`
            : '—'}
          <Link
            to="/patterns"
            className="ml-3 text-fg-dim transition-colors hover:text-accent"
          >
            全部 →
          </Link>
          {!error && stocks.length > 0 && (
            <TableCopyActions rows={rows} columns={COPY_COLUMNS} className="ml-3" />
          )}
        </span>
      }
      delay={delay}
    >
      {error ? (
        <div className="px-4 py-8 text-center text-[14px] text-danger">
          形态数据取数失败：{error}
        </div>
      ) : stocks.length === 0 ? (
        <div className="px-4 py-8 text-center text-[14px] text-fg-dim">
          当日没有命中的形态（形态扫描在收盘采集之后自动跑）
        </div>
      ) : (
        <>
          {/* 形态家数一排：一眼看出「今天什么形态最普遍」，比只看 Top 8 更有信息量 */}
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line-soft px-4 py-2">
            {counts.map((item) => (
              <span key={item.pattern} className="num text-[13px] text-fg-dim">
                {item.pattern_name}
                <span className={`ml-1 ${item.stocks > 0 ? 'text-fg-muted' : 'text-fg-dim'}`}>
                  {item.stocks}
                </span>
              </span>
            ))}
          </div>

          {/* 表格必须套一层 overflow-auto：否则窄视口下多列会把**整个页面**撑出
              横向滚动条（实测 550px 宽时溢出 109px），而不是让表格自己滚。
              这是全站表格的惯例，见 LimitTable / WatchlistPanel */}
          <div className="overflow-auto">
            <table className="grid-table">
              <thead>
                <tr>
                  <SortTh sortKey="score" {...sort}>
                    评分
                  </SortTh>
                  <SortTh sortKey="name" align="left" {...sort}>
                    代码 / 名称
                  </SortTh>
                  <SortTh sortKey="patterns" align="left" {...sort}>
                    命中形态
                  </SortTh>
                  <SortTh sortKey="pct_chg" {...sort}>
                    涨跌幅
                  </SortTh>
                  <SortTh sortKey="avg_amount" title="近 20 日日均成交额" {...sort}>
                    日均额
                  </SortTh>
                  <SortTh sortKey="total_mv" title="总市值：是题材小票还是权重" {...sort}>
                    市值
                  </SortTh>
                </tr>
              </thead>
              <tbody>
                {rows.map((stock) => (
                  <tr
                    key={stock.code}
                    onClick={() => {
                      // 存的是首页这一小份（不是完整榜单），所以前后翻只在这 8 只里走
                      rememberStockList(stocks.slice(0, TOP_SHOWN).map((item) => item.code))
                    }}
                  >
                    <td>
                      <span
                        className={`num ${stock.score >= 95 ? 'text-accent' : 'text-fg-muted'}`}
                      >
                        {stock.score.toFixed(1)}
                      </span>
                    </td>
                    <td className="!text-left">
                      <Link
                        to={`/stock/${encodeURIComponent(stock.code)}`}
                        className="transition-colors hover:text-accent"
                      >
                        <span className="num text-fg-dim">{stock.code}</span>
                        <span className="ml-2 text-fg">{stock.name ?? '—'}</span>
                      </Link>
                    </td>
                    <td className="!text-left">
                      <span className="text-[13px] text-fg-muted">
                        {stock.patterns.map((item) => item.pattern_name).join(' · ')}
                      </span>
                    </td>
                    <td>
                      <span className={`num ${toneOf(stock.pct_chg)}`}>
                        {fmtPct(stock.pct_chg)}
                      </span>
                    </td>
                    <td>
                      <span className="num text-fg-muted">{fmtAmount(stock.avg_amount)}</span>
                    </td>
                    <td>
                      <span className="num text-fg-dim">{fmtAmount(stock.total_mv)}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Panel>
  )
}
