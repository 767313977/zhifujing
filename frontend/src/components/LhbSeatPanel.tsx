import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { LhbSeatDetail, LhbSeatHistory, LhbSeatItem, LhbSeatKind } from '../api/types'
import { fmtAmount, toneOf } from '../lib/format'
import StockLink from './StockLink'

interface LhbSeatPanelProps {
  tradeDate: string
  code: string
}

/**
 * 龙虎榜行展开后的**买卖前五席位**（2026-12-08）。
 *
 * 数据只读本地 `lhb_seat`：晚间采集跑过、且这只票在榜上才有；没采到时
 * `available=false`，这里明确说「还没采集」，不画成 0 或「无席位」。
 *
 * 点营业部名 → 在下方展开该席位近 90 日的上榜记录（同一份数据按营业部名倒查）。
 */
export default function LhbSeatPanel({ tradeDate, code }: LhbSeatPanelProps) {
  const [data, setData] = useState<LhbSeatDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    setData(null)
    setError(null)
    setSelected(null)
    api
      .lhbSeats(tradeDate, code)
      .then((detail) => {
        if (alive) setData(detail)
      })
      .catch((err: unknown) => {
        if (alive) setError(err instanceof Error ? err.message : String(err))
      })
    return () => {
      alive = false
    }
  }, [tradeDate, code])

  if (error) {
    return (
      <div className="px-4 py-3 text-[13px] text-danger">席位明细取数失败：{error}</div>
    )
  }
  if (!data) {
    return <div className="px-4 py-3 text-[13px] text-fg-dim">席位明细加载中…</div>
  }
  if (!data.available) {
    return (
      <div className="px-4 py-3 text-[13px] text-fg-dim">
        该日席位明细还没采集（收盘后的晚间采集会补上）——「没采到」不等于「没有席位」。
      </div>
    )
  }

  return (
    <div className="whitespace-normal bg-ink-850/60 px-3 py-3 md:px-4">
      <div className="grid gap-3 md:grid-cols-2">
        <SeatColumn
          title="买入前五"
          side="buy"
          seats={data.buy}
          selected={selected}
          onSelect={setSelected}
        />
        <SeatColumn
          title="卖出前五"
          side="sell"
          seats={data.sell}
          selected={selected}
          onSelect={setSelected}
        />
      </div>
      {selected !== null && (
        <SeatHistory seatName={selected} onClose={() => setSelected(null)} />
      )}
      <div className="mt-2 text-[11px] text-fg-dim">
        游资识别按营业部名称归类（机构专用 / 沪深股通 / 其余营业部），知名席位附市场绰号，仅供参考。
      </div>
    </div>
  )
}

/** 席位标签：游资（含绰号）/ 机构 / 北向。 */
function SeatBadge({
  kind,
  nickname,
  className = '',
}: {
  kind: LhbSeatKind
  nickname: string | null
  className?: string
}) {
  const styles =
    kind === 'institution'
      ? 'border-accent/40 bg-accent/5 text-accent'
      : kind === 'northbound'
        ? 'border-ok/40 bg-ok/5 text-ok'
        : 'border-warn/40 bg-warn/5 text-warn'
  const label = kind === 'institution' ? '机构' : kind === 'northbound' ? '北向' : '游资'
  return (
    <span
      title="按营业部名称归类，仅供参考"
      className={`shrink-0 border px-1 py-[1px] text-[10px] leading-[1.4] whitespace-nowrap ${styles} ${className}`}
    >
      {label}
      {nickname ? ` · ${nickname}` : ''}
    </span>
  )
}

/** 每一侧（买 / 卖）五种席位各几家，给标题行一个一眼可读的概览。 */
function countKinds(seats: LhbSeatItem[]): Record<LhbSeatKind, number> {
  const counts: Record<LhbSeatKind, number> = {
    hot_money: 0,
    institution: 0,
    northbound: 0,
  }
  for (const seat of seats) counts[seat.seat_kind] += 1
  return counts
}

function SeatColumn({
  title,
  side,
  seats,
  selected,
  onSelect,
}: {
  title: string
  side: 'buy' | 'sell'
  seats: LhbSeatItem[]
  selected: string | null
  onSelect: (name: string) => void
}) {
  const counts = countKinds(seats)
  return (
    <div>
      <div className="mb-1 flex flex-wrap items-center gap-x-2 text-[12px] text-fg-dim">
        <span>{title}</span>
        <span className="num">
          游资 {counts.hot_money} · 机构 {counts.institution} · 北向 {counts.northbound}
        </span>
        <span className="text-fg-dim/80">点营业部看近期上榜</span>
      </div>
      {seats.length === 0 ? (
        <div className="border border-line-soft px-2 py-2 text-[13px] text-fg-dim">
          当日没有{side === 'buy' ? '买入' : '卖出'}席位明细
        </div>
      ) : (
        <ol className="divide-y divide-line-soft border border-line-soft">
          {seats.map((seat, index) => {
            const amount = side === 'buy' ? seat.buy_amount : seat.sell_amount
            const ratio = side === 'buy' ? seat.buy_ratio : seat.sell_ratio
            const active = selected === seat.seat_name
            return (
              <li key={`${seat.seat_name}-${index}`}>
                <button
                  type="button"
                  onClick={() => onSelect(seat.seat_name)}
                  title={`查看「${seat.seat_name}」近 90 日上榜记录`}
                  className={`flex w-full items-baseline gap-2 px-2 py-1.5 text-left transition-colors ${
                    active ? 'bg-accent/10' : 'hover:bg-ink-800'
                  }`}
                >
                  <span className="num w-3 shrink-0 text-[11px] text-fg-dim">{index + 1}</span>
                  <span className="link-ink min-w-0 flex-1 truncate text-[13px] underline decoration-dotted underline-offset-2">
                    {seat.seat_name}
                  </span>
                  <SeatBadge kind={seat.seat_kind} nickname={seat.seat_nickname} />
                  <span
                    className={`num shrink-0 text-[12px] ${side === 'buy' ? 'text-up' : 'text-down'}`}
                  >
                    {fmtAmount(amount)}
                  </span>
                  <span className="num w-14 shrink-0 text-right text-[11px] text-fg-dim">
                    {ratio == null ? '—' : `占比 ${(ratio * 100).toFixed(1)}%`}
                  </span>
                </button>
              </li>
            )
          })}
        </ol>
      )}
    </div>
  )
}

function SeatHistory({ seatName, onClose }: { seatName: string; onClose: () => void }) {
  const [data, setData] = useState<LhbSeatHistory | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    setData(null)
    setError(null)
    api
      .lhbSeatHistory(seatName, 90)
      .then((history) => {
        if (alive) setData(history)
      })
      .catch((err: unknown) => {
        if (alive) setError(err instanceof Error ? err.message : String(err))
      })
    return () => {
      alive = false
    }
  }, [seatName])

  return (
    <div className="mt-3 border border-line-soft bg-ink-900">
      <div className="flex items-center gap-2 border-b border-line-soft px-2.5 py-1.5">
        <span className="min-w-0 flex-1 truncate text-[12px] text-fg-muted">
          「{seatName}」近 90 日上榜
          {data ? ` · ${data.items.length} 条` : ''}
        </span>
        {data && <SeatBadge kind={data.seat_kind} nickname={data.seat_nickname} />}
        <button
          type="button"
          onClick={onClose}
          className="shrink-0 text-[12px] text-fg-dim transition-colors hover:text-fg"
        >
          关闭
        </button>
      </div>
      {error ? (
        <div className="px-2.5 py-2 text-[13px] text-danger">取数失败：{error}</div>
      ) : !data ? (
        <div className="px-2.5 py-2 text-[13px] text-fg-dim">加载中…</div>
      ) : data.items.length === 0 ? (
        <div className="px-2.5 py-2 text-[13px] text-fg-dim">
          没有该席位的上榜记录（只覆盖已采集的席位明细）
        </div>
      ) : (
        <ul className="max-h-[220px] overflow-auto">
          {data.items.map((item) => (
            <li
              key={`${item.trade_date}-${item.code}`}
              className="flex items-center gap-2 border-b border-line-soft px-2.5 py-1 text-[12px] last:border-b-0"
            >
              <span className="num w-10 shrink-0 text-fg-dim">
                {item.trade_date.slice(5)}
              </span>
              <StockLink code={item.code} className="min-w-0 flex-1 truncate">
                {item.name ?? item.code}
              </StockLink>
              <span
                className={`shrink-0 ${item.side === 'buy' ? 'text-up' : 'text-down'}`}
              >
                {item.side === 'buy' ? '买入' : '卖出'}
              </span>
              <span className={`num w-20 shrink-0 text-right ${toneOf(item.net_amount)}`}>
                {fmtAmount(item.net_amount)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
