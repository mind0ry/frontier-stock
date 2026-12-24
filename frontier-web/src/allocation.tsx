// 한 계좌를 투자방식(이슈 매매·단타·전 종목 규칙·현금)의 비율로 나눈 모습과, 비율을 정하는 입력. 개요·모의투자·설정 화면이 함께 쓴다.
import type { AllocationPart } from './api'
import { money, percent, signedMoney } from './format'
import { Change } from './ui'

export type Weights = { issue: number; day_trade: number; market_pick: number }
const METHODS: Record<keyof Weights, string> = { issue: '이슈 매매', day_trade: '단타', market_pick: '전 종목 규칙' }
export const STYLES: Record<string, Weights> = {
  안정: { issue: 30, day_trade: 5, market_pick: 25 }, 균형: { issue: 50, day_trade: 15, market_pick: 25 }, 적극: { issue: 60, day_trade: 25, market_pick: 10 },
}
// 서버(analytics allocation.py)의 한도와 같다
const MAX_DAY = 30, MIN_CASH = 5

/** 남는 현금 비율과, 저장할 수 없는 이유(없으면 null) */
export function checkWeights(w: Weights): { cash: number; problem: string | null } {
  const values = Object.values(w), cash = 100 - values.reduce((a, b) => a + b, 0)
  const problem = values.some((v) => !Number.isInteger(v) || v < 0) ? '비율은 0 이상의 정수로 적어 주세요.'
    : cash < MIN_CASH ? `현금이 ${MIN_CASH}% 이상 남아야 합니다.`
    : w.day_trade > MAX_DAY ? `단타는 ${MAX_DAY}%까지입니다.`
    : cash === 100 ? '한 가지 이상 투자해야 합니다.' : null
  return { cash, problem }
}

export function Allocation({ parts, currency }: { parts: AllocationPart[]; currency: string }) {
  return (
    <div className="scroll">
      <table className="allocation">
        <thead><tr><th>투자방식</th><th>지금 비율</th><th className="num">목표</th><th className="num">금액</th><th className="num">손익</th></tr></thead>
        <tbody>
          {parts.map((p) => (
            <tr key={p.key}>
              <td>{p.label}</td>
              <td><span className="share"><i style={{ width: `${Math.min(Math.max(Number(p.actual), 0), 100)}%` }} /></span> {percent(Number(p.actual) / 100, false)}</td>
              <td className="num muted">{p.weight}%</td>
              <td className="num">{money(p.value, currency)}</td>
              <td className="num">{p.profit === null ? '–' : <Change value={Number(p.profit)}>{signedMoney(p.profit, currency)}</Change>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function WeightInputs({ value, onChange }: { value: Weights; onChange: (next: Weights) => void }) {
  const { cash, problem } = checkWeights(value)
  return (
    <>
      <div className="form">
        {Object.entries(STYLES).map(([name, w]) => {
          const same = (Object.keys(w) as (keyof Weights)[]).every((k) => w[k] === value[k])
          return <button type="button" className="act" key={name} aria-pressed={same} onClick={() => onChange(w)}>{name}</button>
        })}
      </div>
      <div className="form">
        {(Object.keys(METHODS) as (keyof Weights)[]).map((key) => (
          <label className="weight" key={key}>{METHODS[key]}
            <input type="number" min={0} max={key === 'day_trade' ? MAX_DAY : 95} value={Number.isNaN(value[key]) ? '' : value[key]}
              onChange={(e) => onChange({ ...value, [key]: e.target.valueAsNumber })} />%
          </label>
        ))}
        <span className="muted">현금 {Number.isFinite(cash) ? cash : '–'}%</span>
      </div>
      {problem && <p className="error" role="alert">✕ {problem}</p>}
    </>
  )
}
