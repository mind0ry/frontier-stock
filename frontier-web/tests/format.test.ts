// 표시 형식과 그래프 계산 테스트.
import { expect, test } from 'vitest'
import { linePath, ticks } from '../src/chart'
import { label, money, percent, safeUrl, time } from '../src/format'

test('금액과 비율', () => {
  expect(money('1234567.89', 'KRW')).toBe('1,234,568원')
  expect(money('-1234.5', 'USD')).toBe('-$1,234.50')
  expect(money(null, 'KRW')).toBe('–')
  expect([percent('0.0123'), percent(-0.05), percent(0), percent(0.667, false), percent(null)]).toEqual(['+1.23%', '-5.00%', '0.00%', '67%', '–'])
})

test('시각은 브라우저 위치와 상관없이 한국 시간', () => {
  expect(time('2026-12-21T15:30:00Z')).toContain('22')
  expect(time('2026-12-21T15:30:00Z')).toContain('00:30')
  expect(time('2026-12-21T15:30:00Z', true)).not.toContain(':')
})

test('외부 주소는 http(s)만 링크로 쓴다', () => {
  expect(safeUrl('https://a.b/c')).toBe('https://a.b/c')
  expect(safeUrl('javascript:alert(1)')).toBeUndefined()
  expect(label('unknown_code')).toBe('unknown_code')
})

test('눈금은 값 범위를 덮는다', () => {
  for (const [min, max] of [[9_800_000, 10_450_000], [100, 100], [0, 0], [-5, 3], [0.1, 0.35]]) {
    const t = ticks(min, max)
    expect(t[0]).toBeLessThanOrEqual(min)
    expect(t[t.length - 1]).toBeGreaterThanOrEqual(max)
    expect(t.length).toBeGreaterThan(1)
    expect(t.length).toBeLessThan(9)
  }
})

test('값이 없는 구간에서 선이 끊긴다', () => {
  expect(linePath([1, 2, null, 3], (i) => i, (v) => v)).toBe('M0.0,1.0L1.0,2.0M3.0,3.0')
})
