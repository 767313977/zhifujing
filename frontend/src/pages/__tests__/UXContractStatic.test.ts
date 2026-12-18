/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, test } from 'vitest'

const src = (path: string) => readFileSync(resolve(process.cwd(), 'src', path), 'utf8')

function luminance(hex: string): number {
  const raw = hex.replace('#', '')
  const channels = [0, 2, 4].map((index) => parseInt(raw.slice(index, index + 2), 16) / 255)
  const [r, g, b] = channels.map((value) =>
    value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4,
  )
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(foreground: string, background: string): number {
  const a = luminance(foreground)
  const b = luminance(background)
  const high = Math.max(a, b)
  const low = Math.min(a, b)
  return (high + 0.05) / (low + 0.05)
}

function token(source: string, name: string): string {
  const match = new RegExp(`--color-${name}:\\s*(#[0-9a-fA-F]{6})`).exec(source)
  if (!match) throw new Error(`missing token ${name}`)
  return match[1]
}

describe('A14 对比度与 A15 动效 / A08 布局静态约定', () => {
  const css = src('index.css')
  const darkBlock = /html\[data-theme='dark'\]\s*\{([\s\S]*?)\n  \}/.exec(css)?.[1] ?? ''

  test('浅色 / 深色关键文字与背景组合满足对比度目标', () => {
    const ink950 = token(css, 'ink-950')
    const ink900 = token(css, 'ink-900')
    const ink850 = token(css, 'ink-850')
    const ink800 = token(css, 'ink-800')
    const fgDim = token(css, 'fg-dim')
    const fgMuted = token(css, 'fg-muted')
    const warn = token(css, 'warn')
    expect(contrast(fgDim, ink900)).toBeGreaterThanOrEqual(4.5)
    expect(contrast(fgMuted, ink950)).toBeGreaterThanOrEqual(4.5)
    expect(contrast(fgMuted, ink800)).toBeGreaterThanOrEqual(4.5)
    expect(contrast(warn, ink900)).toBeGreaterThanOrEqual(4.5)
    // 悬停态跌色局部加深后达标（不改行情主色）
    expect(contrast('#097a51', ink850)).toBeGreaterThanOrEqual(4.5)

    const darkBg = /--color-ink-900:\s*(#[0-9a-f]{6})/.exec(darkBlock)?.[1] ?? ''
    const darkFg = /--color-fg:\s*(#[0-9a-f]{6})/.exec(darkBlock)?.[1] ?? ''
    const darkMuted = /--color-fg-muted:\s*(#[0-9a-f]{6})/.exec(darkBlock)?.[1] ?? ''
    const darkDim = /--color-fg-dim:\s*(#[0-9a-f]{6})/.exec(darkBlock)?.[1] ?? ''
    expect(contrast(darkFg, darkBg)).toBeGreaterThanOrEqual(4.5)
    expect(contrast(darkMuted, darkBg)).toBeGreaterThanOrEqual(4.5)
    expect(contrast(darkDim, darkBg)).toBeGreaterThanOrEqual(4.5)
  })

  test('减少动效时关闭 rise / wipe / pulse-soft / skeleton 并保证内容可见', () => {
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*\.rise[\s\S]*animation:\s*none !important/)
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*\.skeleton/)
    expect(css).toMatch(/opacity:\s*1 !important/)
  })

  test('窄屏面板可收缩、顶栏锚点留白、悬停跌色规则存在', () => {
    expect(css).toMatch(/\.panel\s*\{[\s\S]*?min-width:\s*0/)
    expect(css).toMatch(/scroll-padding-top:\s*64px/)
    expect(css).toContain("html:not([data-theme='dark']) .grid-table tbody tr:hover .text-down")
  })

  test('外壳不再通过 key={theme} 重挂内容区，图表页面订阅主题版本', () => {
    const layout = src('components/Layout.tsx')
    expect(layout).not.toMatch(/<main[^>]*key=/)
    expect(layout).not.toMatch(/\bkey=\{theme\}/)
    expect(src('pages/LimitReview.tsx')).toContain('useChartThemeVersion')
    expect(src('pages/Valuation.tsx')).toContain('useChartThemeVersion')
    expect(src('components/SentimentNextDay.tsx')).toContain('useChartThemeVersion')
  })

  test('辅助文字与研究提示使用达标背景类', () => {
    const footer = src('components/Footer.tsx')
    expect(footer).toMatch(/className="[^"]*text-fg-muted/)
    expect(footer).not.toMatch(/className="[^"]*text-fg-dim/)
    expect(src('components/FearGreedPanel.tsx')).toContain(
      'bg-ink-800 px-1.5 py-0.5 text-[11px] text-fg-muted',
    )
    expect(src('pages/Research.tsx')).not.toContain('text-loss')
    expect(src('pages/Research.tsx')).toContain('border-l-warn bg-ink-900')
  })

  test('新增展示组件不发起请求、不读写存储、不做业务计算', () => {
    for (const file of [
      'components/DateContextNotice.tsx',
      'components/DataNotice.tsx',
      'components/QualityBadge.tsx',
      'components/OverflowRegion.tsx',
      'components/ChartFrame.tsx',
    ]) {
      const code = src(file)
      expect(code).not.toMatch(/fetch\(|api\.|researchApi\.|localStorage|sessionStorage|setTimeout/)
    }
  })
})
