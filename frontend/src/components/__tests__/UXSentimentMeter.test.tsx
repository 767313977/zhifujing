import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import type { Sentiment } from '../../api/types'
import SentimentPanel from '../SentimentPanel'

function sentiment(overrides: Partial<Sentiment> = {}): Sentiment {
  return {
    trade_date: '2026-11-04',
    limit_up_count: 40,
    limit_down_count: 3,
    broken_count: 10,
    max_consecutive: 3,
    seal_rate: 80,
    broken_rate: 20,
    up5_count: null,
    down5_count: null,
    up_count: 3000,
    down_count: 2000,
    total_amount: 1.8e12,
    yesterday_limit_today_avg: 1.2,
    ...overrides,
  } as Sentiment
}

function renderPanel(s: Sentiment) {
  return render(<SentimentPanel sentiment={s} turnover={null} />)
}

function ratioMeters() {
  return document.querySelectorAll('[data-meter="seal"], [data-meter="broken"]')
}

test('A04：涨停 40、炸板缺、两率缺时不渲染比例条', () => {
  renderPanel(sentiment({ limit_up_count: 40, broken_count: null, seal_rate: null, broken_rate: null }))
  expect(ratioMeters()).toHaveLength(0)
  expect(screen.queryByText('80.00%')).toBeNull()
})

test('A04：全部缺失不渲染比例条', () => {
  renderPanel(
    sentiment({
      limit_up_count: null,
      broken_count: null,
      seal_rate: null,
      broken_rate: null,
      limit_down_count: null,
      max_consecutive: null,
      up_count: null,
      down_count: null,
      total_amount: null,
      yesterday_limit_today_avg: null,
    }),
  )
  expect(ratioMeters()).toHaveLength(0)
})

test('A04：计数与比率完整时保留原有两条比例条和精确数值', () => {
  renderPanel(sentiment({ limit_up_count: 40, broken_count: 10, seal_rate: 80, broken_rate: 20 }))
  expect(ratioMeters()).toHaveLength(2)
  const seal = document.querySelector<HTMLElement>('[data-meter-fill="seal"]')
  const broken = document.querySelector<HTMLElement>('[data-meter-fill="broken"]')
  expect(seal?.style.width).toBe('80%')
  expect(broken?.style.width).toBe('20%')
  expect(screen.getByText('80.00%')).toBeTruthy()
  expect(screen.getByText('20.00%')).toBeTruthy()
})

test('A04：有效比率为 0 时仍展示比例条（不当作缺失）', () => {
  renderPanel(sentiment({ limit_up_count: 0, broken_count: 10, seal_rate: 0, broken_rate: 100 }))
  expect(ratioMeters()).toHaveLength(2)
  const seal = document.querySelector<HTMLElement>('[data-meter-fill="seal"]')
  const broken = document.querySelector<HTMLElement>('[data-meter-fill="broken"]')
  expect(seal?.style.width).toBe('0%')
  expect(broken?.style.width).toBe('100%')
  expect(screen.getByText('0.00%')).toBeTruthy()
  expect(screen.getByText('100.00%')).toBeTruthy()
})

test('A04：比率存在但依赖计数缺失时仍隐藏比例条', () => {
  renderPanel(sentiment({ limit_up_count: 40, broken_count: null, seal_rate: 50, broken_rate: 50 }))
  expect(ratioMeters()).toHaveLength(0)
  expect(screen.getAllByText('50.00%')).toHaveLength(2)
})
