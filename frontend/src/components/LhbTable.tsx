import { Fragment, useState } from 'react'
import type { LhbItem } from '../api/types'
import { fmtAmount, fmtNum, fmtPct, toneOf } from '../lib/format'
import { useSort } from '../lib/sort'
import type { SortSpecs } from '../lib/sort'
import type { TableColumn } from '../lib/tableClipboard'
import LhbSeatPanel from './LhbSeatPanel'
import Panel from './Panel'
import SortTh from './SortTh'
import StockLink from './StockLink'
import TableCopyActions from './TableCopyActions'

interface LhbTableProps {
  items: LhbItem[]
  /** 切日期取数期间为真，空列表会显示成「当日无数据」而非「加载中」 */
  loading?: boolean
  delay?: number
  /** 是否播浮现动画（默认开）。Tab 内复用的表传 false，避免每次切换重播（复查 P2-7） */
  animate?: boolean
}

/** 先按净买额看谁被抢、再按买卖额看谁换手最大，最后才是文字列 */
const LHB_SORTS: SortSpecs<LhbItem> = {
  code: { value: (item) => item.code, first: 'asc' },
  name: { value: (item) => item.name, first: 'asc' },
  pct_chg: { value: (item) => item.pct_chg },
  close: { value: (item) => item.close },
  net_buy: { value: (item) => item.net_buy },
  buy_amount: { value: (item) => item.buy_amount },
  sell_amount: { value: (item) => item.sell_amount },
  reason: { value: (item) => item.reason, first: 'asc' },
  interpretation: { value: (item) => item.interpretation, first: 'asc' },
}

/** 「复制整表」的列口径：与表头一一对应，取原始数字方便在 Excel 里再算 */
const COPY_COLUMNS: TableColumn<LhbItem>[] = [
  { label: '代码', value: (item) => item.code },
  { label: '名称', value: (item) => item.name },
  { label: '涨跌幅', value: (item) => item.pct_chg },
  { label: '收盘价', value: (item) => item.close },
  { label: '净买额', value: (item) => item.net_buy },
  { label: '买入额', value: (item) => item.buy_amount },
  { label: '卖出额', value: (item) => item.sell_amount },
  { label: '上榜原因', value: (item) => item.reason },
  { label: '解读', value: (item) => item.interpretation },
]

export default function LhbTable({
  items,
  loading = false,
  delay = 340,
  animate = true,
}: LhbTableProps) {
  // 首屏不排：后端已经是「净买额从大到小」，不必再排一遍
  const [sort, shown] = useSort(items, LHB_SORTS, { key: null })
  // 同一时间只展开一行席位（表里一行已经很高，多个一起展开会把页面拉太长）
  const [expanded, setExpanded] = useState<string | null>(null)

  return (
    <Panel
      title="龙虎榜"
      meta={
        <span className="num">
          {loading ? '加载中…' : `${items.length} 条`}
          {/* 标出**实际数据日**（后端会回落到「最近有龙虎榜的一天」）：龙虎榜要收盘后
              （甚至晚上）才发布，15:05 那趟取不到，所以这里常常是上一个交易日的 ——
              不标的话「67 条」会被当成今天的。同股多原因会重复也提前说明，避免误读。 */}
          {!loading && items.length > 0 && (
            <span className="ml-2 text-fg-dim">
              {items[0].trade_date} · 同股多原因会重复 · 点列头排序 · 点「查看」看买卖前五席位
            </span>
          )}
          {!loading && items.length > 0 && (
            <TableCopyActions rows={shown} columns={COPY_COLUMNS} className="ml-3" />
          )}
        </span>
      }
      delay={delay}
      animate={animate}
    >
      {loading ? (
        <div className="px-4 py-8 text-center text-[14px] text-fg-dim">加载中…</div>
      ) : items.length === 0 ? (
        <div className="px-4 py-8 text-center text-[14px] text-fg-dim">当日无数据</div>
      ) : (
        <div className="max-h-[440px] overflow-auto">
          <table className="grid-table">
            <thead>
              <tr>
                <SortTh sortKey="code" {...sort}>代码</SortTh>
                <SortTh sortKey="name" align="left" {...sort}>名称</SortTh>
                <SortTh sortKey="pct_chg" {...sort}>涨跌幅</SortTh>
                <SortTh sortKey="close" {...sort}>收盘价</SortTh>
                <SortTh sortKey="net_buy" {...sort}>净买额</SortTh>
                <SortTh sortKey="buy_amount" {...sort}>买入额</SortTh>
                <SortTh sortKey="sell_amount" {...sort}>卖出额</SortTh>
                <SortTh sortKey="reason" align="left" {...sort}>上榜原因</SortTh>
                <SortTh sortKey="interpretation" align="left" {...sort}>解读</SortTh>
                <th className="w-[72px]">席位</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((item) => {
                // 用 code+reason 作稳定 key：同股多原因是不同的行（reason 区分它们），
                // 不再带 index —— 点列头排序后顺序一变、index 跟着变，React 会把整行
                // 卸载重建（本来只该挪位置）
                const rowKey = `${item.code}-${item.reason}`
                const open = expanded === rowKey
                return (
                  <Fragment key={rowKey}>
                    <tr
                      // 上榜原因与解读被截断，完整内容放在行 tooltip 里，信息不丢
                      title={[
                        `${item.name ?? ''} ${item.code}`,
                        `上榜原因：${item.reason}`,
                        item.interpretation ? `解读：${item.interpretation}` : null,
                        `净买额 ${fmtAmount(item.net_buy)}`,
                        `买入额 ${fmtAmount(item.buy_amount)}`,
                        `卖出额 ${fmtAmount(item.sell_amount)}`,
                      ]
                        .filter(Boolean)
                        .join('\n')}
                    >
                      <td>
                        <StockLink code={item.code} className="num text-fg-muted">
                          {item.code}
                        </StockLink>
                      </td>
                      <td className="!text-left">
                        <StockLink code={item.code}>{item.name ?? item.code}</StockLink>
                      </td>
                      <td>
                        <span className={`num ${toneOf(item.pct_chg)}`}>
                          {fmtPct(item.pct_chg)}
                        </span>
                      </td>
                      <td>
                        <span className="num">{fmtNum(item.close, 2)}</span>
                      </td>
                      <td>
                        <span className={`num font-medium ${toneOf(item.net_buy)}`}>
                          {fmtAmount(item.net_buy)}
                        </span>
                      </td>
                      <td>
                        <span className="num text-fg-muted">
                          {fmtAmount(item.buy_amount)}
                        </span>
                      </td>
                      <td>
                        <span className="num text-fg-muted">
                          {fmtAmount(item.sell_amount)}
                        </span>
                      </td>
                      <td className="!text-left">
                        <span className="inline-block max-w-[140px] truncate align-bottom text-[13px] text-fg-muted">
                          {item.reason}
                        </span>
                      </td>
                      <td className="!text-left">
                        <span className="inline-block max-w-[120px] truncate align-bottom text-[13px] text-fg-dim">
                          {item.interpretation ?? '—'}
                        </span>
                      </td>
                      <td>
                        <button
                          type="button"
                          aria-expanded={open}
                          onClick={() => setExpanded(open ? null : rowKey)}
                          className="border border-line px-1.5 py-[1px] text-[12px] text-fg-muted transition-colors hover:border-fg-dim hover:text-fg"
                        >
                          {open ? '收起' : '查看'}
                        </button>
                      </td>
                    </tr>
                    {open && (
                      <tr>
                        <td colSpan={10} className="!p-0 !text-left !whitespace-normal">
                          <LhbSeatPanel tradeDate={item.trade_date} code={item.code} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  )
}
