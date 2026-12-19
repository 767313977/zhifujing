/**
 * 盘后数据质量（S4-B）—— **只读诊断**。
 *
 * 这里回答「今天这个榜单为什么是空的 / 为什么不能拿它做历史信号」，
 * 不提供一键修复或补采按钮：数据缺口要么等下次采集，要么由运维显式处理。
 */

import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import type { QualityOverview, QualitySourceItem, QualityTimeline } from '../api/types'
import DateContextNotice from '../components/DateContextNotice'
import Layout from '../components/Layout'
import LoadState from '../components/LoadState'
import OverflowRegion from '../components/OverflowRegion'
import Panel from '../components/Panel'
import QualityBadge from '../components/QualityBadge'
import type { QualityTone } from '../components/QualityBadge'

const SOURCE_LABEL: Record<string, string> = {
  stock_daily: '个股日线',
  limit_pool: '涨停 / 炸板池',
  sector_member: '板块成分快照',
  market_sentiment: '市场情绪',
  auction_snapshot: '集合竞价',
  trade_calendar: '交易日历',
}

const STATUS_LABEL: Record<string, string> = {
  VERIFIED_SOURCE: '可信（本来源口径）',
  PARTIAL: '部分可信',
  UNVERIFIABLE: '不可验证',
  UNVERIFIED: '不可信',
  EMPTY: '无样本',
  NOT_COLLECTED: '未采集',
  SOURCE_ERROR: '查询异常',
  PENDING: '待观察',
  NOT_TRADE_DAY: '非交易日',
}

const STATUS_TONE: Record<string, QualityTone> = {
  VERIFIED_SOURCE: 'trusted',
  PARTIAL: 'partial',
  UNVERIFIABLE: 'danger',
  UNVERIFIED: 'danger',
  EMPTY: 'missing',
  NOT_COLLECTED: 'missing',
  SOURCE_ERROR: 'danger',
  PENDING: 'pending',
  NOT_TRADE_DAY: 'missing',
}

const TIMELINE_TONE: Record<string, string> = {
  VERIFIED_SOURCE: 'bg-accent/25 border-accent/50',
  PARTIAL: 'bg-warn/25 border-warn/50',
  UNVERIFIABLE: 'bg-danger/25 border-danger/50',
  NOT_COLLECTED: 'bg-ink-800 border-line',
  SOURCE_ERROR: 'bg-danger/50 border-danger',
  PENDING: 'bg-ink-800 border-line',
  NOT_TRADE_DAY: 'bg-ink-900 border-line',
}

/**
 * 原因码中文短说明（V5.4 G）。英文原码**始终保留**在同一行供排查，这里只做可读性补充；
 * 遇到未登记的新码时原样显示，不猜测含义。
 */
const REASON_LABEL: Record<string, string> = {
  DAILY_NOT_COLLECTED: '个股日线未采集',
  DAILY_FIELDS_NULL: '个股日线存在空字段',
  NO_MEMBERS_SNAPSHOT: '当日无板块成分快照',
  NO_MEMBERS_COMPLETION_LOG: '缺成分完成证明（质量判定未读取成员任务日志）',
  SENTIMENT_NOT_COLLECTED: '市场情绪未采集',
  SENTIMENT_FIELDS_NULL: '情绪快照存在空字段',
  POOL_NOT_COLLECTED: '涨跌停池未采集',
  POOL_LOG_MISSING_WITH_ROWS: '池有数据行但缺采集日志',
  LATEST_ATTEMPT_FAILED_SNAPSHOT_RETAINED: '最近一次采集失败，沿用旧快照',
  AUCTION_NOT_COLLECTED: '集合竞价未采集',
  AUCTION_SOURCE_UNAVAILABLE: '竞价来源不可用',
  AUCTION_0926_SOURCE_UNAVAILABLE: '09:26 终值来源不可用',
  AUCTION_0926_MISSING: '缺 09:26 终值帧',
  AUCTION_0931_PENDING: '09:31 承接帧待采集',
  AUCTION_0931_SOURCE_UNAVAILABLE: '09:31 来源不可用',
  AUCTION_0931_MISSING: '缺 09:31 承接帧',
  REAL_AUCTION_DATA_NOT_YET_VERIFIED: '竞价真实交易日验收未完成',
  CALENDAR_EMPTY: '交易日历为空',
  CALENDAR_DEPENDENCY_UNAVAILABLE: '交易日历依赖不可用',
  NOT_A_TRADE_DAY: '非交易日',
  NOT_TRADE_DAY: '非交易日',
  NOT_COLLECTED: '未采集',
  FUTURE_DATE: '观察日晚于当前日期',
  NOT_IN_WINDOW: '不在查询窗口内',
  DB_QUERY_FAILED: '数据库查询失败',
  DB_SCHEMA_UNAVAILABLE: '表结构不可用',
  PENDING: '待采集',
}

function reasonText(code: string): string {
  return REASON_LABEL[code] ?? code
}

function isWeekendDate(value: string | undefined | null): boolean {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const [y, m, d] = value.split('-').map(Number)
  const day = new Date(Date.UTC(y, m - 1, d, 12)).getUTCDay()
  return day === 0 || day === 6
}

const FIELD_CLASS =
  'num border border-line bg-ink-900 px-2 py-[3px] text-[13px] text-fg outline-none focus:border-fg-dim'

const FILTERS = [
  { key: 'all', label: '全部' },
  { key: 'trusted', label: '可信' },
  { key: 'partial', label: '部分' },
  { key: 'missing', label: '未采集/不可验证' },
] as const

type FilterKey = (typeof FILTERS)[number]['key']

const SOURCE_LINK: Record<string, { to: string; label: string }> = {
  limit_pool: { to: '/limit-up', label: '去涨停复盘' },
  sector_member: { to: '/sectors', label: '去板块题材' },
  market_sentiment: { to: '/sentiment', label: '去情绪周期' },
  auction_snapshot: { to: '/auction', label: '去竞价强度' },
}

function matches(item: QualitySourceItem, filter: FilterKey): boolean {
  if (filter === 'all') return true
  if (filter === 'trusted') return item.status === 'VERIFIED_SOURCE'
  if (filter === 'partial') return item.status === 'PARTIAL'
  return ['NOT_COLLECTED', 'UNVERIFIABLE', 'NOT_TRADE_DAY', 'PENDING', 'SOURCE_ERROR'].includes(item.status)
}

function StatusBadge({ status }: { status: string }) {
  return (
    <QualityBadge
      status={status}
      label={STATUS_LABEL[status] ?? status}
      tone={STATUS_TONE[status] ?? 'neutral'}
    />
  )
}

function Detail({ item }: { item: QualitySourceItem }) {
  const extra = item as Record<string, unknown>
  const taxonomies = Array.isArray(extra.taxonomies) ? extra.taxonomies : []
  const frames = Array.isArray(extra.frames) ? extra.frames : []
  const missing = Array.isArray(extra.missing_fields) ? extra.missing_fields : []
  const poolDims = ['up', 'broken', 'down']
    .map((key) => {
      const row = extra[`pool_${key}`]
      if (!row || typeof row !== 'object') return null
      const record = row as Record<string, unknown>
      return `${key.toUpperCase()} ${String(record.status ?? '—')}（${String(
        record.rows ?? 0,
      )} 行）`
    })
    .filter(Boolean)
  const auctionResult = extra.auction_result_status ? String(extra.auction_result_status) : null
  const postOpen = extra.post_open_status ? String(extra.post_open_status) : null
  const combined = extra.combined_view_status ? String(extra.combined_view_status) : null
  return (
    <div className="grid gap-2 bg-ink-850 px-4 py-3 text-[12px] lg:grid-cols-2">
      <div>
        <div className="text-fg-dim">最近一次尝试</div>
        <div className="num text-fg-muted">
          {item.latest_attempt
            ? `${String(item.latest_attempt.status ?? '—')} · ${
                String(item.latest_attempt.created_at ?? '—')
              }`
            : '—'}
        </div>
        <div className="mt-2 text-fg-dim">最近有效快照</div>
        <div className="num text-fg-muted">{item.latest_valid_snapshot ?? '—'}</div>
        <div className="mt-2 text-fg-dim">来源最新观测日</div>
        <div className="num text-fg-muted">{item.latest_observation_date ?? '—'}</div>
        {item.status === 'SOURCE_ERROR' ? (
          <div className="mt-2 text-danger">数据源查询异常，无法断言未采集</div>
        ) : null}
        {item.note ? <div className="mt-2 text-fg-dim">{item.note}</div> : null}
      </div>
      <div>
        <div className="text-fg-dim">原因码</div>
        <div className="mt-1 flex flex-wrap gap-1">
          {item.reason_codes.length ? (
            item.reason_codes.map((code) => (
              <span
                key={code}
                title={code}
                className="rounded border border-line-soft px-1.5 py-0.5 text-[11px] break-all"
              >
                {reasonText(code)}
                <span className="num ml-1 opacity-65">{code}</span>
              </span>
            ))
          ) : (
            <span className="text-fg-muted">—</span>
          )}
        </div>
        {combined ? (
          <div className="mt-2 text-fg-muted">
            组合视图：{STATUS_LABEL[combined] ?? combined}
            {extra.previous_snapshot_available ? ' · 有历史快照' : ''}
            {extra.current_attempt_failed ? ' · 最近尝试失败' : ''}
          </div>
        ) : null}
        {poolDims.length ? <div className="mt-2 num text-fg-muted">三池：{poolDims.join(' · ')}</div> : null}
        {auctionResult || postOpen ? (
          <div className="mt-2 num text-fg-muted">
            竞价终值：{auctionResult ?? '—'} · 开盘承接：{postOpen ?? '—'}
          </div>
        ) : null}
        {taxonomies.length ? (
          <div className="mt-2 text-fg-muted">
            分类覆盖：
            {(taxonomies as Array<Record<string, unknown>>)
              .map(
                (row) =>
                  `${String(row.taxonomy)} ${String(row.observed_sectors)}/${String(
                    row.expected_sectors,
                  )}`,
              )
              .join(' · ')}
          </div>
        ) : null}
        {frames.length ? (
          <div className="mt-2 num text-fg-muted">竞价帧：{frames.join(' · ')}</div>
        ) : null}
        {missing.length ? (
          <div className="mt-2 text-fg-muted">空字段：{missing.join(' · ')}</div>
        ) : null}
      </div>
    </div>
  )
}

export default function DataQuality() {
  // A01：URL 只读来源日，不写入日期控件、不改变请求参数。
  const [params] = useSearchParams()
  const sourceDate = params.get('date')
  const [date, setDate] = useState('')
  const [days, setDays] = useState(30)
  const [filter, setFilter] = useState<FilterKey>('all')
  const [expanded, setExpanded] = useState<string | null>(null)
  const [source, setSource] = useState('limit_pool')
  const [data, setData] = useState<QualityOverview | null>(null)
  const [timeline, setTimeline] = useState<QualityTimeline | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [timelineError, setTimelineError] = useState<string | null>(null)
  // 仅展示用：标明来源时间线正在更新，不参与请求参数与依赖。
  const [timelineLoading, setTimelineLoading] = useState(true)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError(null)
    api
      .qualityOverview(date || null, days)
      .then((payload) => {
        if (active) setData(payload)
      })
      .catch((err: Error) => {
        if (active) {
          setData(null)
          setError(err.message || '接口出错')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [date, days])

  useEffect(() => {
    let active = true
    setTimelineError(null)
    setTimelineLoading(true)
    api
      .qualityTimeline(source, days)
      .then((payload) => {
        if (active) setTimeline(payload)
      })
      .catch((err: Error) => {
        if (active) {
          setTimeline(null)
          setTimelineError(err.message || '接口出错')
        }
      })
      .finally(() => {
        if (active) setTimelineLoading(false)
      })
    return () => {
      active = false
    }
  }, [source, days])

  const items = useMemo(
    () => (data?.items ?? []).filter((item) => matches(item, filter)),
    [data, filter],
  )

  // 展示层判断（不新增请求、不改默认参数）：未手选观察日时，接口按服务端自然日返回；
  // 周末/非交易日的「未采集」是日历事实，不是数据缺失。显式指定日期始终优先。
  const asOfWeekend = !date && isWeekendDate(data?.as_of)
  const calendarNotTradeDay = (data?.items ?? []).some(
    (item) => item.source === 'trade_calendar' && item.status === 'NOT_TRADE_DAY',
  )
  const latestObservation = (data?.items ?? []).reduce<string | null>((latest, item) => {
    const value = item.latest_observation_date
    if (!value) return latest
    return !latest || value > latest ? value : latest
  }, null)

  return (
    <Layout researchHost={false}>
    <div className="grid min-w-0 gap-4" style={{ gridTemplateColumns: 'minmax(0, 1fr)' }}>
      <Panel
        title="盘后数据质量"
        meta={
          loading
            ? '正在更新…'
            : data
              ? `数据库 ${data.database ?? '—'} · 观察日 ${data.as_of}${
                  date ? '（手选，优先）' : '（未手选=服务端自然日）'
                } · ${data.quality_version ?? 'data-quality-v2'}`
              : undefined
        }
      >
        <div className="flex flex-wrap items-end gap-3 border-b border-line-soft px-4 py-3 text-[13px]">
          <label className="grid gap-1">
            <span className="text-fg-dim">观察日</span>
            <input
              id="quality-date-input"
              type="date"
              value={date}
              onChange={(event) => setDate(event.target.value)}
              className={`${FIELD_CLASS} w-[150px]`}
            />
          </label>
          <button
            type="button"
            onClick={() => setDate('')}
            disabled={!date}
            title="清除手选日期，恢复接口默认（服务端自然日）；不会改变任何接口参数语义"
            className="border border-line bg-ink-900 px-2 py-1 text-[12px] text-fg-muted hover:text-fg disabled:cursor-not-allowed disabled:opacity-50"
          >
            恢复默认观察日
          </button>
          <label className="grid gap-1">
            <span className="text-fg-dim">窗口</span>
            <select
              value={days}
              onChange={(event) => setDays(Number(event.target.value))}
              className={`${FIELD_CLASS} w-[110px]`}
            >
              {[30, 60, 120, 250].map((value) => (
                <option key={value} value={value}>
                  {value} 日
                </option>
              ))}
            </select>
          </label>
          <div className="flex flex-wrap gap-1">
            {FILTERS.map((entry) => (
              <button
                key={entry.key}
                type="button"
                onClick={() => setFilter(entry.key)}
                className={`rounded border px-2 py-1 text-[12px] ${
                  filter === entry.key
                    ? 'border-accent text-accent'
                    : 'border-line-soft text-fg-muted'
                }`}
              >
                {entry.label}
              </button>
            ))}
          </div>
          <div className="ml-auto text-[12px] text-fg-dim">
            只读诊断，不提供一键修复 / 回补
          </div>
        </div>
        <div className="grid gap-2 border-b border-line-soft px-4 py-2">
          {sourceDate ? (
            <DateContextNotice
              sourceDate={sourceDate}
              currentDate={data?.as_of}
              loaded={!loading && !error}
              targetId="quality-date-input"
            />
          ) : null}
          {!loading && !error && (asOfWeekend || calendarNotTradeDay) ? (
            <div
              data-quality-weekend-notice
              className="num flex flex-wrap items-center gap-x-2 gap-y-1 border border-warn/40 bg-warn/5 px-2 py-1.5 text-[12px] text-fg-muted"
            >
              <span className="font-medium text-warn">
                {date ? '手选观察日' : '未手选观察日'}：{data?.as_of} 为非交易日/周末
              </span>
              <span>
                此时多项「未采集」是日历事实，不等于采集失败；仅以状态码与完成证明为准，不把它当真实零值。
              </span>
              {latestObservation ? (
                <span className="text-fg-dim">来源最新观测日 {latestObservation}</span>
              ) : null}
              <span className="text-fg-dim">可在上方手选最近交易日查看实际覆盖（显式日期始终优先）。</span>
            </div>
          ) : null}
          {!loading && !error && latestObservation && data?.as_of && latestObservation !== data.as_of ? (
            <div className="num text-[11px] text-fg-dim">
              观察日 {data.as_of} · 来源最新观测日 {latestObservation}（仅说明最近一次本地观测，不代表该观察日完整）
            </div>
          ) : null}
        </div>

        {loading ? (
          <div className="px-4 py-10">
            <LoadState loading />
            <div className="mt-1 text-center text-[12px] text-fg-muted">正在更新数据源概览…</div>
          </div>
        ) : error ? (
          <LoadState error={error} className="px-4 py-10" />
        ) : items.length === 0 ? (
          <LoadState emptyText="当前筛选下没有数据源" className="px-4 py-10" />
        ) : (
          <OverflowRegion label="数据源质量明细表">
            <table className="grid-table min-w-full text-[12px]" data-testid="quality-table">
              <thead>
                <tr>
                  <th>数据源</th>
                  <th>状态</th>
                  <th>已观察</th>
                  <th>板块覆盖</th>
                  <th>完成证明</th>
                  <th>最新观测日</th>
                  <th>说明</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <ItemRow
                    key={item.source}
                    item={item}
                    expanded={expanded === item.source}
                    onToggle={() =>
                      setExpanded((current) => (current === item.source ? null : item.source))
                    }
                  />
                ))}
              </tbody>
            </table>
          </OverflowRegion>
        )}
      </Panel>

      <Panel
        title="来源时间线"
        meta={
          <span className="num">
            {source} · {days} 日 · 时间线窗口 {timeline?.window_start ?? '—'} ~{' '}
            {timeline?.window_end ?? '—'}（独立于上方观察日，不随观察日变化）
          </span>
        }
      >
        <div className="flex flex-wrap items-center gap-3 border-b border-line-soft px-4 py-3">
          <select
            value={source}
            onChange={(event) => setSource(event.target.value)}
            className={`${FIELD_CLASS} w-[180px]`}
            aria-label="来源"
          >
            {Object.entries(SOURCE_LABEL).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
          <span className="text-[12px] text-fg-muted">
            时间线按来源与窗口查询，不接收观察日参数
          </span>
          {timelineLoading ? (
            <span role="status" aria-live="polite" className="text-[12px] text-fg-muted">
              正在更新来源时间线…
            </span>
          ) : null}
        </div>
        {timelineError ? (
          <LoadState error={timelineError} className="px-4 py-8" />
        ) : timelineLoading && !timeline ? (
          <LoadState loading className="px-4 py-8" />
        ) : !timeline ? (
          <LoadState loading className="px-4 py-8" />
        ) : timelineLoading ? (
          <div className="px-4 py-8 text-center text-[12px] text-fg-muted">
            正在更新「{SOURCE_LABEL[source] ?? source}」的时间线…
          </div>
        ) : (
          <>
            <div className="flex flex-wrap gap-1 px-4 py-3">
              {timeline.points.map((point) => (
                <span
                  key={point.trade_date ?? 'none'}
                  title={`${point.trade_date ?? '—'} · ${
                    STATUS_LABEL[point.status] ?? point.status
                  }`}
                  className={`h-4 w-4 rounded-sm border ${
                    TIMELINE_TONE[point.status] ?? 'bg-ink-800 border-line'
                  }`}
                />
              ))}
            </div>
            <details className="px-4 pb-3 text-[12px] text-fg-muted">
              <summary className="cursor-pointer select-none">可读明细（{timeline.points.length} 日）</summary>
              <ul className="mt-1 grid gap-0.5 md:grid-cols-2">
                {timeline.points.map((point) => (
                  <li key={point.trade_date ?? 'none'} className="num flex gap-2">
                    <span>{point.trade_date ?? '—'}</span>
                    <span>{STATUS_LABEL[point.status] ?? point.status}</span>
                    <span className="break-all opacity-80">{point.status}</span>
                  </li>
                ))}
              </ul>
            </details>
          </>
        )}
        <div className="flex flex-wrap gap-3 px-4 pb-3 text-[12px] text-fg-dim">
          <Link className="text-accent" to="/sentiment">
            情绪周期
          </Link>
          <Link className="text-accent" to="/sectors">
            板块题材
          </Link>
          <Link className="text-accent" to="/auction">
            竞价强度
          </Link>
          <Link className="text-accent" to="/limit-up">
            涨停复盘
          </Link>
        </div>
      </Panel>
    </div>
    </Layout>
  )
}

function ItemRow({
  item,
  expanded,
  onToggle,
}: {
  item: QualitySourceItem
  expanded: boolean
  onToggle: () => void
}) {
  const link = SOURCE_LINK[item.source]
  return (
    <>
      <tr className="cursor-pointer" onClick={onToggle}>
        <td className="!text-left">
          <button
            type="button"
            aria-expanded={expanded}
            className="text-left text-fg underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            {SOURCE_LABEL[item.source] ?? item.source}
          </button>
          <div className="num text-[11px] text-fg-dim">{item.source}</div>
        </td>
        <td>
          <StatusBadge status={item.status} />
        </td>
        <td className="num">
          {item.observed_rows}
          {item.expected_rows != null ? ` / ${item.expected_rows}` : ''}
        </td>
        <td className="num">
          {item.observed_sectors != null
            ? `${item.observed_sectors} / ${item.expected_sectors ?? '—'}`
            : '—'}
        </td>
        <td className="text-[11px]">{item.completion_proof ? '是' : '否'}</td>
        <td className="num">{item.latest_observation_date ?? '—'}</td>
        <td className="!text-left text-[11px] text-fg-muted">
          <span className="break-words whitespace-normal" style={{ whiteSpace: 'normal' }}>
            {item.reason_codes.length
              ? item.reason_codes.map((code) => `${reasonText(code)} [${code}]`).join(' · ')
              : '—'}
          </span>
          {link ? (
            <Link className="ml-2 text-accent" to={link.to} onClick={(event) => event.stopPropagation()}>
              {link.label}
            </Link>
          ) : null}
        </td>
      </tr>
      {expanded ? (
        <tr>
          <td colSpan={7} className="p-0">
            <Detail item={item} />
          </td>
        </tr>
      ) : null}
    </>
  )
}
