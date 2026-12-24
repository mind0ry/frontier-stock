// 수익 그래프 계산(그리기와 분리해 테스트): 눈금, 끊긴 선, 기간 자르기, 수익률 환산, 일별·월별 손익.
import type { EquityPoint } from './api'

/** min~max를 덮는 보기 좋은 눈금 (1·2·5의 배수, 약 4칸) */
export function ticks(min: number, max: number): number[] {
  const span = max - min || Math.abs(max) * 0.02 || 1
  const power = 10 ** Math.floor(Math.log10(span / 4))
  const step = [1, 2, 5, 10].map((n) => n * power).find((s) => span / s <= 5)!
  const first = Math.floor(min / step)
  const last = Math.max(Math.ceil(max / step), first + 1)
  return Array.from({ length: last - first + 1 }, (_, i) => (first + i) * step)
}

/** null에서 선을 끊는 SVG path */
export function linePath(values: (number | null)[], x: (i: number) => number, y: (v: number) => number): string {
  let path = ''
  values.forEach((value, i) => {
    if (value === null) return
    const move = i === 0 || values[i - 1] === null
    path += `${move ? 'M' : 'L'}${x(i).toFixed(1)},${y(value).toFixed(1)}`
  })
  return path
}

/** 마지막 기록일에서 months개월 전부터의 기록. null이면 전체. 그날 기록이 없으면 직전 기록을 시작점으로 쓴다. */
export function inRange(points: EquityPoint[], months: number | null): EquityPoint[] {
  if (months === null || points.length === 0) return points
  const [year, month, day] = points[points.length - 1].date.split('-').map(Number)
  // 31일처럼 없는 날짜는 그 달의 마지막 날로 맞춘다
  const lastDay = new Date(Date.UTC(year, month - months, 0)).getUTCDate()
  const cutoff = new Date(Date.UTC(year, month - 1 - months, Math.min(day, lastDay))).toISOString().slice(0, 10)
  const start = points.findLastIndex((p) => p.date <= cutoff)
  return points.slice(Math.max(start, 0))
}

export interface Series {
  account: number[]
  benchmark: (number | null)[]
}

/** 비교 기준의 종류: 대상 종목을 그냥 들고 있었을 때, 또는 시장 ETF */
export type BenchmarkKind = 'holding' | 'market'

/** 번 돈을 셀 때의 평가액: 출금한 돈도 내 돈이므로 더한다 */
const kept = (p: EquityPoint) => Number(p.equity) + Number(p.withdrawn ?? 0)
/** 수익률을 셀 때의 평가액: 출금하지 않았다면의 값이라 출금해도 끊기지 않는다 */
export const undisturbed = (p: EquityPoint) => Number(p.adjusted_equity ?? p.equity)

/**
 * 기준 금액 대비 손익 금액과 수익률. initial(시작 자본)을 주면 그 값이, 없으면 첫 기록이 기준이다.
 * 기간 중간부터 볼 때 비교 기준은 처음 값이 있는 날에 계좌와 같은 위치에서 출발시킨다.
 */
export function profitSeries(points: EquityPoint[], initial: number | null): { base: number; amount: Series; rate: Series; kind: BenchmarkKind } {
  const equity = points.map(undisturbed)
  const owned = points.map(kept)
  let raw = points.map((p) => (p.benchmark_equity === null ? null : Number(p.benchmark_equity)))
  let kind: BenchmarkKind = 'holding'
  // 대상 종목이 정해져 있지 않은 계좌(전 종목 규칙)는 시장 ETF와 비교한다. 처음 값이 있는 날의 계좌 평가액에서 출발시킨다
  const market = points.map((p) => (p.market_return == null ? null : 1 + Number(p.market_return)))
  const from = market.findIndex((v) => v !== null)
  if (raw.every((v) => v === null) && from >= 0) {
    raw = market.map((v) => (v === null ? null : (equity[from] * v) / market[from]!))
    kind = 'market'
  }
  const base = initial ?? equity[0]
  const first = raw.findIndex((v) => v !== null)
  const scale = initial !== null || first < 0 ? 1 : equity[first] / raw[first]!
  const moneyBase = initial ?? owned[0]
  const benchmark = raw.map((v) => (v === null ? null : v * scale - base))
  const amount = { account: owned.map((v) => v - moneyBase), benchmark }
  return {
    base, amount, kind,
    rate: { account: equity.map((v) => v / base - 1), benchmark: benchmark.map((v) => (v === null ? null : v / base)) },
  }
}

export interface Profit {
  label: string
  value: number
}

/** 직전 기록과의 차이. monthly면 달별로 합친다. 첫 기록은 initial이 있을 때만 시작 자본과 비교한다. */
export function profits(points: EquityPoint[], initial: number | null, monthly: boolean): Profit[] {
  const result: Profit[] = []
  points.forEach((point, i) => {
    const before = i > 0 ? kept(points[i - 1]) : initial
    if (before === null) return
    const label = monthly ? point.date.slice(0, 7) : point.date
    const value = kept(point) - before
    const last = result[result.length - 1]
    if (last?.label === label) last.value += value
    else result.push({ label, value })
  })
  return result
}
