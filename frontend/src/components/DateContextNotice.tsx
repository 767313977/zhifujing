/**
 * 日期归属提示（A01）：只读展示 URL 来源日与响应实际数据日的关系。
 *
 * 不发起请求、不修改 URL、不回填请求参数。来源日、数据日不一致时明确提示，
 * 并提供仅移动本地焦点的「定位到日期选择」操作。
 */

const DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/

/** 校验合法年月日（YYYY-MM-DD），非法返回 null。 */
function parseIsoDate(raw: string | null | undefined): string | null {
  if (!raw) return null
  const match = DATE_RE.exec(raw.trim())
  if (!match) return null
  const year = Number(match[1])
  const month = Number(match[2])
  const day = Number(match[3])
  const probe = new Date(Date.UTC(year, month - 1, day))
  if (
    probe.getUTCFullYear() !== year ||
    probe.getUTCMonth() !== month - 1 ||
    probe.getUTCDate() !== day
  ) {
    return null
  }
  return raw.trim()
}

export interface DateContextNoticeProps {
  /** URL 里的来源日（原始字符串；空串 / null 表示无来源日） */
  sourceDate?: string | null
  /** 响应返回的实际数据日；undefined 表示尚未取得 */
  currentDate?: string | null
  /** 数据是否已返回（只看展示状态，不影响取数） */
  loaded: boolean
  /** 「定位到日期选择」要聚焦的控件 id */
  targetId?: string
  /** 可选日期列表（如涨停复盘的下拉项）；提供时检查来源日是否在可选范围内 */
  options?: readonly string[]
  /** 无来源日但需要展示当前数据日时的文案前缀 */
  className?: string
}

export default function DateContextNotice({
  sourceDate,
  currentDate,
  loaded,
  targetId,
  options,
  className = '',
}: DateContextNoticeProps) {
  const source = (sourceDate ?? '').trim()
  if (!source) return null

  const parsed = parseIsoDate(source)
  if (parsed === null) {
    return (
      <div
        role="status"
        aria-live="polite"
        data-date-context="invalid"
        className={`text-[12px] text-danger ${className}`}
      >
        来源日期无效：{source}
      </div>
    )
  }

  const outOfRange = Boolean(options && loaded && !options.includes(parsed))
  const actual = currentDate ?? null
  if (!loaded) {
    return (
      <div
        role="status"
        aria-live="polite"
        data-date-context="pending"
        className={`num text-[12px] text-fg-muted ${className}`}
      >
        来源日 {parsed} · 数据日待确认
      </div>
    )
  }
  if (outOfRange) {
    return (
      <div
        role="status"
        aria-live="polite"
        data-date-context="out-of-range"
        className={`num flex flex-wrap items-center gap-2 text-[12px] text-warn ${className}`}
      >
        <span>
          来源日 {parsed} · 当前数据 {actual ?? '—'} · 该日不在可选范围
        </span>
      </div>
    )
  }
  if (!actual) {
    return (
      <div
        role="status"
        aria-live="polite"
        data-date-context="unknown"
        className={`num text-[12px] text-fg-muted ${className}`}
      >
        来源日 {parsed} · 数据日待确认
      </div>
    )
  }
  if (actual === parsed) {
    return (
      <div
        role="status"
        aria-live="polite"
        data-date-context="aligned"
        className={`num text-[12px] text-fg-muted ${className}`}
      >
        观察日 {parsed}
      </div>
    )
  }
  return (
    <div
      role="status"
      aria-live="polite"
      data-date-context="mismatch"
      className={`num flex flex-wrap items-center gap-2 text-[12px] text-warn ${className}`}
    >
      <span>
        来源日 {parsed} · 当前数据 {actual} · 日期未对齐
      </span>
      {targetId ? (
        <button
          type="button"
          className="border border-line px-2 py-[2px] text-[12px] text-fg transition-colors hover:border-fg-dim focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          onClick={() => {
            const target = document.getElementById(targetId)
            if (target instanceof HTMLElement) target.focus()
          }}
        >
          定位到日期选择
        </button>
      ) : null}
    </div>
  )
}
