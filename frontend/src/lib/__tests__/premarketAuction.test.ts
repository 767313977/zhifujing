import { describe, expect, it } from 'vitest'
import {
  QUALITY_LABEL,
  acceptanceRatio,
  coverageText,
  effectiveCoverage,
  fmtPp,
  openObservationText,
  prevStatusText,
  qualityTone,
  reasonText,
} from '../premarketAuction'

describe('竞价承接口径（ZFJ-PREMARKET-AUCTION-MIGRATION-R1）', () => {
  it('承接变化率 = (09:31 观测价 ÷ 09:25 竞价价 − 1) × 100%，保留两位', () => {
    expect(acceptanceRatio(109, 112.5)).toBe(3.21)
    expect(acceptanceRatio(42.8, 42.1)).toBe(-1.64)
    expect(acceptanceRatio(100, 100)).toBe(0)
  })

  it('任一价格缺失/非正/非有限时返回 null，绝不写 0 或 -100%', () => {
    expect(acceptanceRatio(null, 112.5)).toBeNull()
    expect(acceptanceRatio(109, null)).toBeNull()
    expect(acceptanceRatio(0, 112.5)).toBeNull()
    expect(acceptanceRatio(109, 0)).toBeNull()
    expect(acceptanceRatio(-1, 112.5)).toBeNull()
    expect(acceptanceRatio(Number.NaN, 112.5)).toBeNull()
    expect(acceptanceRatio(109, Number.POSITIVE_INFINITY)).toBeNull()
  })

  it('有效报价覆盖率 = 有效竞价价只数 ÷ 快照行数；分母 0/缺值显示未知', () => {
    expect(effectiveCoverage(5180, 5200)).toBe(99.6)
    expect(effectiveCoverage(0, 5200)).toBe(0)
    expect(effectiveCoverage(1, 0)).toBeNull()
    expect(effectiveCoverage(null, 5200)).toBeNull()
    expect(effectiveCoverage(1, null)).toBeNull()
    expect(effectiveCoverage(Number.NaN, 5200)).toBeNull()
  })

  it('覆盖率未知显示「—」，不显示 0%', () => {
    expect(coverageText(null, null)).toBe('—')
    expect(coverageText(Number.NaN, 'FULL')).toBe('—')
    expect(coverageText(0.98, 'PARTIAL')).toBe('98.0%（PARTIAL）')
    expect(coverageText(1, 'FULL')).toBe('100.0%（FULL）')
  })

  it('09:31 缺失与未到分别给出真实状态', () => {
    expect(openObservationText('VALID')).toBeNull()
    expect(openObservationText('PENDING')).toBe('待观察（9:31 尚未到达）')
    expect(openObservationText('NO_QUOTE')).toBe('开盘观测数据缺失')
    expect(openObservationText('FRAME_MISSING')).toBe('开盘观测数据缺失')
    expect(openObservationText('SOURCE_TIME_UNKNOWN')).toBe('开盘观测数据缺失')
    expect(openObservationText('INCOMPLETE')).toBe('开盘观测数据缺失')
  })

  it('百分点差值保留两位并带符号；缺值为「—」', () => {
    expect(fmtPp(3.5)).toBe('+3.50pp')
    expect(fmtPp(-1.7)).toBe('-1.70pp')
    expect(fmtPp(0)).toBe('0.00pp')
    expect(fmtPp(null)).toBe('—')
    expect(fmtPp(Number.NaN)).toBe('—')
  })

  it('昨日属性、质量文案与原因码可追溯', () => {
    expect(prevStatusText('limit_up', 3)).toBe('3板')
    expect(prevStatusText('limit_up', null)).toBe('涨停')
    expect(prevStatusText('broken', null)).toBe('炸板')
    expect(prevStatusText('failed_relay', 3)).toBe('断板（3板）')
    expect(prevStatusText(null, null)).toBe('—')
    expect(QUALITY_LABEL.VALID).toBe('帧级完整')
    expect(QUALITY_LABEL.PENDING).toBe('待观察')
    expect(reasonText('NO_POST_OPEN_QUOTE')).toBe('没有 0931 开盘后报价')
    expect(reasonText('UNKNOWN_CODE')).toBe('UNKNOWN_CODE')
    expect(qualityTone('VALID')).toBe('text-up')
    expect(qualityTone('PENDING')).toBe('text-warn')
    expect(qualityTone('NO_QUOTE')).toBe('text-danger')
  })
})
