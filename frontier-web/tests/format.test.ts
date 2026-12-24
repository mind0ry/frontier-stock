// 표시 형식과 그래프 계산 테스트.
import { expect, test } from 'vitest'
import { inRange, linePath, profits, profitSeries, ticks } from '../src/chart'
import { label, money, percent, safeUrl, signedMoney, time } from '../src/format'
import { scheduleText } from '../src/insights'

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

const point = (date: string, equity: number, benchmark: number | null = null) =>
  ({ date, equity: String(equity), benchmark_equity: benchmark === null ? null : String(benchmark) })

test('손익 금액의 부호', () => {
  expect([signedMoney(1500, 'KRW'), signedMoney('-1500', 'KRW'), signedMoney(-0.4, 'KRW'), signedMoney(-2.5, 'USD')]).toEqual(['+1,500원', '-1,500원', '0원', '-$2.50'])
})

test('기간은 시작일의 기록이 없으면 직전 기록부터', () => {
  const points = ['2026-01-30', '2026-02-27', '2026-03-02', '2026-03-31'].map((d) => point(d, 1))
  // 3월 31일의 한 달 전은 2월 28일
  expect(inRange(points, 1).map((p) => p.date)).toEqual(['2026-02-27', '2026-03-02', '2026-03-31'])
  expect(inRange(points, 12)).toHaveLength(4)
  expect(inRange(points, null)).toHaveLength(4)
  expect(inRange([], 1)).toEqual([])
})

test('전체는 시작 자본, 일부 기간은 첫 기록이 기준', () => {
  const points = [point('2026-01-01', 110, 100), point('2026-01-02', 121, 120)]
  const whole = profitSeries(points, 100)
  expect(whole.amount).toEqual({ account: [10, 21], benchmark: [0, 20] })
  const part = profitSeries(points, null)
  expect(part.rate.account[1]).toBeCloseTo(0.1)
  expect(part.rate.benchmark[0]).toBeCloseTo(0)
  expect(part.rate.benchmark[1]).toBeCloseTo(0.2)
})

test('일정이 도는 때를 한 줄로 적는다', () => {
  const base = { weekdays: [0, 1, 2, 3, 4], local_time: '08:00', calendar: 'XKRX' }
  expect(scheduleText({ ...base, repeat_minutes: 15, until_time: '18:30' })).toBe('평일 08:00~18:30 15분마다 (거래일만)')
  expect(scheduleText({ ...base, weekdays: [5], calendar: null })).toBe('토 08:00')
})

test('대상 종목이 없는 계좌는 시장 ETF와 비교한다', () => {
  const points = [{ date: '2026-01-01', equity: '100', benchmark_equity: null }, { date: '2026-01-02', equity: '110', benchmark_equity: null, market_return: '0' },
    { date: '2026-01-03', equity: '121', benchmark_equity: null, market_return: '0.05' }]
  const { kind, amount } = profitSeries(points, 100)
  expect(kind).toBe('market')
  expect(amount.benchmark[0]).toBeNull()
  expect(amount.benchmark[1]).toBeCloseTo(10)
  expect(amount.benchmark[2]).toBeCloseTo(15.5)
  expect(profitSeries([{ date: '2026-01-01', equity: '100', benchmark_equity: '100', market_return: '0.1' }], null).kind).toBe('holding')
})

test('출금은 손실로 보이지 않는다', () => {
  // 100에서 110이 된 뒤 55를 빼고, 남은 55가 다시 10% 오른다
  const points = [{ ...point('2026-01-01', 100), withdrawn: '0', adjusted_equity: '100' }, { ...point('2026-01-02', 55), withdrawn: '55', adjusted_equity: '110' },
    { ...point('2026-01-03', 60.5), withdrawn: '55', adjusted_equity: '121' }]
  const { rate, amount } = profitSeries(points, 100)
  expect(rate.account[1]).toBeCloseTo(0.1)
  expect(rate.account[2]).toBeCloseTo(0.21)
  expect(amount.account).toEqual([0, 10, 15.5])
  expect(profits(points, 100, false).map((p) => p.value)).toEqual([0, 10, 5.5])
})

test('일별·월별 손익의 합은 기간 손익과 같다', () => {
  const points = [point('2026-01-30', 100), point('2026-01-31', 90), point('2026-02-01', 120), point('2026-02-02', 125)]
  expect(profits(points, null, false).map((p) => p.value)).toEqual([-10, 30, 5])
  expect(profits(points, null, true)).toEqual([{ label: '2026-01', value: -10 }, { label: '2026-02', value: 35 }])
  expect(profits(points, 95, true)[0]).toEqual({ label: '2026-01', value: -5 })
})
