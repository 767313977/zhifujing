import type { ReactNode } from 'react'
import { NavLink } from 'react-router-dom'
import Alert from './Alert'
import Panel from './Panel'
import { PREMARKET_TABS } from '../lib/premarketRoutes'

export interface PreMarketStat {
  label: string
  value: string
  hint?: string
  tone?: string
}

interface PreMarketHeaderProps {
  title: string
  description: string
  tradeDate: string | null
  prevTradeDate: string | null
  /** 日期级数据状态文案（交易日 / 已采到 / 未采到 / 非交易日…） */
  dataStatus: string
  statusTone?: string
  /** 接口给出的降级说明（`/api/premarket/summary.note`） */
  note?: string | null
  /** 非致命取数错误（如摘要接口失败而主表正常） */
  metaError?: string | null
  stats: PreMarketStat[]
  /** 盘后口径说明：必须明确不是实时行情 */
  disclaimer: string
  children?: ReactNode
}

function Stat({ stat }: { stat: PreMarketStat }) {
  return (
    <div className="border border-line-soft px-3 py-2" title={stat.hint}>
      <div className="truncate text-[12px] text-fg-dim">{stat.label}</div>
      <div className={`num mt-0.5 text-[15px] ${stat.tone ?? 'text-fg'}`}>{stat.value}</div>
      {stat.hint && <div className="mt-0.5 truncate text-[12px] text-fg-muted">{stat.hint}</div>}
    </div>
  )
}

/**
 * 盘前区域共用头部（竞价异动 / 竞价承接）。
 *
 * 固定包含：两个入口 Tab、功能说明、盘后留存快照声明、交易日期 / 上一交易日、
 * 数据状态、更新时间等摘要，以及可选的质量明细区（children）。
 */
export default function PreMarketHeader({
  title,
  description,
  tradeDate,
  prevTradeDate,
  dataStatus,
  statusTone,
  note,
  metaError,
  stats,
  disclaimer,
  children,
}: PreMarketHeaderProps) {
  return (
    <Panel
      title={title}
      meta={
        <span className="num">
          {tradeDate ?? '—'}
          {prevTradeDate ? ` · 上一交易日 ${prevTradeDate}` : ''}
        </span>
      }
      delay={20}
    >
      <div className="space-y-3 px-4 py-3">
        <nav aria-label="盘前功能" className="flex flex-wrap items-center gap-1.5">
          {PREMARKET_TABS.map((tab) => (
            <NavLink
              key={tab.to}
              to={tab.to}
              className={({ isActive }) =>
                [
                  'border px-3 py-1 text-[13px] whitespace-nowrap transition-colors',
                  isActive
                    ? 'border-accent/60 bg-accent/[0.06] font-semibold text-accent'
                    : 'border-line text-fg-muted hover:border-fg-dim hover:text-fg',
                ].join(' ')
              }
            >
              {tab.label}
            </NavLink>
          ))}
          <span className="ml-auto text-[12px] text-fg-dim">{dataStatus}</span>
        </nav>

        <p className="text-[13px] leading-relaxed text-fg-muted">{description}</p>

        <div
          role="note"
          className="border border-line-soft bg-ink-850/60 px-3 py-2 text-[12px] leading-relaxed text-fg-muted"
        >
          <span className={`font-semibold ${statusTone ?? 'text-warn'}`}>
            盘后留存快照 · 非实时行情
          </span>
          ：{disclaimer}
        </div>

        {note && <Alert tone="accent">{note}</Alert>}
        {metaError && (
          <div className="border border-warn/40 bg-warn/5 px-3 py-2 text-[12px] text-warn">
            盘前摘要取数失败（下方主表数据不受影响）：{metaError}
          </div>
        )}

        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
          {stats.map((stat) => (
            <Stat key={stat.label} stat={stat} />
          ))}
        </div>

        {children}
      </div>
    </Panel>
  )
}
