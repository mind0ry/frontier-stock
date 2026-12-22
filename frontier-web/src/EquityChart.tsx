// 모의 계좌 평가액과 벤치마크를 함께 그리는 선 그래프. 마우스·방향키로 날짜별 값을 보고, 표로도 볼 수 있다.
import { useEffect, useRef, useState } from 'react'
import type { EquityPoint } from './api'
import { linePath, ticks } from './chart'
import { money } from './format'

const HEIGHT = 220
const PAD = { top: 10, right: 12, bottom: 24, left: 64 }
const compact = new Intl.NumberFormat('ko-KR', { notation: 'compact', maximumFractionDigits: 2 })

export function EquityChart({ points, currency }: { points: EquityPoint[]; currency: string }) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(600)
  const [active, setActive] = useState<number | null>(null)

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(entry.contentRect.width, 240)))
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])

  const equity = points.map((p) => Number(p.equity))
  const benchmark = points.map((p) => (p.benchmark_equity === null ? null : Number(p.benchmark_equity)))
  const all = [...equity, ...benchmark.filter((v) => v !== null)]
  const yTicks = ticks(Math.min(...all), Math.max(...all))
  const [low, high] = [yTicks[0], yTicks[yTicks.length - 1]]
  const last = points.length - 1
  const x = (i: number) => PAD.left + (i / Math.max(last, 1)) * (width - PAD.left - PAD.right)
  const y = (v: number) => PAD.top + ((high - v) / (high - low)) * (HEIGHT - PAD.top - PAD.bottom)
  const index = active === null ? null : Math.min(active, last)
  const hasBenchmark = benchmark.some((v) => v !== null)

  const move = (clientX: number, left: number) => {
    const ratio = (clientX - left - PAD.left) / (width - PAD.left - PAD.right)
    setActive(Math.min(last, Math.max(0, Math.round(ratio * last))))
  }

  return (
    <div className="chart" ref={box}>
      <div className="legend">
        <span><i className="key s1" />계좌</span>
        {hasBenchmark && <span><i className="key s2" />단순 보유(비교 기준)</span>}
      </div>
      <svg
        width={width} height={HEIGHT} tabIndex={0} role="img"
        aria-label={`평가액 추이. ${points[0].date}부터 ${points[last].date}까지. 좌우 방향키로 날짜를 옮깁니다.`}
        onPointerMove={(e) => move(e.clientX, e.currentTarget.getBoundingClientRect().left)}
        onPointerLeave={() => setActive(null)}
        onBlur={() => setActive(null)}
        onKeyDown={(e) => {
          const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
          if (!step) return
          e.preventDefault()
          setActive(Math.min(last, Math.max(0, (index ?? last + (step < 0 ? 1 : 0)) + step)))
        }}
      >
        {yTicks.map((v) => (
          <g key={v}>
            <line className="grid" x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} />
            <text x={PAD.left - 8} y={y(v) + 4} textAnchor="end">{compact.format(v)}</text>
          </g>
        ))}
        <text x={x(0)} y={HEIGHT - 6}>{points[0].date}</text>
        {last > 0 && <text x={x(last)} y={HEIGHT - 6} textAnchor="end">{points[last].date}</text>}
        {index !== null && <line className="cross" x1={x(index)} x2={x(index)} y1={PAD.top} y2={HEIGHT - PAD.bottom} />}
        <path className="line s2" d={linePath(benchmark, x, y)} />
        <path className="line s1" d={linePath(equity, x, y)} />
        {index !== null && benchmark[index] !== null && <circle className="dot s2" r={4} cx={x(index)} cy={y(benchmark[index])} />}
        <circle className="dot s1" r={4} cx={x(index ?? last)} cy={y(equity[index ?? last])} />
      </svg>
      {index !== null && (
        <div className="tip" style={x(index) > width / 2 ? { right: width - x(index) + 10 } : { left: x(index) + 10 }}>
          <div>{points[index].date}</div>
          <div><i className="key s1" /><b>{money(points[index].equity, currency)}</b> 계좌</div>
          {benchmark[index] !== null && (
            <div><i className="key s2" /><b>{money(points[index].benchmark_equity, currency)}</b> 단순 보유</div>
          )}
        </div>
      )}
      <details>
        <summary>표로 보기</summary>
        <div className="scroll">
          <table>
            <thead><tr><th>날짜</th><th className="num">계좌</th><th className="num">단순 보유</th></tr></thead>
            <tbody>
              {points.toReversed().map((p) => (
                <tr key={p.date}>
                  <td>{p.date}</td><td className="num">{money(p.equity, currency)}</td>
                  <td className="num">{money(p.benchmark_equity, currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  )
}
