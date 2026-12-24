// 표시 형식과 그래프 계산 테스트.
import { expect, test } from 'vitest'
import { inRange, linePath, profits, profitSeries, ticks } from '../src/chart'
import { label, money, percent, safeUrl, scheduleText, signedMoney, time } from '../src/format'
import { describe as describeLog } from '../src/control'
import { checkWeights, STYLES } from '../src/allocation'
import { learned, whenToBuy } from '../src/issues'
import { lossUsed, planText } from '../src/daytrade'
import { steady, verdict } from '../src/research'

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

test('비용을 빼고 남아야 사는 조건이다', () => {
  expect(verdict({ status: 'confirmed', direction: 'up', net_return: 0.004 })).toBe('buy')
  expect(verdict({ status: 'confirmed', direction: 'up', net_return: -0.001 })).toBe('cost')
  expect(verdict({ status: 'confirmed', direction: 'down', net_return: null })).toBe('avoid')
  expect(verdict({ status: 'refuted', direction: 'up', net_return: null })).toBe('unclear')
  expect(verdict({ status: 'insufficient', direction: null, net_return: null })).toBe('none')
  expect(steady({ direction: 'down', by_year: { 2021: -0.01, 2022: 0.002, 2023: -0.03 } })).toEqual([2, 3])
})

test('이슈를 어떤 장에서 사는지', () => {
  expect(whenToBuy({ grade_now: 'confirmed', size: 1, works_in: { up: true, down: true } })).toBe('언제나')
  expect(whenToBuy({ grade_now: 'trial', size: 1, works_in: { up: true, down: false } })).toBe('상승장만')
  expect(whenToBuy({ grade_now: 'avoid', size: 0, works_in: { up: true, down: true } })).toBe('–')
  expect(whenToBuy({ grade_now: 'confirmed', size: 0, works_in: { up: true, down: true } })).toBe('쉬는 중')
  expect(learned({ change: 'shrunk', size: 0.42 })).toBe('더 적게 (0.4배)')
  expect(learned({ change: null, size: 1 })).toBe('그대로')
})

test('단타가 왜 이 규칙과 금액을 쓰는지 말한다', () => {
  expect(planText({ reason: 'learning', size: 0.5, days: 3 })).toContain('절반만')
  expect(planText({ reason: 'switched', size: 1, days: 30 })).toBe('모의매매 30일 학습, 더 나은 규칙으로 바꿈')
  expect(planText({ reason: 'kept', size: 0.25, days: 30 })).toContain('25%로 줄임')
  expect(planText({ reason: 'stopped', size: 0, days: 30 })).toContain('쉽니다')
})

test('투자 비율의 남는 현금과 저장할 수 없는 이유', () => {
  for (const w of Object.values(STYLES)) expect(checkWeights(w).problem).toBeNull()
  expect(checkWeights({ issue: 50, market_pick: 25, day_trade: 15 }).cash).toBe(10)
  expect(checkWeights({ issue: 50, market_pick: 48, day_trade: 0 }).problem).toContain('현금')
  expect(checkWeights({ issue: 0, market_pick: 0, day_trade: 31 }).problem).toContain('단타')
  expect(checkWeights({ issue: 0, market_pick: 0, day_trade: 0 }).problem).toContain('한 가지')
  expect(checkWeights({ issue: NaN, market_pick: 40, day_trade: 10 }).problem).toContain('정수')
})

test('하루 손실 한도를 얼마나 썼는지 0~1로 낸다', () => {
  expect(lossUsed('-15000', '30000')).toBe(0.5)
  expect(lossUsed('4300', '30000')).toBe(0)
  expect(lossUsed('-45000', '30000')).toBe(1)
  expect(lossUsed('0', '0')).toBe(0)
})

test('바꾼 기록을 읽기 쉬운 말로 적는다', () => {
  expect(describeLog({ action: 'reserve', detail: { account_id: 'a', amount: '500000' } })).toBe('500,000')
  expect(describeLog({ action: 'reserve', detail: { amount: '0' } })).toBe('해제')
  expect(describeLog({ action: 'withdrawals', detail: { amount: null } })).toBe('잡아 둔 금액 전부')
  expect(describeLog({ action: 'notifications', detail: { muted: ['news', 'jobs'] } })).toBe('끈 알림 2종류')
  expect(describeLog({ action: 'schedule', detail: { id: 'market-bars', enabled: false } })).toBe('market-bars 끔')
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
