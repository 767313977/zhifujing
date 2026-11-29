import { useCallback, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { LimitStock, PoolType } from '../api/types'
import { copyText } from '../lib/clipboard'
import { fmtAmount, fmtInt, fmtNum, fmtPct, fmtSealTime, toneOf } from '../lib/format'
import { buildStockCodeClipboardText } from '../lib/limitCodes'
import { useSort } from '../lib/sort'
import type { SortSpecs, SortValue } from '../lib/sort'
import { rememberStockList } from '../lib/stockNav'
import Panel from './Panel'
import QuickResearch from './QuickResearch'
import SortTh from './SortTh'

interface LimitTableProps {
  type: PoolType
  stocks: LimitStock[]
  delay?: number
  /** 首屏取数期间为真。不加这个的话，空列表会被显示成「当日无数据」 */
  loading?: boolean
  /**
   * 表格上方插一条（如按行业筛选的标签条）。只有涨停复盘页的涨停明细用。
   * ⚠️ **空结果时也要渲染它** —— 否则筛到 0 只时标签条一起消失，用户没法从这里清除筛选。
   * 调用方在「当日真的没有涨停」时应当不传（那时给不出任何选项）。
   */
  header?: ReactNode
  /** 空态文案。默认「当日无数据」；被筛选筛空时调用方应换成「没有符合条件的票」 */
  emptyText?: string
  /** 是否播浮现动画（默认开）。Tab 内复用的表传 false，避免每次切换重播（复查 P2-7） */
  animate?: boolean
  /** 当前数据日：传给「快速研究」侧栏做缓存键 */
  asOfDate?: string | null
}

interface Column {
  key: string
  label: string
  /** 默认右对齐（数值列）；文字列显式左对齐 */
  align?: 'left' | 'right'
  /**
   * 窄屏（`< xl` = 1280）隐藏这一列。**表头与单元格必须读同一个字段**，
   * 只藏一边会让整列错位（两边都走下面 `narrowClass`）。
   */
  narrowHidden?: boolean
  render: (stock: LimitStock) => ReactNode
  /**
   * 取这一列的排序值。不给 = 这列没有可比值、表头不可点。
   *
   * 直接复用列的 `key` 当排序字段名，不再另起一套 key ——
   * 两套名字最容易出现「点 A 列排的是 B 列」。
   */
  sortValue?: (stock: LimitStock) => SortValue
}

/** `th` 与 `td` 共用的窄屏隐藏类。**不要再在两处各写一遍字符串**，写歪一处就错位。 */
const narrowClass = (column: Column) => (column.narrowHidden ? 'max-xl:hidden' : '')

const TITLES: Record<PoolType, string> = {
  up: '涨停明细',
  down: '跌停明细',
  broken: '炸板明细',
}

/**
 * 三池的列不完全一样（跌停池是「封单资金/连续跌停/末封」，炸板池没有封板资金），
 * 这里按类型装配列，而不是硬套同一套表头。
 *
 * `hasBoard` / `hasReason` 由调用方**按数据判**：开盘啦板块来自涨停天梯、涨停原因
 * 来自同花顺涨停池，两者都只覆盖涨停股，跌停 / 炸板池拿不到，那种情况下不给这两列
 * （留一整列「—」只是噪音）。
 *
 * ### 窄屏（`< xl` = 1280）为什么要收起「行业」与「开盘啦板块」
 *
 * 涨停池是 14 列，2026-09-25 实测：1280 视口下容器 1218px、表宽 1176px，刚好放下；
 * 但 1024 下容器只有 **962px**，要放下得再省 214px —— 实测把单元格左右内边距
 * 压到 0 都还差 14px，**不删列无解**。
 *
 * 于是窄屏做两件事：① 隐藏「行业」与「开盘啦板块」；② 在 index.css 里把
 * 单元格左右内边距 10px→6px（只作用于 `< xl`）。两项合计表宽降到约 906px，
 * 1024 下留 56px 余量。收起的这两列都是「公司/板块做什么」，与保留下来的
 * 「涨停原因」功能重叠 —— 窄屏优先保住数字列与「为什么涨」。
 *
 * 为什么用 `max-xl:hidden` 而不是在这里按视口裁列：列宽由 CSS 决定，JS 拿不到，
 * 按视口裁列要么加 resize 监听、要么首屏闪一下。CSS 断点也和顶栏导航的做法一致。
 */
function buildColumns(
  type: PoolType,
  {
    hasBoard = false,
    hasReason = false,
    asOfDate = null,
  }: {
    hasBoard?: boolean
    hasReason?: boolean
    asOfDate?: string | null
  } = {},
): Column[] {
  const columns: Column[] = [
    {
      key: 'code',
      label: '代码',
      align: 'left',
      // 代码和名称都是跳个股页（看日 K）的入口。为什么不把整行做成链接：
      // 行上已经有 onClick（记列表、供个股页 ← → 翻），再让 tr 也导航就会
      // 和 Link 各推一次历史 —— 退回来要按两下。Patterns 页记过这个坑。
      render: (s) => (
        <Link
          to={`/stock/${encodeURIComponent(s.code)}`}
          className="num text-fg-muted transition-colors hover:text-accent"
        >
          {s.code}
        </Link>
      ),
      sortValue: (s) => s.code,
    },
    {
      key: 'name',
      label: '名称',
      align: 'left',
      // 名称下面曾经挂过一层「题材标签」。开盘啦板块单开成列之后就撤了 ——
      // `stock_concept` 里每只票恰好一个板块，标签和那一列是同一个词，
      // 摆两遍只是重复（撤掉时的实测见设计文档 8.36.1）。
      render: (s) => (
        <span className="inline-flex items-baseline">
          <Link
            to={`/stock/${encodeURIComponent(s.code)}`}
            className="text-fg transition-colors hover:text-accent"
          >
            {s.name ?? '—'}
          </Link>
          <QuickResearch code={s.code} asOfDate={asOfDate} />
          <QuickResearch code={s.code} asOfDate={asOfDate} tab="evidence" label="据" />
        </span>
      ),
      sortValue: (s) => s.name,
    },
    {
      key: 'industry',
      label: '行业',
      align: 'left',
      narrowHidden: true,
      render: (s) => <span className="text-[13px] text-fg-dim">{s.industry ?? '—'}</span>,
      sortValue: (s) => s.industry,
    },
    /* 「开盘啦板块」与「行业」并存而不是替换：后者是 iFinD 的同花顺行业（公司做什么
       生意），前者是开盘啦精选板块（今天为什么涨停），两个问题不一样，都留着。

       **只在真有数据时给这一列**：它的来源是涨停天梯（只覆盖涨停股），跌停池与炸板池
       恒为空，留一整列「—」只是噪音 —— 与「没有题材数据时不给『名称 / 题材』表头」
       同一个做法。

       窄屏收起（与「行业」一起，理由见 buildColumns 上方那段实测）。 */
    ...(hasBoard
      ? [
          {
            key: 'board',
            label: '开盘红板块',
            align: 'left' as const,
            narrowHidden: true,
            render: (s: LimitStock) => (
              <span className="text-[13px] text-fg-dim">{s.board ?? '—'}</span>
            ),
            sortValue: (s: LimitStock) => s.board,
          },
        ]
      : []),
    /* 涨停原因（同花顺 `reason_type`：「房地产+城市更新+北京国资」）。
       放在板块右边 —— 两个都是「为什么涨」，一个给板块视角、一个给原因串。
       这列**不给排序**：按一长串中文排序没有意义，表头也就不该点得动。
       长原因用 `truncate` 收窄（列宽不能被它撑爆），原文挂 title 里，悬停可看全。

       ⚠️ 上限是**响应式**的，别改回单一值：这列是整张表唯一的「巨列」——
       2026-09-25 实测 1280 视口下它宽 260px，而第二宽的开盘啦板块只有 101.7px，
       其余 12 列都在 60~88px。当时的问题：14 列合计 1255.8px，而 1280 视口下
       容器只有 1218px，横向滚 38px（字体换成系统栈后数字变宽约 17% 才越的线）。
       把上限收到 160px 后表宽降到约 1176px，留 42px 余量 = 扛得住三四个汉字的浮动。

       为什么门槛是 2xl(1536) 而不是 xl(1280)：需要整列 240px 的临界视口实测约 1308px，
       1280~1307 这一段仍然放不下，而 Tailwind 没有 1308 这个断点，取不到中间的档，
       就近取 2xl。代价是 1440 下原因串会早省略几个字（原文仍可悬停看全）。 */
    ...(hasReason
      ? [
          {
            key: 'reason',
            label: '涨停原因',
            align: 'left' as const,
            render: (s: LimitStock) => (
              <span
                className="block max-w-[160px] truncate text-[13px] text-fg-muted 2xl:max-w-[240px]"
                title={s.reason ?? undefined}
              >
                {s.reason ?? '—'}
              </span>
            ),
          },
        ]
      : []),
    {
      key: 'pct',
      label: '涨跌幅',
      render: (s) => (
        <span className={`num ${toneOf(s.pct_chg)}`}>{fmtPct(s.pct_chg)}</span>
      ),
      sortValue: (s) => s.pct_chg,
    },
    {
      key: 'price',
      label: '最新价',
      render: (s) => <span className="num">{fmtNum(s.price, 2)}</span>,
      sortValue: (s) => s.price,
    },
  ]

  if (type === 'up') {
    columns.push({
      key: 'consecutive',
      label: '连板',
      render: (s) => (
        <span className={`num ${(s.consecutive ?? 1) >= 3 ? 'text-accent' : 'text-fg'}`}>
          {fmtInt(s.consecutive)}
        </span>
      ),
      sortValue: (s) => s.consecutive,
    })
    /* 「几天几板」（`5天3板`）：与「连板」是两个指标 —— 那个是**连续**几个板，
       这个是**最近一段**（遇连续 2 个非涨停日就断）里的涨停次数与交易日跨度。
       反包 / 断板再上的票只有这一列看得出来。数据只在 M≥2 时才有，没有就是「—」。 */
    columns.push({
      key: 'board_seq',
      label: '几天几板',
      render: (s) => (
        <span className="num text-fg-muted">
          {s.board_count != null
            ? `${fmtInt(s.board_days)}天${fmtInt(s.board_count)}板`
            : '—'}
        </span>
      ),
      sortValue: (s) => s.board_count,
    })
  }

  if (type !== 'broken') {
    columns.push({
      key: 'seal_amount',
      label: type === 'up' ? '封板资金' : '封单资金',
      render: (s) => <span className="num">{fmtAmount(s.seal_amount)}</span>,
      sortValue: (s) => s.seal_amount,
    })
  }

  if (type === 'down') {
    columns.push({
      key: 'continuous',
      label: '连续跌停',
      render: (s) => <span className="num text-down">{fmtInt(s.consecutive)}</span>,
      sortValue: (s) => s.consecutive,
    })
    columns.push({
      key: 'last_seal',
      label: '末封',
      render: (s) => <span className="num text-fg-muted">{fmtSealTime(s.last_seal_time)}</span>,
      // 封板时间是**零填充的紧凑串** `093101`（不是 `09:31:00`）。定长，按字符串排即等价于按时间排
      sortValue: (s) => s.last_seal_time,
    })
  } else {
    columns.push({
      key: 'first_seal',
      label: '首封',
      render: (s) => <span className="num text-fg-muted">{fmtSealTime(s.first_seal_time)}</span>,
      sortValue: (s) => s.first_seal_time,
    })
    /* 「最后封板」：涨停当天的**最后一次封板时间**。炸过板又回封的票，它与「首封」
       差得多远就是回封成本。窄屏收起（与「行业 / 开盘红板块」同档的细节列）。 */
    if (type === 'up') {
      columns.push({
        key: 'last_seal',
        label: '最后封板',
        narrowHidden: true,
        render: (s) => (
          <span className="num text-fg-muted">{fmtSealTime(s.last_seal_time)}</span>
        ),
        sortValue: (s) => s.last_seal_time,
      })
    }
  }

  columns.push({
    key: 'open_times',
    label: type === 'down' ? '开板' : '炸板',
    render: (s) => (
      <span className={`num ${(s.open_times ?? 0) > 0 ? 'text-fg' : 'text-fg-dim'}`}>
        {fmtInt(s.open_times)}
      </span>
    ),
    sortValue: (s) => s.open_times,
  })
  columns.push({
    key: 'turnover',
    label: '换手率',
    render: (s) => <span className="num">{fmtNum(s.turnover, 2, '%')}</span>,
    sortValue: (s) => s.turnover,
  })
  columns.push({
    key: 'amount',
    label: '成交额',
    render: (s) => <span className="num text-fg-muted">{fmtAmount(s.amount)}</span>,
    sortValue: (s) => s.amount,
  })
  columns.push({
    key: 'float_mv',
    label: '流通市值',
    render: (s) => (
      // 总市值放悬停里而不是单开一列：涨停明细本来就有 12 列，
      // 再加一列在 1280~1500px 这些常用宽度上会挤到必须横向滚。
      // 打板主要看流通盘（决定封板难度），总市值只是「大票还是小票」的旁证
      <span
        className="num text-fg-muted"
        title={s.total_mv != null ? `总市值 ${fmtAmount(s.total_mv)}` : undefined}
      >
        {fmtAmount(s.float_mv)}
      </span>
    ),
    sortValue: (s) => s.float_mv,
  })

  return columns
}

type CopyPhase = 'idle' | 'copying' | 'success' | 'error' | 'empty'

/**
 * 写入剪贴板。优先 `navigator.clipboard`（安全上下文下才有，异步、能给出
 * 「复制中」），失败或不存在时退回项目统一的 `copyText`（`http://IP:8080`
 * 这类非安全上下文只有它可用）。返回是否成功，**绝不把失败当成功**。
 */
async function writeClipboard(text: string): Promise<boolean> {
  if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text)
      return true
    } catch {
      // NotAllowedError / 页面失焦 / 权限被拒：继续走兼容路径，最终以 copyText 结果为准
    }
  }
  return copyText(text)
}

/** 把列定义里的 sortValue 收集成排序口径。左对齐的按升序起手（代码、名称、行业） */
function buildSpecs(columns: Column[]): SortSpecs<LimitStock> {
  const specs: SortSpecs<LimitStock> = {}
  for (const column of columns) {
    if (column.sortValue) {
      specs[column.key] = {
        value: column.sortValue,
        first: column.align === 'left' ? 'asc' : 'desc',
      }
    }
  }
  return specs
}

export default function LimitTable({
  type,
  stocks,
  delay = 280,
  loading = false,
  header,
  emptyText = '当日无数据',
  animate = true,
  asOfDate = null,
}: LimitTableProps) {
  const columns = buildColumns(type, {
    hasBoard: stocks.some((stock) => stock.board),
    hasReason: stocks.some((stock) => stock.reason),
    asOfDate,
  })
  // 首屏不排（key 为 null），保持后端顺序：涨停池的默认顺序本身有意义
  const [sort, shown] = useSort(stocks, buildSpecs(columns), { key: null })

  // 「一键复制代码」的状态：成功 / 失败 / 无可复制都短暂占用按钮文案，随后复原
  const [copyPhase, setCopyPhase] = useState<CopyPhase>('idle')
  const [copiedCount, setCopiedCount] = useState(0)
  const [skippedCount, setSkippedCount] = useState(0)
  // 反馈复原定时器：卸载时清掉，否则组件已经没了还会触发一次 setState
  const copyTimer = useRef<number | null>(null)
  // 异步写入期间挡住重复点击（同步 copyText 路径下这段窗口为 0）
  const copying = useRef(false)
  // 卸载后不再 setState：`navigator.clipboard` 的 await 可能晚于组件销毁
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
      if (copyTimer.current !== null) window.clearTimeout(copyTimer.current)
    }
  }, [])

  const settleCopy = useCallback((phase: CopyPhase, count: number, skipped: number) => {
    if (!alive.current) return
    setCopyPhase(phase)
    setCopiedCount(count)
    setSkippedCount(skipped)
    // 连点复制时以最后一次为准：先清旧定时器，避免文案提前复原
    if (copyTimer.current !== null) window.clearTimeout(copyTimer.current)
    // 失败 / 空列表的文案更长，多留一点时间让人看清
    const linger = phase === 'success' ? 1800 : 3000
    copyTimer.current = window.setTimeout(() => {
      copyTimer.current = null
      setCopyPhase('idle')
    }, linger)
  }, [])

  /**
   * 把**当前显示顺序**的完整代码列表复制下来（每行一个），方便导进同花顺的自选股。
   *
   * 数据源是 `shown`：父组件已按题材 / 行业筛过一遍，`useSort` 只改顺序、
   * 不增删行，所以它就是用户眼前这份名单。点击瞬间同步取快照，之后即使
   * 用户切换分类，本次复制也不会混入新数据。不读 DOM、不发请求。
   */
  const copyCodes = useCallback(async () => {
    if (copying.current) return
    const { text, copiedCount: count, skippedCount: skipped } = buildStockCodeClipboardText(shown)
    // 没有一条有效代码：不碰剪贴板，也不假装复制成功
    if (count === 0) {
      settleCopy('empty', 0, skipped)
      return
    }
    copying.current = true
    if (alive.current) setCopyPhase('copying')
    const ok = await writeClipboard(text)
    copying.current = false
    settleCopy(ok ? 'success' : 'error', count, skipped)
  }, [shown, settleCopy])

  const copyLabel =
    copyPhase === 'copying'
      ? '复制中…'
      : copyPhase === 'success'
        ? `已复制 ${copiedCount} 只`
        : copyPhase === 'error'
          ? '复制失败，请检查浏览器权限'
          : copyPhase === 'empty'
            ? '当前列表没有可复制的股票代码'
            : '复制全部代码'

  const copyStatus =
    copyPhase === 'success'
      ? `已复制 ${copiedCount} 只${skippedCount > 0 ? `，跳过 ${skippedCount} 条无效代码` : ''}`
      : copyPhase === 'error'
        ? '复制失败，请检查浏览器权限'
        : copyPhase === 'empty'
          ? '当前列表没有可复制的股票代码'
          : ''

  return (
    <Panel
      title={TITLES[type]}
      meta={
        <span className="num">
          {loading ? '加载中…' : `${stocks.length} 只`}
          {!loading && stocks.length > 0 && (
            <>
              <span className="ml-2 text-fg-dim">点名称看日 K · 点列头排序</span>
              {/* 只给「涨停明细」：跌停 / 炸板明细不提供批量复制 */}
              {type === 'up' && (
                <button
                  type="button"
                  onClick={copyCodes}
                  disabled={copyPhase === 'copying'}
                  aria-label={
                    copyPhase === 'idle'
                      ? `复制当前列表全部 ${shown.length} 只股票的代码`
                      : undefined
                  }
                  title={
                    copyPhase === 'success' && skippedCount > 0
                      ? `已跳过 ${skippedCount} 条没有有效代码的记录`
                      : '每行一个代码，可直接粘进同花顺的「导入自选股」'
                  }
                  className="ml-3 border border-line px-2 py-[2px] text-[12px] text-fg-dim transition-colors outline-none hover:border-fg-dim hover:text-fg focus:border-fg-dim disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {copyLabel}
                </button>
              )}
              <span role="status" aria-live="polite" className="sr-only">
                {copyStatus}
              </span>
            </>
          )}
        </span>
      }
      delay={delay}
      animate={animate}
    >
      {/* 筛选条（如按行业）：取数中不渲染；**空结果时照样渲染**，否则筛到 0 只就没法清除了 */}
      {!loading && header}

      {loading ? (
        <div className="px-4 py-8 text-center text-[14px] text-fg-dim">加载中…</div>
      ) : stocks.length === 0 ? (
        <div className="px-4 py-8 text-center text-[14px] text-fg-dim">{emptyText}</div>
      ) : (
        <div className="max-h-[440px] overflow-auto">
          <table className="grid-table">
            <thead>
              <tr>
                {columns.map((column) => (
                  <SortTh
                    key={column.key}
                    {...sort}
                    sortKey={column.sortValue ? column.key : undefined}
                    align={column.align}
                    className={narrowClass(column)}
                  >
                    {column.label}
                  </SortTh>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((stock) => (
                <tr
                  key={stock.code}
                  // 只记列表、不导航：跳转交给名称/代码那个 Link。
                  // 点击会从 Link 冒泡上来，所以点名称时这里也会执行
                  onClick={() => rememberStockList(shown.map((item) => item.code))}
                >
                  {columns.map((column) => (
                    <td
                      key={column.key}
                      className={
                        [
                          column.align === 'left' ? '!text-left' : '',
                          narrowClass(column),
                        ]
                          .filter(Boolean)
                          .join(' ') || undefined
                      }
                    >
                      {column.render(stock)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  )
}
