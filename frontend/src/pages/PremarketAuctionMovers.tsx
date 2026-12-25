import { useEffect, useState, useCallback } from 'react'
import type { ReactNode } from 'react'
import { api, isNoDataError } from '../api/client'
import type { AuctionList, AuctionRow, AuctionSort, PremarketSummary } from '../api/types'
import Alert from '../components/Alert'
import Layout from '../components/Layout'
import LoadState from '../components/LoadState'
import Panel from '../components/Panel'
import PreMarketHeader from '../components/PreMarketHeader'
import SortTh from '../components/SortTh'
import StockLink from '../components/StockLink'
import TableCopyActions from '../components/TableCopyActions'
import { fmtAmount, fmtDateTime, fmtNum, fmtPct, toneOf } from '../lib/format'
import { effectiveCoverage } from '../lib/premarketAuction'
import type { TableColumn } from '../lib/tableClipboard'

/**
 * 竞价异动（ZFJ-PREMARKET-AUCTION-MIGRATION-R1，2026-12-25）。
 *
 * 替换原「盘前」页的主入口。数据全部复用现有只读接口：
 * - `GET /api/auction`：竞价快照 + 现有派生字段（竞价量比 / 换手 / 封成比 / 撤单率 / 委差…）
 * - `GET /api/premarket/summary`：交易日期 / 上一交易日 / 采集状态 / 更新时间 / 有效样本计数
 * 不新增后端字段、不改口径、不轮询、不请求外部行情；缺值一律显示「—」，不补 0。
 */

const ROW_LIMIT = 300

// 筛选档位与现有竞价强度页保持同一套下限（不含任何新阈值）。
const PCT_STEPS = [3, 5, 7, 9]
const AMOUNT_STEPS = [0.5, 1, 2]
const RATIO_STEPS = [2, 3]
const BOARDS_STEPS = [1, 2, 3]

/** 封成比强弱配色：沿用现有竞价强度页口径（≥3% 超强、≥1% 较强）。 */
function sealTone(value: number | null): string {
  if (value == null) return 'text-fg-muted'
  if (value >= 3) return 'text-up font-semibold'
  return value >= 1 ? 'text-up' : 'text-fg-muted'
}

/** 竞价额占比配色：沿用现有竞价强度页口径（≥10% 超强、≥5% 明显放量）。 */
function amountRatioTone(value: number | null): string {
  if (value == null) return 'text-fg-muted'
  if (value >= 10) return 'text-up font-semibold'
  return value >= 5 ? 'text-up' : 'text-fg-muted'
}

/** 波动率：≤1% 说明竞价全程几乎没动、一致性强（沿用现有口径）。 */
function amplitudeTone(value: number | null): string {
  if (value == null) return 'text-fg-muted'
  return value <= 1 ? 'text-accent' : 'text-fg-muted'
}

interface Column {
  key: string
  label: string
  align?: 'left' | 'right'
  narrowHidden?: boolean
  sticky?: 'code' | 'name'
  sortKey?: AuctionSort
  title?: string
  render: (row: AuctionRow) => ReactNode
}

function buildColumns(): Column[] {
  return [
    {
      key: 'code',
      label: '代码',
      align: 'left',
      sticky: 'code',
      render: (r) => (
        <StockLink code={r.code} className="num text-fg-muted">
          {r.code}
        </StockLink>
      ),
    },
    {
      key: 'name',
      label: '名称',
      align: 'left',
      sticky: 'name',
      render: (r) => <StockLink code={r.code}>{r.name ?? r.code}</StockLink>,
    },
    {
      key: 'prev',
      label: '昨日',
      sortKey: 'prev_boards',
      title: '昨日连板 / 炸板属性（涨停池与炸板池互斥）',
      render: (r) => (
        <span
          className={`num ${r.consecutive ? 'font-semibold text-up' : 'text-fg-muted'}`}
          title={r.prev_turnover != null ? `昨日全天换手 ${r.prev_turnover.toFixed(2)}%` : undefined}
        >
          {r.consecutive ? `${r.consecutive}板` : r.prev_broken ? '炸板' : '—'}
        </span>
      ),
    },
    {
      key: 'pct',
      label: '竞价涨幅',
      sortKey: 'pct',
      title: '0926 竞价终值 ÷ 昨收 − 1',
      render: (r) => <span className={`num ${toneOf(r.pct_chg)}`}>{fmtPct(r.pct_chg)}</span>,
    },
    {
      key: 'amount',
      label: '竞价成交额',
      sortKey: 'amount',
      title: '0926 帧累计成交额（元）',
      render: (r) => <span className="num">{fmtAmount(r.amount)}</span>,
    },
    {
      key: 'auction_ratio',
      label: '竞价量比',
      sortKey: 'auction_ratio',
      title: '当日竞价量 ÷ 前 5 个交易日竞价量均值；历史不足 3 天为空',
      render: (r) => <span className="num text-fg-muted">{fmtNum(r.auction_ratio, 2)}</span>,
    },
    {
      key: 'turnover',
      label: '换手率',
      sortKey: 'turnover',
      title: '竞价换手率（%）；悬停看真实换手（分母为自由流通股）',
      render: (r) => (
        <span
          className="num"
          title={
            r.free_turnover != null
              ? `竞价换手率 ${fmtNum(r.turnover, 2, '%')} · 真实换手（自由流通股）${fmtNum(r.free_turnover, 2, '%')}`
              : '竞价换手率'
          }
        >
          {fmtNum(r.turnover, 2, '%')}
        </span>
      ),
    },
    {
      key: 'free_turnover',
      label: '真实换手',
      sortKey: 'free_turnover',
      narrowHidden: true,
      title: '竞价量 ÷ 自由流通股（%）',
      render: (r) => <span className="num text-fg-muted">{fmtNum(r.free_turnover, 2, '%')}</span>,
    },
    {
      key: 'amount_ratio',
      label: '竞价额占比',
      sortKey: 'amount_ratio',
      narrowHidden: true,
      title: '竞价成交额 ÷ 昨日全天成交额（≥5% 明显放量、≥10% 超强；沿用现有竞价强度页口径）',
      render: (r) => (
        <span className={`num ${amountRatioTone(r.amount_ratio)}`}>
          {fmtNum(r.amount_ratio, 2, '%')}
        </span>
      ),
    },
    {
      key: 'seal_ratio',
      label: '封成比',
      sortKey: 'seal_ratio',
      title: '涨停价上的封单额 ÷ 自由流通市值（≥1% 较强、≥3% 超强；只在竞价封涨停时有值）',
      render: (r) => (
        <span className={`num ${sealTone(r.seal_ratio)}`}>{fmtNum(r.seal_ratio, 2, '%')}</span>
      ),
    },
    {
      key: 'cancel_rate',
      label: '撤单率',
      sortKey: 'cancel_rate',
      title: '(9:20 涨停/跌停价挂单量 − 9:21 的) ÷ 9:20 的；负值 = 挂单还在增加',
      render: (r) => <span className="num text-fg-muted">{fmtNum(r.cancel_rate, 1, '%')}</span>,
    },
    {
      key: 'committee_diff',
      label: '委差',
      sortKey: 'committee_diff',
      title: '委买总量 − 委卖总量（未匹配量差，单位：手；源为空时显示 —）',
      render: (r) => (
        <span className="num text-fg-muted">
          {r.committee_diff != null ? fmtNum(r.committee_diff / 100, 0, '手') : '—'}
        </span>
      ),
    },
    {
      key: 'amplitude',
      label: '波动率',
      sortKey: 'amplitude',
      narrowHidden: true,
      title: '9:15–9:26 竞价最高价与最低价之差 ÷ 昨收（≤1% 说明几乎没动）',
      render: (r) => (
        <span className={`num ${amplitudeTone(r.amplitude)}`}>
          {fmtNum(r.amplitude, 2, '%')}
        </span>
      ),
    },
    {
      key: 'price',
      label: '竞价价',
      sortKey: 'price',
      render: (r) => <span className="num">{fmtNum(r.price, 2)}</span>,
    },
    {
      key: 'pre_close',
      label: '昨收',
      narrowHidden: true,
      render: (r) => <span className="num text-fg-muted">{fmtNum(r.pre_close, 2)}</span>,
    },
    {
      key: 'free_float_ratio',
      label: '自由流通盘',
      sortKey: 'free_float_ratio',
      narrowHidden: true,
      title: '自由流通市值 ÷ 总市值（越低越容易被资金控盘）',
      render: (r) => (
        <span className="num text-fg-muted">{fmtNum(r.free_float_ratio, 1, '%')}</span>
      ),
    },
  ]
}

const COLUMNS = buildColumns()

function classNameOf(column: Column, body: boolean): string {
  const parts: string[] = []
  if (column.align === 'left' || column.sticky) parts.push('!text-left')
  if (column.narrowHidden) parts.push('max-xl:hidden')
  if (column.sticky === 'code') {
    parts.push(
      'sticky left-0 w-[88px] min-w-[88px]',
      body ? 'z-[1] bg-ink-900' : 'z-[3] bg-ink-850',
    )
  }
  if (column.sticky === 'name') {
    parts.push(
      'sticky left-[88px] min-w-[112px] border-r border-line-soft',
      body ? 'z-[1] bg-ink-900' : 'z-[3] bg-ink-850',
    )
  }
  return parts.join(' ')
}

function prevLabel(row: AuctionRow): string | null {
  if (row.consecutive) return `${row.consecutive}板`
  return row.prev_broken ? '炸板' : null
}

const COPY_COLUMNS: TableColumn<AuctionRow>[] = [
  { label: '代码', value: (row) => row.code },
  { label: '名称', value: (row) => row.name },
  { label: '昨日', value: (row) => prevLabel(row) },
  { label: '竞价涨幅', value: (row) => row.pct_chg },
  { label: '竞价成交额', value: (row) => row.amount },
  { label: '竞价量比', value: (row) => row.auction_ratio },
  { label: '换手率', value: (row) => row.turnover },
  { label: '真实换手', value: (row) => row.free_turnover },
  { label: '竞价额占比', value: (row) => row.amount_ratio },
  { label: '封成比', value: (row) => row.seal_ratio },
  { label: '撤单率', value: (row) => row.cancel_rate },
  { label: '委差（股）', value: (row) => row.committee_diff },
  { label: '波动率', value: (row) => row.amplitude },
  { label: '竞价价', value: (row) => row.price },
  { label: '昨收', value: (row) => row.pre_close },
  { label: '自由流通盘', value: (row) => row.free_float_ratio },
]

function Chip({
  active,
  onClick,
  children,
}: {
  active: boolean
  onClick: () => void
  children: ReactNode
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={[
        'border px-2 py-[2px] text-[12px] transition-colors',
        active ? 'border-accent/60 text-accent' : 'border-line text-fg-muted hover:text-fg',
      ].join(' ')}
    >
      {children}
    </button>
  )
}

function FilterRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-center gap-1.5">
      <span className="text-[12px] text-fg-dim">{label}</span>
      {children}
    </div>
  )
}

const SORT_FIRST: Record<string, 'asc' | 'desc'> = {}
for (const column of COLUMNS) {
  if (column.sortKey) SORT_FIRST[column.sortKey] = 'desc'
}

export default function PremarketAuctionMovers() {
  const [date, setDate] = useState<string | null>(null)
  const [dates, setDates] = useState<string[]>([])
  const [data, setData] = useState<AuctionList | null>(null)
  const [meta, setMeta] = useState<PremarketSummary | null>(null)
  const [metaError, setMetaError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  const [sort, setSort] = useState<AuctionSort>('amount')
  const [order, setOrder] = useState<'asc' | 'desc'>('desc')
  const [minPct, setMinPct] = useState<number | null>(null)
  const [minAmount, setMinAmount] = useState<number | null>(null)
  const [minRatio, setMinRatio] = useState<number | null>(null)
  const [minBoards, setMinBoards] = useState<number | null>(null)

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
      .auctionList({
        date,
        sort,
        order,
        minPct: minPct ?? undefined,
        minAmount: minAmount != null ? minAmount * 1e8 : undefined,
        minRatio: minRatio ?? undefined,
        minBoards: minBoards ?? undefined,
        limit: ROW_LIMIT,
      })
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
  }, [date, sort, order, minPct, minAmount, minRatio, minBoards, reloadKey])

  // 摘要接口必须跟随主表实际交易日（缺省时后端按「今天」返回，可能与竞价快照日不同）。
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

  const onToggleSort = useCallback(
    (key: string) => {
      if (key === sort) {
        setOrder((current) => (current === 'desc' ? 'asc' : 'desc'))
        return
      }
      setSort(key as AuctionSort)
      setOrder(SORT_FIRST[key] ?? 'desc')
    },
    [sort],
  )

  const reset = () => {
    setMinPct(null)
    setMinAmount(null)
    setMinRatio(null)
    setMinBoards(null)
  }

  const tradeDate = data?.trade_date ?? null
  const prevTradeDate = meta?.prev_trade_date ?? data?.summary?.prev_trade_date ?? null
  const coverage = meta
    ? effectiveCoverage(meta.auction_result_count, meta.auction_count)
    : null
  const statusText = loading
    ? '加载中…'
    : meta
      ? !meta.is_trade_day
        ? '非交易日'
        : meta.auction_available
          ? '竞价数据已采到'
          : '竞价数据未采到'
      : data
        ? `${data.trade_date} · ${data.total} 只有竞价数据`
        : '—'
  const statusTone =
    meta && !meta.is_trade_day
      ? 'text-fg-muted'
      : meta && !meta.auction_available
        ? 'text-warn'
        : error
          ? 'text-danger'
          : 'text-fg'

  const toolbar = (
    <>
      <span className="num hidden text-[13px] text-fg-dim lg:inline">
        {loading
          ? '加载中…'
          : data
            ? `${data.trade_date} · 显示 ${data.shown} / 当日 ${data.total} 只`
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
          title="竞价异动"
          description="集合竞价阶段的异常强弱与候选排序：竞价涨幅、成交额、竞价量比、换手、封成比、撤单率、委差与昨日连板 / 炸板属性，按现有只读接口字段展示并支持服务端排序与筛选。"
          tradeDate={tradeDate}
          prevTradeDate={prevTradeDate}
          dataStatus={statusText}
          statusTone={statusTone}
          note={meta?.note ?? null}
          metaError={metaError}
          disclaimer={`本页展示的是 ${tradeDate ?? '当前交易日'} 的盘后留存竞价快照（交易日 9:15–9:26 逐分钟采样、9:31 补采开盘后帧），不是实时盘口；页面不轮询、不请求任何外部行情，缺值一律显示「—」。`}
          stats={[
            { label: '交易日期', value: tradeDate ?? '—' },
            { label: '上一交易日', value: prevTradeDate ?? '—' },
            { label: '数据状态', value: statusText, tone: statusTone },
            {
              label: '有效样本数',
              value: meta ? `${meta.auction_result_count} / ${meta.auction_count} 只` : '—',
              hint: '有效竞价价只数 / 快照行数',
            },
            {
              label: '数据覆盖率',
              value: coverage != null ? `${coverage.toFixed(1)}%` : '—',
              hint: '有效竞价价 ÷ 快照行数（前端按接口计数计算）',
            },
            {
              label: '最后更新时间',
              value: fmtDateTime(meta?.auction_updated_at),
              hint: meta?.auction_updated_at ?? '接口未返回 updated_at',
            },
          ]}
        />

        <Panel
          title="竞价异动榜单"
          meta={
            <span className="num">
              {data ? `显示 ${data.shown} / 当日 ${data.total} 只` : '—'}
              {!loading && !error && data && data.rows.length > 0 && (
                <TableCopyActions rows={data.rows} columns={COPY_COLUMNS} className="ml-3" />
              )}
            </span>
          }
          delay={60}
        >
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line-soft px-3 py-2.5">
            <FilterRow label="竞价涨幅">
              {PCT_STEPS.map((step) => (
                <Chip
                  key={step}
                  active={minPct === step}
                  onClick={() => setMinPct(minPct === step ? null : step)}
                >
                  ≥{step}%
                </Chip>
              ))}
            </FilterRow>
            <FilterRow label="竞价金额">
              {AMOUNT_STEPS.map((step) => (
                <Chip
                  key={step}
                  active={minAmount === step}
                  onClick={() => setMinAmount(minAmount === step ? null : step)}
                >
                  ≥{step}亿
                </Chip>
              ))}
            </FilterRow>
            <FilterRow label="竞价量比">
              {RATIO_STEPS.map((step) => (
                <Chip
                  key={step}
                  active={minRatio === step}
                  onClick={() => setMinRatio(minRatio === step ? null : step)}
                >
                  ≥{step}
                </Chip>
              ))}
            </FilterRow>
            <FilterRow label="昨日连板">
              {BOARDS_STEPS.map((step) => (
                <Chip
                  key={step}
                  active={minBoards === step}
                  onClick={() => setMinBoards(minBoards === step ? null : step)}
                >
                  ≥{step}板
                </Chip>
              ))}
            </FilterRow>
            <button
              type="button"
              onClick={reset}
              className="ml-auto border border-line px-2 py-[2px] text-[12px] text-fg-dim transition-colors hover:text-fg"
            >
              重置
            </button>
          </div>

          {loading ? (
            <LoadState loading className="px-4 py-10" />
          ) : error ? (
            <LoadState error={error} className="px-4 py-10" />
          ) : !data || data.total === 0 ? (
            <LoadState
              emptyText="当日还没有竞价数据 —— 采样任务在交易日 9:15–9:26 自动跑，跑过之后这里才有数据。"
              className="px-4 py-10"
            />
          ) : data.shown === 0 ? (
            <LoadState
              emptyText="没有符合条件的票，放宽上面的筛选试试。"
              className="px-4 py-10"
            />
          ) : (
            <div className="max-h-[620px] overflow-auto">
              <table className="grid-table">
                <thead>
                  <tr>
                    {COLUMNS.map((column) => (
                      <SortTh
                        key={column.key}
                        align={column.align}
                        className={classNameOf(column, false)}
                        sortKey={column.sortKey}
                        activeKey={column.sortKey ? sort : null}
                        dir={order}
                        onToggle={column.sortKey ? onToggleSort : undefined}
                        title={column.title}
                      >
                        {column.label}
                      </SortTh>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((row) => (
                    <tr key={row.code}>
                      {COLUMNS.map((column) => (
                        <td key={column.key} className={classNameOf(column, true) || undefined}>
                          {column.render(row)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <p className="px-1 text-[12px] leading-relaxed text-fg-dim">
          数据来源：腾讯批量行情，交易日 9:15–9:26 逐分钟采样（零 iFinD 配额），9:31 补采开盘后帧；
          本页全部字段来自现有 <span className="num">GET /api/auction</span> 与{' '}
          <span className="num">GET /api/premarket/summary</span>，未新增后端字段或算法。
          「竞价量比」= 当日竞价量 ÷ 前 5 个交易日竞价量均值（历史不足 3 天为空）；
          「竞价额占比」= 竞价成交额 ÷ 昨日全天成交额（≥5% 标红、≥10% 加粗，沿用现有竞价强度页口径）；
          「封成比」= 涨停价上的封单额 ÷ 自由流通市值（≥1% 标红、≥3% 加粗，只在竞价封涨停时有值）；
          「撤单率」= (9:20 涨停/跌停价挂单量 − 9:21 的) ÷ 9:20 的，负值 = 挂单还在增加；
          「委差」= 委买总量 − 委卖总量（未匹配量差，库内单位股、页面换算为手）；
          「昨日」= 上一交易日涨停池 / 炸板池属性（涨停池与炸板池互斥）。
          缺失字段（如源未给出的封成比 / 撤单率 / 委差 / 竞价量比）显示「—」，不补 0、不参与错误排序；
          排序由服务端按现有契约执行，空值恒排最后。
        </p>
      </div>
    </Layout>
  )
}
