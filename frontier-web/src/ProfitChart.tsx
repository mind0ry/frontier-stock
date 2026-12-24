// 수익 그래프: 기간·단위 선택, 누적 수익 선(비교 기준 포함), 일별·월별 손익 막대, 표. 마우스와 방향키로 날짜별 값을 본다. 목록용 작은 선(Sparkline)도 있다.
import { type KeyboardEvent, type PointerEvent, useEffect, useRef, useState } from 'react'
import type { EquityPoint } from './api'
import { inRange, linePath, profits, profitSeries, ticks, undisturbed } from './chart'
import { money, percent, signedMoney } from './format'
import { Change, Segmented } from './ui'

const PAD = { top: 12, right: 14, bottom: 26, left: 62 }
const LINE_HEIGHT = 230
const BAR_HEIGHT = 140
const LEGEND_HEIGHT = 22
/** 막대가 이보다 많아지면 달별로 합친다 */
const MAX_DAILY_BARS = 70
const compact = new Intl.NumberFormat('ko-KR', { notation: 'compact', maximumFractionDigits: 2 })

const RANGES = { '1': '1개월', '3': '3개월', '6': '6개월', '12': '1년', all: '전체' }
const UNITS = { rate: '수익률', amount: '금액' }

function useSize() {
  const ref = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ width: 600, height: LINE_HEIGHT })
  useEffect(() => {
    const observer = new ResizeObserver(([{ contentRect: r }]) => setSize({ width: Math.max(r.width, 240), height: r.height }))
    observer.observe(ref.current!)
    return () => observer.disconnect()
  }, [])
  return [ref, size] as const
}

export const percentAxis = (v: number, step: number) => `${(v * 100 || 0).toFixed(step < 0.001 ? 2 : step < 0.01 ? 1 : 0)}%`

/** 마우스 위치나 방향키로 고른 항목 번호. at은 화면 x좌표를 번호로 바꾼다. */
function useCursor(count: number, at: (x: number) => number) {
  const [active, setActive] = useState<number | null>(null)
  const clamp = (i: number) => Math.min(count - 1, Math.max(0, i))
  const index = active === null ? null : clamp(active)
  return [index, {
    tabIndex: 0,
    role: 'img',
    onPointerMove: (e: PointerEvent<SVGSVGElement>) => setActive(clamp(at(e.clientX - e.currentTarget.getBoundingClientRect().left))),
    onPointerLeave: () => setActive(null),
    onBlur: () => setActive(null),
    onKeyDown: (e: KeyboardEvent) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
      if (!step) return
      e.preventDefault()
      setActive(clamp((index ?? (step < 0 ? count : count - 2)) + step))
    },
  }] as const
}

const tipSide = (x: number, width: number) => (x > width / 2 ? { right: width - x + 12 } : { left: x + 12 })

export function ProfitChart({ points, currency, initial }: { points: EquityPoint[]; currency: string; initial: number }) {
  const [range, setRange] = useState<keyof typeof RANGES>('3')
  const [unit, setUnit] = useState<keyof typeof UNITS>('rate')
  const shown = inRange(points, range === 'all' ? null : Number(range))
  // 전체 기간은 시작 자본, 나머지는 기간의 첫 기록이 기준
  const start = range === 'all' ? initial : null
  const { amount, rate, kind } = profitSeries(shown, start)
  const versus = kind === 'market' ? '시장 ETF' : '단순 보유'
  const last = shown.length - 1
  const benchmark = rate.benchmark[last]
  const monthly = shown.length > MAX_DAILY_BARS
  const bars = profits(shown, start, monthly)

  return (
    <>
      <div className="controls">
        <Segmented label="기간" options={RANGES} value={range} onChange={setRange} />
        <Segmented label="단위" options={UNITS} value={unit} onChange={setUnit} />
      </div>
      <div className="summary">
        <span className="muted">{range === 'all' ? '시작 자본 대비' : `최근 ${RANGES[range]}`}</span>
        <b><Change value={rate.account[last]}>{percent(rate.account[last])}</Change></b>
        <Change value={amount.account[last]}>{signedMoney(amount.account[last], currency)}</Change>
        {benchmark !== null && <span className="muted">{versus} {percent(benchmark)}</span>}
      </div>
      <LineChart points={shown} series={unit === 'rate' ? rate : amount} versus={versus}
        axis={unit === 'rate' ? percentAxis : (v) => compact.format(v || 0)}
        value={unit === 'rate' ? (v) => percent(v) : (v) => signedMoney(v, currency)} />
      {bars.length > 0 && (
        <>
          <h3>{monthly ? '월별 손익' : '일별 손익'} <span className="muted">{monthly ? '달마다 합친 금액' : '직전 기록 대비'}</span></h3>
          <BarChart bars={bars} currency={currency} name={monthly ? '월별 손익' : '일별 손익'} />
        </>
      )}
      <details>
        <summary>표로 보기</summary>
        <div className="scroll">
          <table>
            <thead><tr><th>날짜</th><th className="num">평가액</th><th className="num">손익</th><th className="num">수익률</th><th className="num">{versus}</th></tr></thead>
            <tbody>
              {shown.map((p, i) => (
                <tr key={p.date}>
                  <td>{p.date}</td><td className="num">{money(p.equity, currency)}</td>
                  <td className="num"><Change value={amount.account[i]}>{signedMoney(amount.account[i], currency)}</Change></td>
                  <td className="num"><Change value={rate.account[i]}>{percent(rate.account[i])}</Change></td>
                  <td className="num">{percent(rate.benchmark[i])}</td>
                </tr>
              )).reverse()}
            </tbody>
          </table>
        </div>
      </details>
    </>
  )
}

/** fill이면 부모의 남은 높이를 채운다(상황판용). */
export function LineChart({ points, series, axis, value, fill = false, versus = '단순 보유' }: {
  points: EquityPoint[]
  series: { account: number[]; benchmark: (number | null)[] }
  axis: (v: number, step: number) => string
  value: (v: number) => string
  fill?: boolean
  /** 비교 기준의 이름 */
  versus?: string
}) {
  const [box, size] = useSize()
  const width = size.width
  const height = fill ? Math.max(size.height - LEGEND_HEIGHT, 100) : LINE_HEIGHT
  const { account, benchmark } = series
  const all = [0, ...account, ...benchmark.filter((v) => v !== null)]
  const yTicks = ticks(Math.min(...all), Math.max(...all))
  const [low, high] = [yTicks[0], yTicks[yTicks.length - 1]]
  const last = points.length - 1
  const inner = width - PAD.left - PAD.right
  const x = (i: number) => PAD.left + (i / Math.max(last, 1)) * inner
  const y = (v: number) => PAD.top + ((high - v) / (high - low)) * (height - PAD.top - PAD.bottom)
  const [index, handlers] = useCursor(points.length, (px) => Math.round(((px - PAD.left) / inner) * last))
  const line = linePath(account, x, y)
  const middle = Math.round(last / 2)

  return (
    <div className={fill ? 'chart fill' : 'chart'} ref={box}>
      <div className="legend">
        <span><i className="key account" />계좌</span>
        {benchmark.some((v) => v !== null) && <span><i className="key benchmark" />{versus}(비교 기준)</span>}
      </div>
      <svg width={width} height={height} {...handlers}
        aria-label={`누적 수익. ${points[0].date}부터 ${points[last].date}까지, 마지막 값 ${value(account[last])}. 좌우 방향키로 날짜를 옮깁니다.`}>
        {yTicks.map((v, i) => (
          <g key={i}>
            <line className={Math.abs(v) < 1e-9 ? 'zero' : 'grid'} x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} />
            <text x={PAD.left - 10} y={y(v) + 4} textAnchor="end">{axis(v, yTicks[1] - yTicks[0])}</text>
          </g>
        ))}
        <text x={x(0)} y={height - 6}>{points[0].date}</text>
        {width > 420 && last > 3 && <text x={x(middle)} y={height - 6} textAnchor="middle">{points[middle].date}</text>}
        {last > 0 && <text x={x(last)} y={height - 6} textAnchor="end">{points[last].date}</text>}
        {last > 0 && <path className="area" d={`${line}L${x(last)},${y(0)}L${x(0)},${y(0)}Z`} />}
        {index !== null && <line className="cross" x1={x(index)} x2={x(index)} y1={PAD.top} y2={height - PAD.bottom} />}
        <path className="line benchmark" d={linePath(benchmark, x, y)} />
        <path className="line account" d={line} />
        {index !== null && benchmark[index] !== null && <circle className="dot benchmark" r={4} cx={x(index)} cy={y(benchmark[index])} />}
        <circle className="dot account" r={4} cx={x(index ?? last)} cy={y(account[index ?? last])} />
      </svg>
      {index !== null && (
        <div className="tip" style={tipSide(x(index), width)}>
          <div>{points[index].date}</div>
          <div><i className="key account" /><b>{value(account[index])}</b> 계좌</div>
          {benchmark[index] !== null && <div><i className="key benchmark" /><b>{value(benchmark[index])}</b> {versus}</div>}
        </div>
      )}
    </div>
  )
}

function BarChart({ bars, currency, name }: { bars: { label: string; value: number }[]; currency: string; name: string }) {
  const [box, { width }] = useSize()
  const values = bars.map((b) => b.value)
  const yTicks = ticks(Math.min(0, ...values), Math.max(0, ...values))
  const [low, high] = [yTicks[0], yTicks[yTicks.length - 1]]
  const slot = (width - PAD.left - PAD.right) / bars.length
  const thick = Math.max(1, Math.min(24, slot - 2))
  const center = (i: number) => PAD.left + slot * (i + 0.5)
  const y = (v: number) => PAD.top + ((high - v) / (high - low)) * (BAR_HEIGHT - PAD.top - PAD.bottom)
  const [index, handlers] = useCursor(bars.length, (px) => Math.floor((px - PAD.left) / slot))

  // 0에 닿는 쪽은 각지고 값 쪽 끝만 둥근 막대
  const bar = (value: number, i: number) => {
    const [zero, end, left] = [y(0), y(value), center(i) - thick / 2]
    const r = Math.min(4, thick / 2, Math.abs(end - zero))
    const inward = value >= 0 ? r : -r
    return `M${left},${zero}V${end + inward}Q${left},${end} ${left + r},${end}H${left + thick - r}Q${left + thick},${end} ${left + thick},${end + inward}V${zero}Z`
  }

  return (
    <div className="chart" ref={box}>
      <svg width={width} height={BAR_HEIGHT} {...handlers}
        aria-label={`${name}. ${bars[0].label}부터 ${bars[bars.length - 1].label}까지. 좌우 방향키로 옮깁니다.`}>
        {yTicks.map((v, i) => (
          <g key={i}>
            <line className={Math.abs(v) < 1e-9 ? 'zero' : 'grid'} x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} />
            <text x={PAD.left - 10} y={y(v) + 4} textAnchor="end">{compact.format(v || 0)}</text>
          </g>
        ))}
        {bars.map((b, i) => (
          <path key={b.label} className={`bar ${b.value >= 0 ? 'up' : 'down'}${index !== null && index !== i ? ' dim' : ''}`} d={bar(b.value, i)} />
        ))}
        <text x={PAD.left} y={BAR_HEIGHT - 6}>{bars[0].label}</text>
        {bars.length > 1 && <text x={width - PAD.right} y={BAR_HEIGHT - 6} textAnchor="end">{bars[bars.length - 1].label}</text>}
      </svg>
      {index !== null && (
        <div className="tip" style={tipSide(center(index), width)}>
          <div>{bars[index].label}</div>
          <b>{signedMoney(bars[index].value, currency)}</b>
        </div>
      )}
    </div>
  )
}

/** 목록에 넣는 작은 추이 선. 값은 옆 칸의 숫자로 읽으므로 화면 낭독기에는 숨긴다. */
export function Sparkline({ points }: { points: EquityPoint[] }) {
  const values = points.map(undisturbed)
  const [low, high] = [Math.min(...values), Math.max(...values)]
  return (
    <svg className="spark" width={120} height={32} aria-hidden="true">
      <path className="line account" d={linePath(values, (i) => 2 + (i / (values.length - 1)) * 116, (v) => 29 - ((v - low) / (high - low || 1)) * 26)} />
    </svg>
  )
}
