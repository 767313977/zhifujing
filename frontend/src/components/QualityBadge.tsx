/**
 * 可信度 / 覆盖状态徽标（A07）。
 *
 * 可信状态用蓝色 + 文字 + 标记表达，部分可信琥珀、缺失中性、异常带错误标记；
 * 行情涨跌红绿不参与可信度表达。保留原始状态码，不做语义放大。
 */

export type QualityTone = 'trusted' | 'partial' | 'missing' | 'danger' | 'pending' | 'neutral'

const TONE_CLASS: Record<QualityTone, string> = {
  trusted: 'border-accent/50 text-accent',
  partial: 'border-warn/50 text-warn',
  missing: 'border-line text-fg-muted',
  danger: 'border-danger/60 text-danger',
  pending: 'border-line text-fg-muted',
  neutral: 'border-line text-fg-muted',
}

const TONE_MARK: Record<QualityTone, string> = {
  trusted: '✓',
  partial: '△',
  missing: '—',
  danger: '!',
  pending: '…',
  neutral: '·',
}

export default function QualityBadge({
  status,
  label,
  tone = 'neutral',
  className = '',
}: {
  /** 原始状态码（保留展示） */
  status: string
  /** 中文文案（沿用各页原有业务口径） */
  label: string
  tone?: QualityTone
  className?: string
}) {
  return (
    <span
      data-quality-status={status}
      className={`inline-flex min-w-0 max-w-full flex-wrap items-baseline gap-1 border px-2 py-[2px] text-[11px] ${TONE_CLASS[tone]} ${className}`}
    >
      <span aria-hidden>{TONE_MARK[tone]}</span>
      <span className="text-fg">{label}</span>
      {status && status !== label ? (
        <span className="num break-all opacity-75">{status}</span>
      ) : null}
    </span>
  )
}
