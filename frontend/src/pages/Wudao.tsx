import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, isNoDataError } from '../api/client'
import type { PatternHitItem, PatternStock, PatternSummary } from '../api/types'
import Alert from '../components/Alert'
import RiskMark from '../components/RiskBadges'
import { useRiskBadges } from '../lib/riskBadges'
import Layout from '../components/Layout'
import Panel from '../components/Panel'
import { RiskBanner } from '../components/RiskGuard'
import SortTh from '../components/SortTh'
import StockLink from '../components/StockLink'
import TableCopyActions from '../components/TableCopyActions'
import { fmtNum, fmtPct, toneOf } from '../lib/format'
import { rememberStockList } from '../lib/stockNav'
import { useSort } from '../lib/sort'
import type { SortSpecs } from '../lib/sort'
import type { TableColumn } from '../lib/tableClipboard'

/**
 * 悟道之路（移植自 zhaohuibin7/yangban-desk 的选股逻辑）。
 *
 * 这个页面就是它的三张选股页在站内的落点 —— 判定逻辑已进形态引擎
 * （见 `services/patterns.py` 里 `wudao_*` / `pile_wash_*` / `huabao_early`），
 * 这里只负责按它原来的分页把**当天的名单**摆出来。
 *
 * ⚠️ 形态的判定数字照抄它的源码（2026-10-08，移植方案见
 * `docs/plans/2026-10-08-yangban-port.md`），所以**改这里的文案前先对一下那边**：
 * 池子标题、关键位列、纪律说明都是从它的 `PHASE_DO` / `plan_text` 抄过来的。
 * ⚠️ 回测四个池子都是「短周期略有指向、胜率不到 50%」→ 当清单用，不是荐股
 * （它的 License 也写着「勿宣传为荐股或收益承诺」）。
 */
interface Pool {
  key: string
  title: string
  /** 关键位列：`[key_levels 里的字段, 列名]` */
  levels: [string, string][]
}

interface Section {
  page: string
  note: string
  pools: Pool[]
}

/** 表里的一行：股票本身 + 它在本池的命中记录 + 还命中了哪些池子。 */
interface PoolRow {
  row: PatternStock
  hit: PatternHitItem | undefined
  others: string[]
}

/**
 * 每池表的排序口径：基础列 + 该池自己的关键位列。
 * 关键位列的字段名来自 `pool.levels`（`watch_high` / `breakout` 等），
 * 所以只能按池现拼，不能写成一张固定的表。
 */
function poolSorts(pool: Pool): SortSpecs<PoolRow> {
  const specs: SortSpecs<PoolRow> = {
    code: { value: (item) => item.row.code, first: 'asc' },
    name: { value: (item) => item.row.name ?? item.row.code, first: 'asc' },
    sectors: { value: (item) => item.row.sectors.join('、'), first: 'asc' },
    industry: { value: (item) => item.row.industry, first: 'asc' },
    close: { value: (item) => item.row.close },
    pct_chg: { value: (item) => item.row.pct_chg },
    score: { value: (item) => item.hit?.score ?? item.row.score },
  }
  for (const [field] of pool.levels) {
    specs[field] = { value: (item) => item.hit?.key_levels?.[field] ?? null }
  }
  return specs
}

/** 按它的三个页面分块，块内顺序也照它（早期池排在主逻辑之后）。 */
const SECTIONS: Section[] = [
  {
    page: '辉宾选股',
    note:
      '主交易纪律：样板 → 启动。样板日是观察日、不是追高日；买点是启动日「盘中刚过昨高」那一下，' +
      '收盘贴板才看见的默认不追（所以这一格叫「明天预案」，不叫「今天可买」）。' +
      '「明天盯」与「明天预案」另有一道过滤：收盘离当日最高不超过 2.9%（收盘太弱的不要）。' +
      '华宝早期是更早一档，只观察。名单只收创业板 + 科创板（阈值按 20cm 校准），' +
      '「明天预案」里收盘没站上样板高的会标成「盘中突破·收盘未站稳」，那是盘中突破、不是有效收盘突破。',
    pools: [
      { key: 'wudao_sample', title: '明天盯', levels: [['watch_high', '今高']] },
      { key: 'wudao_start', title: '明天预案', levels: [['breakout', '昨高']] },
      { key: 'huabao_early', title: '华宝早期', levels: [['ma5', 'MA5']] },
    ],
  },
  {
    page: '辉宾选股2',
    note:
      '启动之后今天在洗盘消化的票：明天盘中放量过「洗盘高」再小仓，破启动低作废；' +
      '缩量阴过洗高不算。今天是洗盘日 → 只观察记账，不追尖、不加仓。',
    pools: [
      {
        key: 'wudao_wash2',
        title: '洗完可盯',
        levels: [
          ['watch_high', '洗高'],
          ['start_low', '作废'],
        ],
      },
    ],
  },
  {
    page: '黑白选股',
    note:
      '多日结构：堆量吸筹 → 放量拉升 → 缩量洗盘。「缩量洗盘中」是主观察（记下洗盘高、缩量别乱砍），' +
      '「洗后可盯」才是可小仓试的那一档。缩量洗盘中另加一道位置门槛（现价 ≥ MA60×1.08）—— ' +
      '不加它这个标签等于全市场平均，加了之后站上中期均线的那一半才有正向超额。' +
      '已经主升完 / 回撤吐光的不在名单里。',
    pools: [
      {
        key: 'pile_wash_ready',
        title: '洗后可盯',
        levels: [
          ['breakout', '洗盘高'],
          ['wash_low', '作废'],
        ],
      },
      { key: 'pile_wash_wash', title: '缩量洗盘中', levels: [['wash_high', '洗盘高']] },
    ],
  },
]

/**
 * 每池一次最多取多少行（2026-10-23 从 3000 降到 800）。
 *
 * 与形态选股页的 `PATTERN_LIMIT` 同步收紧：3000 行的响应体与前端过滤都很慢，
 * 而六个池子实测单日最多 600 多只（10-08 缩量洗盘中 633），800 足够。
 * 真超过时表尾会写明「另有 N 只未取回」（`count` 来自 summary 的全量家数，
 * 不受这个上限影响），不会静默少给。
 */
const POOL_LIMIT = 800

/**
 * 每张表最多渲染多少行。
 *
 * 「缩量洗盘中」「华宝早期」这类不限候选池（过了「创业板 + 科创板」这道板块关就全收），
 * 一天上百只是常态（10-08 缩量洗盘中 633；2026-10-09 加位置门槛、去掉主板后仍有几十只），
 * 全塞进 DOM 既卡又没人翻 —— 按分数降序只渲染前这么多，**总数照旧显示在标题上**，
 * 并在表尾写明「还有多少只没显示」。想看得更多就调大这个数（数据本身是全的，
 * `POOL_LIMIT` 才是真正的取数上限）。
 */
const RENDER_LIMIT = 100

/** 形态 key → 池子标题，用来标「这只票也命中了别的池子」。 */
const POOL_TITLES: Record<string, string> = Object.fromEntries(
  SECTIONS.flatMap((section) => section.pools.map((pool) => [pool.key, pool.title])),
)

export default function Wudao() {
  const [summary, setSummary] = useState<PatternSummary | null>(null)
  const [hits, setHits] = useState<Record<string, PatternStock[]>>({})
  /**
   * 每个池子**自己的**失败原因。六个池子是六块互相独立的表，一块请求挂了不能让其余
   * 五块跟着显示「当日无命中」—— 那等于把接口故障说成「今天这只池子没票」
   * （2026-10-22 体检 #1）。所以按池子 key 分开记。
   */
  const [poolErrors, setPoolErrors] = useState<Record<string, string>>({})
  const [loading, setLoading] = useState(true)
  /** 汇总（交易日 / 各形态家数）的失败原因；与池子的错误分开，它只影响标题旁那行 */
  const [error, setError] = useState<string | null>(null)

  const pools = useMemo(() => SECTIONS.flatMap((section) => section.pools), [])
  // 连点「刷新」时只认最后一次请求的结果
  const seqRef = useRef(0)

  const reload = useCallback(() => {
    const seq = ++seqRef.current
    setLoading(true)
    setError(null)
    setPoolErrors({})
    // 汇总与六个池子**各自兜底**：每个请求先转成「数据 + 失败原因」，于是下面这个
    // `Promise.all` 永不 reject。旧写法是裸 Promise.all + 一个 catch —— 任一请求失败时
    // `.then` 整段不执行、`setHits` 被跳过，六张表因此全部落到「当日无命中」分支
    // （2026-10-22 体检 #1）。
    void (async () => {
      const [summaryResult, ...poolResults] = await Promise.all([
        api.patternSummary(null).then(
          (data) => ({ data, error: null as string | null }),
          // 404 = 还没有扫描数据（新部署/非交易日）→ 空态，不提示「接口出错」
          (err: Error) => ({ data: null, error: isNoDataError(err) ? null : err.message }),
        ),
        ...pools.map((pool) =>
          // 这一页每个池子只取**一个**形态：传单元素数组（接口是多选口径，取并集）
          api.patternHits(null, 0, POOL_LIMIT, [pool.key]).then(
            (page) => ({ key: pool.key, rows: page.items, error: null as string | null }),
            (err: Error) => ({
              key: pool.key,
              rows: [] as PatternStock[],
              error: isNoDataError(err) ? null : err.message,
            }),
          ),
        ),
      ])
      // 连点「刷新」：旧响应整份丢掉，别把上一轮的结果写回来
      if (seq !== seqRef.current) return
      setSummary(summaryResult.data)
      setError(summaryResult.error)
      setHits(Object.fromEntries(poolResults.map((item) => [item.key, item.rows])))
      setPoolErrors(
        Object.fromEntries(
          poolResults.flatMap((item) => (item.error === null ? [] : [[item.key, item.error]])),
        ),
      )
      setLoading(false)
    })()
  }, [pools])

  useEffect(() => {
    reload()
  }, [reload])

  const countOf = useMemo(() => {
    const map: Record<string, number> = {}
    for (const item of summary?.by_pattern ?? []) map[item.pattern] = item.stocks
    return map
  }, [summary])

  return (
    <Layout
      toolbar={
        <>
          <span className="num text-[13px] text-fg-dim">
            {summary?.trade_date ? `${summary.trade_date} 收盘后扫描` : '—'}
          </span>
          <button
            type="button"
            onClick={reload}
            className="shrink-0 border border-line px-2.5 py-1 text-[13px] text-fg-muted transition-colors hover:border-line-soft hover:text-fg"
          >
            刷新
          </button>
        </>
      }
    >
      <RiskBanner />
      {error && <Alert onClose={() => setError(null)}>{error}</Alert>}

      <div className="space-y-4">
        <Panel
          title="悟道之路"
          meta={<span className="num">移植自 yangban-desk · 六个池子</span>}
          delay={30}
        >
          <div className="space-y-2 px-4 py-3.5 text-[13px] leading-relaxed text-fg-muted">
            <p>
              判定逻辑 2026-10-08 从{' '}
              <a
                href="https://github.com/zhaohuibin7/yangban-desk"
                target="_blank"
                rel="noreferrer"
                className="text-fg-dim underline decoration-line underline-offset-2 hover:text-fg"
              >
                zhaohuibin7/yangban-desk
              </a>{' '}
              移植进本站形态引擎（数字逐条照抄源码），这个页面按它原来的三张选股页摆出当天名单。
            </p>
            <p>
              清单的<b className="font-normal text-fg-muted">板块与候选范围</b>（2026-10-09 优化）：
              <b className="font-normal text-fg-muted">六个池子都只收创业板 + 科创板</b>（300/301/302 + 688/689，
              不含主板、不含北交所 —— 这套阈值是按 20cm 校准的，10cm 的主板天生对不上）；
              其中「明天盯 / 明天预案」<b className="font-normal text-fg-muted">另限候选池</b>——
              只看当天冲高过 4.5% 的票（一两百只，用的就是判定要的那份日线，不再依赖行情快照）；
              「洗完可盯」「华宝早期」「黑白选股」则<b className="font-normal text-fg-muted">不限候选池</b> ——
              它们的票今天往往很安静（洗盘、连阳初期涨幅只有 1~3%），拿「今天强势」当候选等于把它们全筛掉。
            </p>
            <p className="text-fg-dim">
              ⚠️ 这些池子<b className="font-normal text-fg-muted">当清单看，不是买点信号</b>：
              近一年（260 个交易日）实测，「明天盯」加了收盘过滤后过线率从 46% 提到 54%、破位率从 39% 降到 30%，
              但收益仍是中性；「缩量洗盘中」加了位置门槛之后，留下的那一半才有 +1% 上下（5 日）的正超额。
              量比口径一律是「当日成交量 ÷ 近 20 日均量」，不与昨日比。
            </p>
          </div>
        </Panel>

        {SECTIONS.map((section) => (
          <div key={section.page} className="space-y-4">
            <div className="border-b border-line-soft pb-1.5">
              <span className="text-[14px] text-fg">{section.page}</span>
              <span className="ml-2 text-[12px] leading-relaxed text-fg-dim">{section.note}</span>
            </div>
            {section.pools.map((pool) => (
              <PoolPanel
                key={pool.key}
                pool={pool}
                rows={hits[pool.key] ?? []}
                loading={loading}
                error={poolErrors[pool.key] ?? null}
                count={countOf[pool.key]}
              />
            ))}
          </div>
        ))}
      </div>
    </Layout>
  )
}

function PoolPanel({
  pool,
  rows,
  loading,
  error,
  count,
}: {
  pool: Pool
  rows: PatternStock[]
  loading: boolean
  /** 这一池取数失败的原因；有值时渲染失败态而不是「当日无命中」 */
  error?: string | null
  count?: number
}) {
  // 一只票在本池里的分数与关键位要看**它自己**那条命中记录（同一只票可能命中别的形态），
  // 顺便把「它还命中了哪些池子」也算出来 —— 同一只票常同时是样板 + 洗盘，不该重复研究。
  const pick = useMemo(
    () =>
      rows.map((row) => ({
        row,
        hit: row.patterns.find((item) => item.pattern === pool.key),
        others: row.patterns
          .filter((item) => item.pattern !== pool.key && POOL_TITLES[item.pattern])
          .map((item) => POOL_TITLES[item.pattern]),
      })),
    [rows, pool.key],
  )
  // 分数降序（后端已排过），但只渲染前 RENDER_LIMIT 行 —— 见那个常量的注释
  // 排序在截断之前做：点了「涨跌幅」要看到全池最强的，而不是前 N 只里最强的
  const sortSpecs = useMemo(() => poolSorts(pool), [pool])
  const [sort, sortedPick] = useSort(pick, sortSpecs, { key: null })
  const shown = useMemo(() => sortedPick.slice(0, RENDER_LIMIT), [sortedPick])
  const hidden = pick.length - shown.length
  /** 「复制整表」的列口径：基础列 + 本池自己的关键位列，不含末尾的操作列 */
  const copyColumns = useMemo<TableColumn<PoolRow>[]>(() => {
    const columns: TableColumn<PoolRow>[] = [
      { label: '代码', value: (item) => item.row.code },
      { label: '名称', value: (item) => item.row.name },
      { label: '板块', value: (item) => item.row.sectors.join('、') },
      { label: '行业', value: (item) => item.row.industry },
      { label: '收盘', value: (item) => item.row.close },
      { label: '涨跌幅', value: (item) => item.row.pct_chg },
      { label: '分数', value: (item) => item.hit?.score ?? item.row.score },
    ]
    for (const [field, label] of pool.levels) {
      columns.push({ label, value: (item) => item.hit?.key_levels?.[field] ?? null })
    }
    return columns
  }, [pool])
  /** 「加入明日计划」的提示（本池独立，不弹窗） */
  const [planNotice, setPlanNotice] = useState<string | null>(null)
  /** 风险角标：本池一次性批量查（只读缓存） */
  const riskMap = useRiskBadges(useMemo(() => rows.map((item) => item.code), [rows]))

  const addToPlan = async (code: string, name: string | null, signalDate: string) => {
    setPlanNotice(null)
    try {
      const result = await api.planFromSignal({
        code,
        pattern: pool.key,
        signal_date: signalDate,
      })
      setPlanNotice(
        result.created
          ? `${name ?? code} 已加入 ${result.row.plan_date} 的明日计划`
          : `${name ?? code} 在 ${result.row.plan_date} 已有计划，未覆盖`,
      )
    } catch (err) {
      setPlanNotice(`加入计划失败：${(err as Error).message}`)
    }
  }

  return (
    <Panel
      title={pool.title}
      meta={
        <span className="num">
          {loading ? '加载中…' : error ? '—' : `${(count ?? rows.length)} 只`}
          <span className="ml-2 text-fg-dim">按分数降序</span>
          {!loading && !error && sortedPick.length > 0 && (
            <TableCopyActions
              rows={sortedPick}
              columns={copyColumns}
              getCode={(item) => item.row.code}
              className="ml-3"
            />
          )}
        </span>
      }
      delay={60}
    >
      {loading ? (
        <div className="px-4 py-8 text-center text-[14px] text-fg-dim">加载中…</div>
      ) : error ? (
        // 失败必须与「当日无命中」分开：其余池子照常显示，用户能看出是**这一块**挂了
        //（2026-10-22 体检 #1）
        <div className="px-4 py-8 text-center text-[13px] text-danger">
          取数失败：{error}
          <div className="mt-1 text-[12px] text-fg-dim">
            这是接口出错，不是「今天这只池子没有票」；其余池子不受影响，可点右上「刷新」重试
          </div>
        </div>
      ) : rows.length === 0 ? (
        <div className="px-4 py-8 text-center text-[14px] text-fg-dim">当日无命中</div>
      ) : (
        <>
          {planNotice && (
            <div className="border-b border-line-soft px-4 py-2 text-[12px] text-accent">
              {planNotice}
            </div>
          )}
          <div className="max-h-[520px] overflow-auto">
            <table className="grid-table">
              <thead>
                <tr>
                  <SortTh sortKey="code" {...sort}>
                    代码
                  </SortTh>
                  <SortTh sortKey="name" align="left" {...sort}>
                    名称
                  </SortTh>
                  <SortTh sortKey="sectors" align="left" {...sort}>
                    板块
                  </SortTh>
                  <SortTh sortKey="industry" align="left" {...sort}>
                    行业
                  </SortTh>
                  <SortTh sortKey="close" {...sort}>
                    收盘
                  </SortTh>
                  <SortTh sortKey="pct_chg" {...sort}>
                    涨跌幅
                  </SortTh>
                  <SortTh sortKey="score" {...sort}>
                    分数
                  </SortTh>
                  {pool.levels.map(([field, label]) => (
                    <SortTh key={field} sortKey={field} {...sort}>
                      {label}
                    </SortTh>
                  ))}
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {shown.map(({ row, hit, others }) => (
                  <tr
                    key={row.code}
                    // 记整份名单给个股页 ← → 前后翻（StockLink 只管导航，靠冒泡触发这里）
                    onClick={() => rememberStockList(rows.map((item) => item.code))}
                    title={[row.name ?? '', row.industry ?? '', row.sectors.join('、')]
                      .filter(Boolean)
                      .join(' · ')}
                  >
                    <td>
                      <StockLink code={row.code} className="num text-fg-muted">
                        {row.code}
                      </StockLink>
                    </td>
                    <td className="!text-left">
                      <StockLink code={row.code}>{row.name ?? row.code}</StockLink>
                      <RiskMark badges={riskMap.get(row.code)} />
                      {others.length > 0 && (
                        <span className="ml-2 text-[12px] text-fg-dim">
                          也是{others.join('/')}
                        </span>
                      )}
                    </td>
                    <td className="!text-left">
                      {/* 板块＝「最近一次涨停是因为哪个题材」（开盘红涨停天梯）。
                          **只有涨停过的票才有** —— 开盘红没有非涨停个股的题材归属接口，
                          所以安静型池子这一列大半是「—」（10-09 实测：明天盯/明天预案 0%、
                          华宝早期 ~47%、缩量洗盘中 ~45%）。空就是空，**不拿行业去顶**，
                          行业在右边单独一列。 */}
                      <span className="text-[13px] text-fg-muted">
                        {row.sectors.length > 0 ? row.sectors.join('、') : '—'}
                      </span>
                    </td>
                    <td className="!text-left">
                      {/* 同花顺行业，与上面的板块**不是一个口径**（这个答「做什么生意」）。
                          值是三级路径、最长 19 字（「电力设备-其他电源设备-其他电源设备Ⅲ」），
                          铺在列里太占宽 —— 只显示**第一级**，完整路径放 tooltip。
                          建池 7 天一次、覆盖全 A，所以基本不会空。 */}
                      {row.industry ? (
                        <span
                          className="whitespace-nowrap text-[13px] text-fg-muted"
                          title={row.industry}
                        >
                          {row.industry.split('-')[0]}
                        </span>
                      ) : (
                        <span className="text-[13px] text-fg-dim">—</span>
                      )}
                    </td>
                    <td>
                      <span className="num">{fmtNum(row.close, 2)}</span>
                    </td>
                    <td>
                      <span className={`num ${toneOf(row.pct_chg)}`}>{fmtPct(row.pct_chg)}</span>
                    </td>
                    <td>
                      <span className="num text-fg">{fmtNum(hit?.score ?? row.score, 1)}</span>
                    </td>
                    {pool.levels.map(([field]) => (
                      <td key={field}>
                        <span className="num text-fg-muted">
                          {fmtNum(hit?.key_levels?.[field] ?? null, 2)}
                        </span>
                      </td>
                    ))}
                    <td>
                      <button
                        type="button"
                        onClick={(event) => {
                          event.stopPropagation()
                          void addToPlan(row.code, row.name, row.trade_date)
                        }}
                        className="whitespace-nowrap text-[12px] text-accent hover:underline"
                        title="按本池形态生成执行日的计划（已有计划不会被覆盖）"
                      >
                        加计划
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {hidden > 0 && (
            <div className="border-t border-line-soft px-4 py-2 text-[12px] text-fg-dim">
              按当前排序只显示前 {RENDER_LIMIT} 只，另有 {hidden} 只没显示
            </div>
          )}
          {count != null && count > rows.length && (
            <div className="border-t border-line-soft px-4 py-2 text-[12px] text-warn">
              本池共 {count} 只，本次取回前 {rows.length} 只（单次上限 {POOL_LIMIT} 只）；
              其余可通过收窄形态/日期再看
            </div>
          )}
        </>
      )}
    </Panel>
  )
}
