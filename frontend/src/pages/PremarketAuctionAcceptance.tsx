import { useEffect, useState } from 'react'
import { api, isNoDataError } from '../api/client'
import type {
  AuctionAnomaly,
  AuctionAnomalyGroupKey,
  AuctionAnomalyRow,
  AuctionAnomalySort,
  PremarketSummary,
} from '../api/types'
import Alert from '../components/Alert'
import Layout from '../components/Layout'
import LoadState from '../components/LoadState'
import Panel from '../components/Panel'
import PreMarketHeader from '../components/PreMarketHeader'
import SortTh from '../components/SortTh'
import StockLink from '../components/StockLink'
import TableCopyActions from '../components/TableCopyActions'
import { fmtAmount, fmtDateTime, fmtInt, fmtNum, fmtPct, toneOf } from '../lib/format'
import {
  QUALITY_LABEL,
  acceptanceRatio,
  coverageText,
  fmtPp,
  frameTone,
  openObservationText,
  prevStatusText,
  qualityTone,
  reasonText,
} from '../lib/premarketAuction'
import type { TableColumn } from '../lib/tableClipboard'

/**
 * 竞价承接（ZFJ-PREMARKET-AUCTION-MIGRATION-R1，2026-12-25）。
 *
 * 观察 09:25 竞价终值（0926 帧）与 09:31 开盘后观测（0931 帧）之间的承接关系。
 * 数据复用现有只读接口 `GET /api/auction/anomaly`（含逐券质量与帧证据）与
 * `GET /api/premarket/summary`（交易日 / 采集状态 / 更新时间）。
 *
 * 口径红线：
 * - 承接变化率 = (09:31 观测价 ÷ 09:25 竞价价 − 1) × 100%，仅在两时点质量均 VALID
 *   且价格有效时由前端计算并标明公式；不冒充数据库原始字段；
 * - 现有字段 `pct_change_after_auction` 是**百分点**（post_open_pct − auction_pct），
 *   与承接变化率分列展示，不混用昨收 / 开盘价；
 * - 缺 09:31 显示「开盘观测数据缺失」，9:31 未到显示「待观察」，不填 0、不沿用旧日；
 * - 项目没有经确认的「强承接 / 竞价转弱」阈值，本页只展示数值与质量，不给策略结论。
 */

const ROW_LIMIT = 300

const GROUP_ORDER: AuctionAnomalyGroupKey[] = [
  'prev_limit',
  'prev_broken',
  'prev_failed_relay',
  'all',
]

const GROUP_LABEL: Record<AuctionAnomalyGroupKey, string> = {
  prev_limit: '昨日涨停',
  prev_broken: '昨日炸板',
  prev_failed_relay: '昨日断板',
  all: '全部',
}

const STICKY_CODE_TH = '!text-left sticky left-0 z-[3] w-[88px] min-w-[88px] bg-ink-850'
const STICKY_CODE_TD = '!text-left sticky left-0 z-[1] w-[88px] min-w-[88px] bg-ink-900'
const STICKY_NAME_TH =
  '!text-left sticky left-[88px] z-[3] min-w-[112px] bg-ink-850 border-r border-line-soft'
const STICKY_NAME_TD =
  '!text-left sticky left-[88px] z-[1] min-w-[112px] bg-ink-900 border-r border-line-soft'

function nextSort(
  key: AuctionAnomalySort,
  current: AuctionAnomalySort,
  order: 'asc' | 'desc',
): { sort: AuctionAnomalySort; order: 'asc' | 'desc' } {
  if (key === current) return { sort: current, order: order === 'desc' ? 'asc' : 'desc' }
  return { sort: key, order: 'desc' }
}

function reasonList(row: AuctionAnomalyRow): string {
  return row.quality_reasons.map(reasonText).join('；')
}

/**
 * 09:31 观测价展示值：只有承接质量 VALID 且价格有效才展示；
 * 其余状态显示缺失 / 待观察文案（不展示未通过质量门的原始值）。
 */
function postOpenValue(row: AuctionAnomalyRow): string | null {
  if (row.post_open_quality_status !== 'VALID') return null
  if (row.post_open_price == null || !Number.isFinite(row.post_open_price)) return null
  return fmtNum(row.post_open_price, 2)
}

/** 承接变化率展示：两时点均 VALID 且价格有效才计算。 */
function acceptanceRatioValue(row: AuctionAnomalyRow): number | null {
  if (row.auction_quality_status !== 'VALID' || row.post_open_quality_status !== 'VALID') {
    return null
  }
  return acceptanceRatio(row.auction_price, row.post_open_price)
}

/** 承接变化率单元格文案（含缺失 / 待观察的真实状态，不写 0）。 */
function acceptanceText(row: AuctionAnomalyRow): string {
  if (row.auction_quality_status !== 'VALID') return '—'
  if (row.post_open_quality_status !== 'VALID') {
    return openObservationText(row.post_open_quality_status) ?? '开盘观测数据缺失'
  }
  const ratio = acceptanceRatioValue(row)
  return ratio == null ? '—' : fmtPct(ratio)
}

/** 09:31 观测价单元格文案。 */
function postOpenText(row: AuctionAnomalyRow): string {
  if (row.post_open_quality_status === 'VALID') {
    return postOpenValue(row) ?? '—'
  }
  return openObservationText(row.post_open_quality_status) ?? '开盘观测数据缺失'
}

function copyColumns(statusByCode: Map<string, string | null>): TableColumn<AuctionAnomalyRow>[] {
  return [
    { label: '代码', value: (row) => row.code },
    { label: '名称', value: (row) => row.name },
    {
      label: '昨日',
      value: (row) => prevStatusText(row.prev_limit_status, row.prev_board_height),
    },
    { label: '开盘状态', value: (row) => statusByCode.get(row.code) ?? null },
    { label: '09:25 竞价价/今开', value: (row) => row.auction_price },
    { label: '09:25 竞价涨幅', value: (row) => row.auction_pct },
    { label: '09:25 竞价金额', value: (row) => row.auction_amount },
    { label: '竞价额占比', value: (row) => row.auction_amount_ratio },
    {
      label: '09:31 观测价',
      value: (row) =>
        row.post_open_quality_status === 'VALID' ? row.post_open_price : null,
    },
    {
      label: '09:31 观测涨幅（%）',
      value: (row) =>
        row.post_open_quality_status === 'VALID' ? row.post_open_pct : null,
    },
    {
      label: '承接变化率（%）',
      value: (row) => acceptanceRatioValue(row),
    },
    { label: '9:25→9:31 涨幅变化（百分点）', value: (row) => row.pct_change_after_auction },
    {
      label: '竞价质量',
      value: (row) => QUALITY_LABEL[row.auction_quality_status] ?? row.auction_quality_status,
    },
    {
      label: '承接质量',
      value: (row) => QUALITY_LABEL[row.post_open_quality_status] ?? row.post_open_quality_status,
    },
  ]
}

export default function PremarketAuctionAcceptance() {
  const [date, setDate] = useState<string | null>(null)
  const [dates, setDates] = useState<string[]>([])
  const [group, setGroup] = useState<AuctionAnomalyGroupKey>('prev_limit')
  const [sort, setSort] = useState<AuctionAnomalySort>('auction_amount')
  const [order, setOrder] = useState<'asc' | 'desc'>('desc')
  const [data, setData] = useState<AuctionAnomaly | null>(null)
  const [meta, setMeta] = useState<PremarketSummary | null>(null)
  const [metaError, setMetaError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    api
      .dates()
      .then(setDates)
      .catch(() => setDates([]))
  }, [])

  useEffect(() => {
    let stale = false
    setLoading(true)
    setError(null)
    setData(null)
    api
      .auctionAnomaly({ date, group, sort, order, limit: ROW_LIMIT })
      .then((value) => {
        if (!stale) setData(value)
      })
      .catch((err: unknown) => {
        if (stale) return
        setData(null)
        setError(isNoDataError(err) ? null : (err as Error).message)
      })
      .finally(() => {
        if (!stale) setLoading(false)
      })
    return () => {
      stale = true
    }
  }, [date, group, sort, order, reloadKey])

  const resolvedDate = data?.trade_date ?? null
  useEffect(() => {
    if (!resolvedDate) {
      setMeta(null)
      setMetaError(null)
      return
    }
    let stale = false
    setMeta(null)
    setMetaError(null)
    api
      .premarketSummary(resolvedDate)
      .then((value) => {
        if (!stale) setMeta(value)
      })
      .catch((err: unknown) => {
        if (stale) return
        setMeta(null)
        setMetaError(isNoDataError(err) ? null : (err as Error).message)
      })
    return () => {
      stale = true
    }
  }, [resolvedDate, reloadKey])

  const onToggleSort = (key: string) => {
    const result = nextSort(key as AuctionAnomalySort, sort, order)
    setSort(result.sort)
    setOrder(result.order)
  }

  const selected = data?.groups.find((item) => item.group === group) ?? null
  // 旧盘前页「状态」列（竞价涨停/竞价跌停/高开/平开/低开）沿用现有摘要接口字段，
  // 按代码带回到承接榜（仅昨日涨停 / 炸板池覆盖；其余行显示「—」）。
  const openStatusByCode = new Map(
    (meta?.limit_up ?? []).map((item) => [item.code, item.status] as const),
  )
  const tradeDate = data?.trade_date ?? null
  const prevTradeDate = data?.prev_trade_date ?? meta?.prev_trade_date ?? null
  const qualityLabel = data
    ? QUALITY_LABEL[data.quality.status] ?? data.quality.status
    : loading
      ? '加载中…'
      : '—'
  const statusText = data
    ? meta && !meta.is_trade_day
      ? `非交易日 · ${qualityLabel}`
      : qualityLabel
    : loading
      ? '加载中…'
      : '—'
  const statusTone = data ? qualityTone(data.quality.status) : error ? 'text-danger' : 'text-fg'

  const toolbar = (
    <>
      <span className="num hidden text-[13px] text-fg-dim lg:inline">
        {loading
          ? '加载中…'
          : data
            ? `${data.trade_date} · 0926 竞价终值 ${data.quality.result_count} · 0931 开盘承接 ${data.quality.post_open_count}`
            : '—'}
      </span>
      <button
        type="button"
        onClick={() => setReloadKey((value) => value + 1)}
        className="border border-line px-2 py-[3px] text-[13px] text-fg-muted transition-colors hover:border-fg-dim hover:text-fg"
      >
        刷新
      </button>
      <select
        value={date ?? ''}
        onChange={(event) => setDate(event.target.value || null)}
        className="num border border-line bg-ink-900 px-2 py-[3px] text-[13px] text-fg outline-none focus:border-fg-dim"
        title="缺省 = 最新有竞价数据的交易日"
        aria-label="交易日期"
      >
        <option value="">最新</option>
        {[...dates].reverse().map((item) => (
          <option key={item} value={item}>
            {item}
          </option>
        ))}
      </select>
    </>
  )

  return (
    <Layout toolbar={toolbar}>
      <div className="space-y-4">
        {error && <Alert onClose={() => setError(null)}>{error}</Alert>}

        <PreMarketHeader
          title="竞价承接"
          description="观察 09:25 竞价终值与 09:31 开盘后观测之间的承接关系：昨日涨停 / 炸板 / 断板的 09:25 竞价价、涨幅、金额，以及 09:31 观测价、承接变化率和逐券数据质量。"
          tradeDate={tradeDate}
          prevTradeDate={prevTradeDate}
          dataStatus={statusText}
          statusTone={statusTone}
          note={meta?.note ?? null}
          metaError={metaError}
          disclaimer={`本页展示的是 ${tradeDate ?? '当前交易日'} 的盘后留存竞价快照：09:25 取 0926 帧竞价终值，09:31 取 0931 帧开盘后观测；盘后留存竞价快照不代表实时行情，页面不轮询、不请求任何外部行情。历史交易日会明确标注交易日期，不会把上一交易日的 09:31 价格当作今日。`}
          stats={[
            { label: '交易日期', value: tradeDate ?? '—' },
            { label: '上一交易日', value: prevTradeDate ?? '—' },
            {
              label: '日期质量',
              value: qualityLabel,
              tone: data ? qualityTone(data.quality.status) : statusTone,
              hint: data?.quality.reasons.length
                ? data.quality.reasons.map(reasonText).join(' · ')
                : undefined,
            },
            {
              label: '可比样本数',
              value: selected ? `${selected.total} 只` : '—',
              hint: `分类：${GROUP_LABEL[group]}`,
            },
            {
              label: '有效 09:25 竞价数',
              value: selected ? fmtInt(selected.auction_valid_count) : '—',
              hint: '竞价终值质量 VALID',
            },
            {
              label: '有效 09:31 观测数',
              value: selected ? fmtInt(selected.post_open_valid_count) : '—',
              hint: '开盘承接质量 VALID',
            },
            {
              label: '0926 覆盖率',
              value: data
                ? coverageText(
                    data.quality.auction_coverage_ratio,
                    data.quality.auction_coverage_status,
                  )
                : '—',
            },
            {
              label: '0931 覆盖率',
              value: data
                ? coverageText(
                    data.quality.post_open_coverage_ratio,
                    data.quality.post_open_coverage_status,
                  )
                : '—',
            },
            {
              label: '数据更新时间',
              value: fmtDateTime(meta?.auction_updated_at),
              hint: meta?.auction_updated_at ?? '接口未返回 updated_at',
            },
          ]}
        >
          {data && (
            <div className="space-y-2 border-t border-line-soft pt-2">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[12px]">
                <span className="text-fg-dim">日期级质量（只看帧与覆盖证据，不代表逐券字段全部有效）</span>
                <span className={`num font-semibold ${qualityTone(data.quality.status)}`}>
                  {qualityLabel}
                </span>
                <span className="num text-fg-dim">
                  快照 {data.quality.auction_count} · 0926 终值 {data.quality.result_count} · 0931 承接{' '}
                  {data.quality.post_open_count}
                </span>
                <span className="num text-fg-dim">
                  0926 覆盖{' '}
                  {coverageText(
                    data.quality.auction_coverage_ratio,
                    data.quality.auction_coverage_status,
                  )}
                  {' · '}
                  0931 覆盖{' '}
                  {coverageText(
                    data.quality.post_open_coverage_ratio,
                    data.quality.post_open_coverage_status,
                  )}
                </span>
                {data.quality.reasons.length > 0 && (
                  <span className="text-warn">
                    {data.quality.reasons.map(reasonText).join(' · ')}
                  </span>
                )}
                {(data.quality.warnings?.length ?? 0) > 0 && (
                  <span className="text-fg-muted" title="仅诊断提示，不降级日期质量">
                    {(data.quality.warnings ?? []).map(reasonText).join(' · ')}
                  </span>
                )}
              </div>
              {data.quality.frames.length > 0 && (
                <details className="text-[12px] text-fg-dim">
                  <summary className="cursor-pointer select-none text-fg-muted">
                    帧级采集质量（{data.quality.frames.length} 帧）
                  </summary>
                  <div className="mt-2 overflow-auto">
                    <table className="grid-table">
                      <thead>
                        <tr>
                          <th>计划帧</th>
                          <th>状态</th>
                          <th>源报价时间</th>
                          <th>采集开始时间</th>
                          <th>请求</th>
                          <th>有效</th>
                          <th>写入</th>
                          <th title="written + already_covered / eligible">覆盖</th>
                          <th className="!text-left">原因</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.quality.frames.map((frame) => (
                          <tr key={`${frame.scheduled_frame}-${frame.actual_started_at}`}>
                            <td className="num">{frame.scheduled_frame ?? '—'}</td>
                            <td className={`num ${frameTone(frame.status)}`}>
                              {frame.status ?? '—'}
                            </td>
                            <td className="num">{frame.source_quote_time ?? '—'}</td>
                            <td className="num">{frame.actual_started_at ?? '—'}</td>
                            <td className="num">{fmtInt(frame.requested_codes)}</td>
                            <td className="num">{fmtInt(frame.valid_codes)}</td>
                            <td className="num">{fmtInt(frame.written_codes)}</td>
                            <td className="num">
                              {coverageText(frame.coverage_ratio, frame.coverage_status)}
                            </td>
                            <td className="!text-left text-fg-muted">
                              {frame.noop
                                ? '重复请求（无更新）'
                                : frame.reason
                                  ? reasonText(frame.reason)
                                  : '—'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              )}
            </div>
          )}
        </PreMarketHeader>

        <Panel
          title="竞价承接榜单"
          meta={
            <span className="num">
              {selected
                ? `总 ${selected.total} · 竞价有效 ${selected.auction_valid_count} · 承接有效 ${selected.post_open_valid_count} · 全完整 ${selected.fully_valid_count}`
                : '—'}
              {!loading && !error && data && data.rows.length > 0 && (
                <TableCopyActions
                  rows={data.rows}
                  columns={copyColumns(openStatusByCode)}
                  className="ml-3"
                />
              )}
            </span>
          }
          delay={60}
        >
          <div className="flex flex-wrap items-center gap-1.5 border-b border-line-soft px-3 py-2">
            {GROUP_ORDER.map((key) => {
              const summary = data?.groups.find((item) => item.group === key)
              const active = key === group
              return (
                <button
                  key={key}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setGroup(key)}
                  className={[
                    'border px-2.5 py-[3px] text-[13px] transition-colors',
                    active
                      ? 'border-accent/60 text-accent'
                      : 'border-line text-fg-muted hover:text-fg',
                  ].join(' ')}
                  title={
                    summary?.quality_reasons.length
                      ? summary.quality_reasons.map(reasonText).join('；')
                      : undefined
                  }
                >
                  {GROUP_LABEL[key]}
                  <span className="num ml-1.5 text-fg-dim">
                    {summary
                      ? `总 ${summary.total} · 竞价 ${summary.auction_valid_count} · 承接 ${summary.post_open_valid_count}`
                      : '—'}
                  </span>
                </button>
              )
            })}
            <span className="ml-auto text-[12px] text-fg-dim">
              {selected?.quality_reasons.length
                ? selected.quality_reasons.map(reasonText).join(' · ')
                : '分类样本与有效数据数来自本地竞价库'}
            </span>
          </div>

          {loading ? (
            <LoadState loading className="px-4 py-10" />
          ) : error ? (
            <LoadState error={error} className="px-4 py-10" />
          ) : !data || data.rows.length === 0 ? (
            <div className="px-4 py-10 text-center text-[14px] text-fg-dim">
              {selected?.total ? '该分类有样本，但当日没有可用竞价报价。' : '该分类暂无可信样本。'}
              {selected?.quality_reasons.length ? (
                <div className="mt-1 text-[12px]">
                  {selected.quality_reasons.map(reasonText).join(' · ')}
                </div>
              ) : null}
            </div>
          ) : (
            <div className="max-h-[620px] overflow-auto">
              <table className="grid-table">
                <thead>
                  <tr>
                    <th className={STICKY_CODE_TH}>代码</th>
                    <th className={STICKY_NAME_TH}>名称</th>
                    <th className="!text-left" title="昨日连板 / 炸板 / 断板属性">
                      昨日
                    </th>
                    <th
                      className="!text-left"
                      title="来自现有 GET /api/premarket/summary 的 limit_up[].status（竞价涨停 / 竞价跌停 / 高开 / 平开 / 低开；仅昨日涨停 / 炸板票有值）"
                    >
                      开盘状态
                    </th>
                    <th title="0926 竞价终值。A 股开盘价 = 集合竞价成交价，与 09:25 竞价价恒等（现有数据契约）">
                      09:25 竞价价 / 今开
                    </th>
                    <SortTh
                      sortKey="auction_pct"
                      activeKey={sort}
                      dir={order}
                      onToggle={onToggleSort}
                      title="0926 竞价终值 ÷ 昨收 − 1"
                    >
                      09:25 竞价涨幅
                    </SortTh>
                    <SortTh
                      sortKey="auction_amount"
                      activeKey={sort}
                      dir={order}
                      onToggle={onToggleSort}
                      title="0926 帧累计成交额（元）"
                    >
                      09:25 竞价金额
                    </SortTh>
                    <th title="竞价金额 ÷ 昨日全天成交额（%）">竞价额占比</th>
                    <th title="0931 帧开盘后观测价；仅在承接质量 VALID 时展示">
                      09:31 观测价
                    </th>
                    <th
                      className="max-xl:hidden"
                      title="9:31 现价 ÷ 昨收 − 1（%，现有字段 post_open_pct，即旧盘前页「开盘后」列同口径）"
                    >
                      09:31 观测涨幅
                    </th>
                    <th title="承接变化率 =（09:31 观测价 ÷ 09:25 竞价价 − 1）× 100%；仅在两时点质量均为 VALID 时计算">
                      承接变化率
                    </th>
                    <SortTh
                      sortKey="post_open_change"
                      activeKey={sort}
                      dir={order}
                      onToggle={onToggleSort}
                      title="现有字段 pct_change_after_auction = post_open_pct − auction_pct（百分点）"
                    >
                      9:25→9:31 涨幅变化（百分点）
                    </SortTh>
                    <th className="!text-left">质量（竞价 / 承接）</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((row) => {
                    const ratio = acceptanceRatioValue(row)
                    const ratioMissing = row.auction_quality_status === 'VALID' && row.post_open_quality_status !== 'VALID'
                    const postMissing = row.post_open_quality_status !== 'VALID'
                    return (
                      <tr key={row.code}>
                        <td className={STICKY_CODE_TD}>
                          <StockLink code={row.code} className="num text-fg-muted">
                            {row.code}
                          </StockLink>
                        </td>
                        <td className={STICKY_NAME_TD}>
                          <StockLink code={row.code} title={row.industry ?? undefined}>
                            {row.name ?? row.code}
                          </StockLink>
                        </td>
                        <td className="!text-left">
                          {prevStatusText(row.prev_limit_status, row.prev_board_height)}
                        </td>
                        <td className="!text-left text-fg-muted">
                          {openStatusByCode.get(row.code) ?? '—'}
                        </td>
                        <td className="num" title={row.quality_reasons.length ? reasonList(row) : undefined}>
                          {row.auction_price != null ? fmtNum(row.auction_price, 2) : '—'}
                        </td>
                        <td className={`num ${toneOf(row.auction_pct)}`}>
                          {fmtPct(row.auction_pct)}
                        </td>
                        <td className="num">{fmtAmount(row.auction_amount)}</td>
                        <td className="num">{fmtNum(row.auction_amount_ratio, 2, '%')}</td>
                        <td
                          className={`num ${postMissing ? 'text-[12px] text-fg-muted' : ''}`}
                          title={
                            row.quality_reasons.length
                              ? reasonList(row)
                              : row.post_open_quality_status === 'VALID'
                                ? '0931 帧开盘后观测价'
                                : undefined
                          }
                        >
                          {postOpenText(row)}
                        </td>
                        <td className={`num max-xl:hidden ${toneOf(row.post_open_pct)}`}>
                          {fmtPct(row.post_open_pct)}
                        </td>
                        <td
                          className={`num ${ratio != null ? toneOf(ratio) : 'text-[12px] text-fg-muted'}`}
                          title={
                            ratioMissing
                              ? reasonList(row) || '09:31 开盘观测数据缺失，无法计算'
                              : ratio != null
                                ? '（09:31 观测价 ÷ 09:25 竞价价 − 1）× 100%'
                                : row.auction_quality_status !== 'VALID'
                                  ? '09:25 竞价质量非有效，无法计算'
                                  : undefined
                          }
                        >
                          {acceptanceText(row)}
                        </td>
                        <td className={`num ${toneOf(row.pct_change_after_auction)}`}>
                          {fmtPp(row.pct_change_after_auction)}
                        </td>
                        <td className="!text-left">
                          <div
                            className="flex flex-col gap-0.5 text-[12px]"
                            title={row.quality_reasons.length ? reasonList(row) : undefined}
                          >
                            <span className={qualityTone(row.auction_quality_status)}>
                              竞价{' '}
                              {QUALITY_LABEL[row.auction_quality_status] ??
                                row.auction_quality_status}
                            </span>
                            <span className={qualityTone(row.post_open_quality_status)}>
                              承接{' '}
                              {QUALITY_LABEL[row.post_open_quality_status] ??
                                row.post_open_quality_status}
                            </span>
                          </div>
                          {row.quality_reasons.length > 0 && (
                            <span className="mt-0.5 block text-[11px] text-fg-dim">
                              {row.quality_reasons.slice(0, 3).map(reasonText).join(' · ')}
                            </span>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <p className="px-1 text-[12px] leading-relaxed text-fg-dim">
          数据来源：本地竞价库（腾讯批量行情，交易日 9:26 竞价终值帧 + 9:31 开盘后帧）；
          本页全部数据来自现有 <span className="num">GET /api/auction/anomaly</span> 与{' '}
          <span className="num">GET /api/premarket/summary</span>，数据时间以 0926 / 0931 帧的源报价时间与日期级质量为准。
          「09:25 竞价价」取 0926 帧竞价终值；A 股开盘价 = 集合竞价成交价，所以今开与 09:25 竞价价恒等。
          「09:31 观测价」取 0931 帧开盘后价格，仅在承接质量为帧级完整（VALID）时展示；
          「09:31 观测涨幅」= 9:31 现价 ÷ 昨收 − 1（%，现有字段 post_open_pct，与旧盘前页「开盘后」列同一口径）。
          「开盘状态」来自现有盘前摘要接口的昨日涨停 / 炸板状态（竞价涨停 / 竞价跌停 / 高开 / 平开 / 低开，沿用既有口径），其余行显示「—」。
          「承接变化率」为前端展示派生值：<span className="text-fg">(09:31 观测价 ÷ 09:25 竞价价 − 1) × 100%</span>，
          仅在竞价与承接两时点质量均为 VALID 且价格均有效时计算；任一缺失 / 非有效时显示「开盘观测数据缺失」或「—」，绝不填 0 或用旧日价格。
          「9:25→9:31 涨幅变化（百分点）」直接来自现有字段{' '}
          <span className="num">pct_change_after_auction = post_open_pct − auction_pct</span>，单位是百分点，不是承接变化率。
          项目没有经确认的「强承接 / 竞价转弱 / 开盘回落」阈值，本页只展示数值与质量状态，不给出策略性结论。
        </p>
      </div>
    </Layout>
  )
}
