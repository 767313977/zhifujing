import type { PromotionFunnelQuality as Quality } from '../api/types'
import QualityBadge from './QualityBadge'
import type { QualityTone } from './QualityBadge'

const STATUS_LABEL: Record<string, string> = {
  VERIFIED: '已验证',
  PARTIAL: '部分可验证',
  UNVERIFIED: '不可验证',
  UNVERIFIABLE: '不可验证',
  EMPTY: '无样本',
  NOT_COLLECTED: '未采集',
}

const STATUS_TONE: Record<string, QualityTone> = {
  VERIFIED: 'trusted',
  PARTIAL: 'partial',
  UNVERIFIED: 'danger',
  UNVERIFIABLE: 'danger',
  EMPTY: 'missing',
  NOT_COLLECTED: 'missing',
}

const REASON_LABEL: Record<string, string> = {
  PREVIOUS_UP_POOL_MISSING: '昨日涨停池无数据',
  PREVIOUS_UP_POOL_UNVERIFIED: '昨日涨停池采集状态不可信',
  TODAY_UP_POOL_MISSING: '今日涨停池无数据',
  TODAY_UP_POOL_UNVERIFIED: '今日涨停池采集状态不可信',
  TODAY_BROKEN_POOL_MISSING: '今日炸板池无数据',
  TODAY_BROKEN_POOL_UNVERIFIED: '今日炸板池采集状态不可信',
  DAILY_QUOTE_MISSING: '部分股票缺少今日日线',
  POOL_CONFLICT: '部分股票同时出现在涨停与炸板池',
  CONSECUTIVE_MISMATCH: '部分股票连板高度不衔接',
  COLLECTION_FAILED: '采集失败',
  COLLECTION_SKIPPED: '采集被跳过',
  SOURCE_STATUS_UNKNOWN: '缺少采集状态证据',
  UP_POOL_EMPTY_WITH_OK_LOG: '涨停池日志成功但实际 0 行（疑似来源空表）',
  NO_PREVIOUS_TRADE_DAY: '没有上一交易日',
}

export default function PromotionFunnelQuality({
  quality,
  tradeDate,
  prevDate,
}: {
  quality: Quality
  tradeDate: string
  prevDate: string | null
}) {
  const reasons = [...new Set(quality.reasons)]
  return (
    <div className="border-b border-line-soft px-3 py-2.5">
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <QualityBadge
          status={quality.status}
          label={STATUS_LABEL[quality.status] ?? quality.status}
          tone={STATUS_TONE[quality.status] ?? 'neutral'}
        />
        <span className="num text-fg-muted">
          观察日 {tradeDate}
          {prevDate ? ` · 基准日 ${prevDate}` : ''}
        </span>
        <span className="text-fg-muted">
          只有「今日涨停池 + 炸板池 + 个股日线」都可核对时，才把未涨停判为失败。
        </span>
      </div>
      {reasons.length > 0 &&
        (reasons.length <= 2 ? (
          <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-[12px] text-warn">
            {reasons.map((reason) => (
              <span key={reason}>{REASON_LABEL[reason] ?? reason}</span>
            ))}
          </div>
        ) : (
          <details className="mt-1.5 text-[12px] text-warn">
            <summary className="cursor-pointer select-none break-all">
              {reasons.slice(0, 2).map((reason) => REASON_LABEL[reason] ?? reason).join(' · ')}
              {` …（共 ${reasons.length} 项，展开）`}
            </summary>
            <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 break-words">
              {reasons.map((reason) => (
                <span key={reason}>{REASON_LABEL[reason] ?? reason}</span>
              ))}
            </div>
          </details>
        ))}
    </div>
  )
}
