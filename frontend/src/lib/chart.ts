/** 图表样式基座：与全局设计令牌保持一致，避免各图各写一套。
 *
 *  ⚠️ 这里是 `index.css` 里那几个 `--color-*` 的**副本**（canvas 读不到 CSS 变量，
 *  只能写死）。改那边就得同步改这边，尤其是 `fgDim` —— 它是坐标轴、图例那层
 *  小灰字的颜色，两边不一致的话，图里的字会比页面上的字暗一档。
 *
 *  2026-12-06 加深色开关：同一组令牌有浅色 / 深色两份，`CHART` 是个 Proxy，
 *  **取值的瞬间**看 `<html data-theme>` —— 所以只要组件在切主题后重渲染（Layout 换
 *  key 强制重挂载页面内容），option 里读到的就是新主题的颜色，不用逐个图改。
 */

export interface ChartPalette {
  up: string
  down: string
  accent: string
  limitUp: string
  limitDown: string
  fg: string
  fgMuted: string
  fgDim: string
  line: string
  soft: string
  ink: string
  page: string
  /** tooltip 阴影，直接拼进 `extraCssText` */
  shadow: string
}

/** 浅色（2026-10-13 起的主主题；取值理由见 index.css 的令牌注释） */
const LIGHT: ChartPalette = {
  // 涨跌：红涨绿跌。涨 #d92d20 / 跌 #0a8458 与浅色令牌同值
  up: '#d92d20',
  down: '#0a8458',
  accent: '#1b64da',
  // 涨停 / 跌停标记：同色相再深一档，压在普通柱上仍一眼看出是「更重的那根」
  limitUp: '#a11712',
  limitDown: '#05603a',
  fg: '#142033',
  fgMuted: '#4d5f7a',
  fgDim: '#62738c',
  line: '#d2ddec',
  soft: '#e8eef7',
  ink: '#ffffff',
  page: '#eef2f8',
  shadow: '0 12px 30px rgba(20,32,51,0.16)',
}

/**
 * 深色（2026-12-06）：底色沿用 2026-09 那版同花顺深色，涨跌**保持红涨绿跌**
 * （只把两色提亮到深底上够读：对面板底约 6.6 / 6.5:1）。
 * 涨停 / 跌停标记同理取「同色相更浓」的一档。
 */
const DARK: ChartPalette = {
  up: '#ff7b72',
  down: '#3fb950',
  accent: '#58a6ff',
  limitUp: '#ff4d40',
  limitDown: '#2ea043',
  fg: '#e8eef8',
  fgMuted: '#9fb0c9',
  fgDim: '#8295b2',
  line: '#263b5d',
  soft: '#1a2c49',
  ink: '#0d1729',
  page: '#070d1a',
  shadow: '0 18px 44px rgba(2,8,23,0.62)',
}

function isDark(): boolean {
  return (
    typeof document !== 'undefined' && document.documentElement.dataset.theme === 'dark'
  )
}

function palette(): ChartPalette {
  return isDark() ? DARK : LIGHT
}

/** 按当前主题取色。每次属性访问都重新判断，切主题后重渲染即可生效。 */
export const CHART: ChartPalette = new Proxy({} as ChartPalette, {
  get(_target, key) {
    return palette()[key as keyof ChartPalette]
  },
  has(_target, key) {
    return key in LIGHT
  },
  ownKeys() {
    return Reflect.ownKeys(LIGHT)
  },
  getOwnPropertyDescriptor(_target, key) {
    return {
      enumerable: true,
      configurable: true,
      value: palette()[key as keyof ChartPalette],
    }
  },
})

/**
 * 把 `CHART` 里的 hex 变成带透明度的 rgba 字符串。
 *
 * 为什么要有它：图表里常要「同一个颜色但淡一点」（板块热力蒙层、情绪周期的中性柱）。
 * 以前这几处各自手写 `rgba(255,77,79,0.55)` 这种字面量，等于又多出好几份副本 ——
 * 而且**按 hex 搜是搜不到的**，改色时连续两轮都漏了：K 线成交量柱那道
 * `rgba(255,77,79)` 一直停在最早的荧光红，用户看个股页才发现。
 * 统一走这里之后，改色只需要动 `CHART`。
 */
export function withAlpha(hex: string, alpha: number): string {
  const h = hex.replace('#', '')
  const r = parseInt(h.slice(0, 2), 16)
  const g = parseInt(h.slice(2, 4), 16)
  const b = parseInt(h.slice(4, 6), 16)
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}

/**
 * 多序列配色：不用红绿（那两个颜色在本站有涨跌含义），改用中性区分度高的色相。
 * 个数必须 ≥ 后端 `COMPARE_LIMIT`（8），否则第 9 条线会绕回去和第一条同色。
 *
 * 2026-09-25 改版：整组降饱和，并把**亮度对齐**（亮度不齐时，偏亮的那条线会凭「跳」
 * 抢注意力，读者会以为它更重要，而那只是配色造成的错觉）。
 * 2026-10-13 浅底版：整组**压深一档** —— 深色版那组中间调是按深底选的，铺在白底上
 * 会发飘；压深后对白 4.1~4.6:1（线条不需要文字那个 4.5:1 门槛，但太浅就看不见）。
 * 亮度仍保持对齐（相对亮度极差 0.035、占均值约 20%，与上一版同量级）。
 *
 * 2026-12-06 加深色主题时**刻意没做第二套**：这组中间调在白底上约 4.3:1、
 * 在深色面板底上约 3.5:1 —— 线条（非文字）两套主题都能看清，做两份反而会让
 * `SERIES_PALETTE[0]` 这类「固定下标 = 某个语义色」的模块级常量各存一份、互相漂移。
 *
 * 2026-10-16（B 档 · 指数扩容）：**8 → 12 条**。指数走势面板要同时画 12 条指数线
 * （新增沪深300 / 上证50 / 中证500 / 中证2000 / 中证全指 / 平均股价），8 色会循环撞色。
 * **只在末尾追加**4 个（赭 / 橄榄 / 品红 / 石青），前 8 个下标不动 —— 其它面板都是按
 * 固定下标取色（`SERIES_PALETTE[0]` 是「金」这类语义），改前面的顺序会连带换色。
 * 新色同样按「降饱和 + 亮度对齐」选，对白 4.3~4.7:1。
 */
export const SERIES_PALETTE = [
  '#8a6d28', // 金
  '#4776b5', // 蓝
  '#8a68ad', // 紫
  '#3d817e', // 青
  '#a05f7d', // 粉
  '#6873b0', // 靛
  '#3a7fa8', // 天蓝
  '#6e7b8a', // 灰蓝
  '#9c6a48', // 赭
  '#7d7940', // 橄榄
  '#a3659a', // 品红
  '#5f8290', // 石青
]

// 图表里的字：与 index.css 同栈。canvas 读不到 CSS 变量，只能把那一串写死 ——
// 改 index.css 的字体栈时**必须同步这里**，否则图里的字会退回 canvas 默认字体。
// 数字走等宽体（轴标签、tooltip 里的数值），未命中时回退到正文那套中文黑体。
const NUM_FONT =
  "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', 'Noto Sans SC', monospace"

/**
 * 下面这些「派生样式」全用 getter：调用方几乎都是 `...AXIS_LABEL` 这样在渲染期展开，
 * 展开瞬间才求值，切主题后重渲染就能拿到新颜色；写成普通字段会在模块加载时
 * 被钉死成浅色那一份。
 */
export const AXIS_LABEL = {
  get color(): string {
    return CHART.fgDim
  },
  // 12px：2026-09-25 跟页面文字一起 +1px（画布里的字不能靠 CSS 缩放，只能手改）
  fontSize: 12,
  fontFamily: NUM_FONT,
}

/** 统一的坐标轴样式：只留底部与左侧一条发丝线。 */
export const AXIS_LINE = {
  show: true,
  get lineStyle(): { color: string; width: number } {
    return { color: CHART.line, width: 1 }
  },
}

export const SPLIT_LINE = {
  show: true,
  get lineStyle(): { color: string; type: 'dashed' } {
    return { color: CHART.soft, type: 'dashed' }
  },
}

export const TOOLTIP = {
  get backgroundColor(): string {
    return CHART.ink
  },
  get borderColor(): string {
    return CHART.line
  },
  borderWidth: 1,
  padding: [8, 10] as [number, number],
  get textStyle(): { color: string; fontSize: number; fontFamily: string } {
    return { color: CHART.fg, fontSize: 13, fontFamily: NUM_FONT }
  },
  get extraCssText(): string {
    return `border-radius:0;box-shadow:${CHART.shadow}`
  },
}

export const LEGEND = {
  get textStyle(): { color: string; fontSize: number } {
    return { color: CHART.fgMuted, fontSize: 12 }
  },
  itemWidth: 10,
  itemHeight: 10,
  itemGap: 14,
  icon: 'rect' as const,
}

export const GRID = {
  left: 8,
  right: 12,
  top: 28,
  bottom: 4,
  containLabel: true,
}
