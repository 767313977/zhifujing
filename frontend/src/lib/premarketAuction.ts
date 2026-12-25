/**
 * 竞价异动 / 竞价承接两个盘前页的纯函数口径（ZFJ-PREMARKET-AUCTION-MIGRATION-R1）。
 *
 * 只做展示层格式化与有明确公式的派生值；不新增阈值型交易结论。
 */

/** 与 `/api/auction/anomaly` 的质量状态一一对应（文案沿用现有竞价异动页）。 */
export const QUALITY_LABEL: Record<string, string> = {
  VALID: '帧级完整',
  INCOMPLETE: '部分可信',
  SOURCE_UNAVAILABLE: '源不可用',
  NOT_COLLECTED: '未采集',
  PENDING: '待观察',
  NO_QUOTE: '无报价',
  FRAME_MISSING: '缺帧',
  STALE_QUOTE: '旧报价',
  SOURCE_TIME_UNKNOWN: '来源时间未知',
}

export const REASON_LABEL: Record<string, string> = {
  NO_AUCTION_SNAPSHOT: '当日没有竞价快照',
  NO_AUCTION_ROW: '该股当日没有竞价记录',
  NO_AUCTION_QUOTE: '没有竞价成交价',
  NO_0926_QUOTE: '缺少 0926 竞价终值',
  FRAME_MISSING_0926: '缺少 0926 帧',
  FRAME_MISSING_0931: '缺少 0931 帧',
  FRAME_LOG_MISSING_0926: '缺少 0926 帧采集证据',
  FRAME_LOG_MISSING_0931: '缺少 0931 帧采集证据',
  FRAME_0926_NOT_OK: '0926 帧采集状态异常',
  FRAME_0931_NOT_OK: '0931 帧采集状态异常',
  FRAME_0926_PARTIAL: '0926 帧部分可信',
  FRAME_0931_PARTIAL: '0931 帧部分可信',
  FRAME_0926_LAST_ATTEMPT_FAILED: '0926 最近一次尝试失败（此前有效数据仍在）',
  FRAME_0931_LAST_ATTEMPT_FAILED: '0931 最近一次尝试失败（此前有效数据仍在）',
  FRAME_0926_FILTERED: '0926 帧有被过滤报价',
  FRAME_0931_FILTERED: '0931 帧有被过滤报价',
  FRAME_0926_WRITE_GAP: '0926 帧有效报价未全部写入',
  FRAME_0931_WRITE_GAP: '0931 帧有效报价未全部写入',
  POST_OPEN_MISSING: '缺少 0931 开盘后价格',
  POST_OPEN_PENDING: '9:31 尚未到达，待观察',
  NO_POST_OPEN_QUOTE: '没有 0931 开盘后报价',
  COVERAGE_GAP: '存在未解释的覆盖缺口',
  STALE_SOURCE_QUOTE: '源报价时间不在计划区间',
  SOURCE_QUOTE_OUT_OF_WINDOW: '源报价时间晚于计划帧',
  SOURCE_TIME_UNKNOWN: '源报价时间缺失',
  BATCH_FAILED: '数据源存在失败批次',
  STALE_QUOTE: '存在被丢弃的旧报价',
  AUCTION_AMOUNT_MISSING: '缺少竞价成交金额',
  PRE_CLOSE_MISSING: '缺少昨收',
  YESTERDAY_AMOUNT_MISSING: '缺少昨日成交额',
  PREV_LIMIT_POOL_MISSING: '昨日涨停池未采集',
  PREV_LIMIT_POOL_EMPTY: '昨日涨停池异常为空',
  PREV_LIMIT_POOL_UNVERIFIED: '昨日涨停池不可信',
  PREV_BROKEN_POOL_MISSING: '昨日炸板池未采集',
  PREV_BROKEN_POOL_UNVERIFIED: '昨日炸板池不可信',
  PREV_RELAY_UNVERIFIED: '缺少可信断板证据',
  NO_PREVIOUS_TRADE_DAY: '没有上一交易日',
  NO_AUCTION_ROWS: '当日没有竞价快照',
  NON_TRADE_DAY: '非交易日',
}

export function reasonText(code: string): string {
  return REASON_LABEL[code] ?? code
}

export function qualityTone(status: string): string {
  if (status === 'VALID') return 'text-up'
  if (status === 'INCOMPLETE' || status === 'PENDING') return 'text-warn'
  if (status === 'NOT_COLLECTED') return 'text-fg-muted'
  return 'text-danger'
}

export function frameTone(status: string | null): string {
  if (status === 'ok') return 'text-up'
  if (status === 'partial' || status === 'skipped') return 'text-warn'
  return 'text-danger'
}

/** 昨日连板 / 炸板 / 断板属性文案（与现有竞价异动页口径一致）。 */
export function prevStatusText(status: string | null, board: number | null): string {
  if (status === 'limit_up') return board ? `${board}板` : '涨停'
  if (status === 'broken') return '炸板'
  if (status === 'failed_relay') return board ? `断板（${board}板）` : '断板'
  return '—'
}

/** 百分比：保留 2 位，缺值不写 0。 */
function round2(value: number): number {
  const rounded = Math.round(value * 100) / 100
  return Object.is(rounded, -0) ? 0 : rounded
}

/**
 * 承接变化率（%）= (09:31 观测价 ÷ 09:25 竞价价 − 1) × 100。
 *
 * ⚠️ 仅在两个价格都有效（有限正数）时计算；任一缺失 / 非法返回 null，绝不填 0。
 * 前端只做这一有明确公式的展示值，不冒充数据库原始字段。
 */
export function acceptanceRatio(
  auctionPrice: number | null | undefined,
  postOpenPrice: number | null | undefined,
): number | null {
  if (
    auctionPrice == null ||
    postOpenPrice == null ||
    !Number.isFinite(auctionPrice) ||
    !Number.isFinite(postOpenPrice) ||
    auctionPrice <= 0 ||
    postOpenPrice <= 0
  ) {
    return null
  }
  return round2((postOpenPrice / auctionPrice - 1) * 100)
}

/**
 * 有效报价覆盖率（%）= 有效竞价价只数 ÷ 快照行数 × 100。
 * 分母为 0 / 缺值 → null（显示「—」，不显示 0%）。
 */
export function effectiveCoverage(
  resultCount: number | null | undefined,
  snapshotCount: number | null | undefined,
): number | null {
  if (
    resultCount == null ||
    snapshotCount == null ||
    !Number.isFinite(resultCount) ||
    !Number.isFinite(snapshotCount) ||
    snapshotCount <= 0
  ) {
    return null
  }
  const value = Math.round((resultCount / snapshotCount) * 1000) / 10
  return Number.isFinite(value) ? value : null
}

/** 覆盖率文案：未知一律「—」，不写 0%。 */
export function coverageText(ratio: number | null, status: string | null): string {
  if (ratio == null || !Number.isFinite(ratio)) return '—'
  const pct = Math.round(ratio * 1000) / 10
  return `${pct.toFixed(1)}%${status ? `（${status}）` : ''}`
}

/** 百分点：null 一律「—」。 */
export function fmtPp(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—'
  const rounded = round2(value)
  return `${rounded > 0 ? '+' : ''}${rounded.toFixed(2)}pp`
}

/**
 * 09:31 观测缺失时的单元格文案：
 * - PENDING（9:31 尚未到达）→ 待观察；
 * - 其他非 VALID 状态 → 开盘观测数据缺失；
 * - VALID → null（由调用方展示数值）。
 */
export function openObservationText(postStatus: string | null | undefined): string | null {
  if (postStatus === 'VALID') return null
  if (postStatus === 'PENDING') return '待观察（9:31 尚未到达）'
  return '开盘观测数据缺失'
}
