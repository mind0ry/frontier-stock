// 화면 3개: 투자 판단, 직원 업무, 뉴스·공시. 모두 조회 전용이다. 개요는 overview.tsx, 계좌 화면은 accounts.tsx, 비교·회의·학습은 insights.tsx에 있다.
import { useState } from 'react'
import type { Decision, Employee, EmployeeScore, Evaluation, News, Task } from './api'
import { label, percent, safeUrl, time } from './format'
import { Card, Load, Status, Stock, Synthetic, useGet, useNames } from './ui'

function Decisions({ limit }: { limit: number }) {
  const name = useNames()
  const { data: evaluations } = useGet<Evaluation[]>('/evaluations?limit=200')
  return (
    <Load<Decision[]> path={`/decisions?limit=${limit}`} empty="투자 판단이 없습니다.">
      {(items) => (
        <ul className="list">
          {items.map((d) => (
            <li key={d.id}>
              <div className="row">
                <b><Stock item={{ instrument_id: d.instrument_id, name: d.context_snapshot.data?.name }} /></b>
                <span>{label(d.action)}{d.quantity ? ` ${d.quantity.toLocaleString('ko-KR')}주` : ''}</span>
                <Status code={d.status} />
                {d.context_snapshot?.data?.synthetic && <Synthetic />}
                <span className="muted end">{d.as_of ? `과거 재생 · ${time(d.as_of)}` : time(d.created_at)}</span>
              </div>
              <p>{d.rationale}</p>
              <p className="muted">
                {name(d.employee_id)}
                {d.confidence !== null && ` · 확신도 ${percent(d.confidence, false)}`}
                {d.reviewer_id && ` · 검토 ${name(d.reviewer_id)}${d.review_note ? `: ${d.review_note}` : ''}`}
              </p>
              {evaluations?.filter((e) => e.decision_id === d.id && e.status === 'evaluated').map((e) => (
                <p className="muted" key={e.horizon_days}>
                  {e.horizon_days}일 뒤 가격 {percent(e.price_return)}
                  {e.market_return !== null && ` (시장 ${percent(e.market_return)})`}
                  {e.hit !== null && ` · ${e.hit ? '✓ 맞음' : '✕ 틀림'}`}
                </p>
              ))}
            </li>
          ))}
        </ul>
      )}
    </Load>
  )
}

export function DecisionsPage() {
  const name = useNames()
  return (
    <>
      <Card title="직원별 판단 성적" note="합성 데이터로 한 판단은 제외합니다. 건수가 적으면 우연일 수 있습니다.">
        <Load<{ employees: EmployeeScore[] }> path="/evaluations/summary">
          {({ employees }) => employees.length === 0 ? <p className="muted">아직 평가된 판단이 없습니다.</p> : (
            <div className="scroll">
              <table>
                <thead>
                  <tr><th>직원</th><th className="num">기간</th><th className="num">매수·매도 판단</th><th className="num">맞은 비율</th><th className="num">평균 수익률</th><th className="num">시장 대비</th></tr>
                </thead>
                <tbody>
                  {employees.map((e) => (
                    <tr key={`${e.employee_id}-${e.horizon_days}`}>
                      <td>{name(e.employee_id)}</td><td className="num">{e.horizon_days}일</td><td className="num">{e.directional}건</td>
                      <td className="num">{percent(e.hit_rate, false)}</td><td className="num">{percent(e.avg_directional_return)}</td>
                      <td className="num">{percent(e.avg_directional_excess_return)}{e.market_compared > 0 && ` (${e.market_compared}건)`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Load>
      </Card>
      <Card title="투자 판단"><Decisions limit={50} /></Card>
    </>
  )
}

export function TasksPage() {
  const name = useNames()
  const [employee, setEmployee] = useState('')
  return (
    <>
      <EmployeeFilter value={employee} onChange={setEmployee} />
      <Card title="직원 업무">
        <Load<Task[]> path={`/tasks?limit=50${employee && `&employee_id=${encodeURIComponent(employee)}`}`} empty="업무가 없습니다.">
          {(tasks) => (
            <ul className="list">
              {tasks.map((t) => (
                <li key={t.id}>
                  <div className="row">
                    <b>{t.title}</b><Status code={t.status} />
                    {t.run_mode === 'replay' && <span className="badge">과거 재현</span>}
                    <span className="muted end">{time(t.created_at)}</span>
                  </div>
                  <p className="muted">{name(t.employee_id)} · {label(t.origin)}</p>
                  {t.error && <p className="error">✕ {t.error}</p>}
                  {t.result && <details><summary>결과 보기</summary><p className="pre">{t.result}</p></details>}
                </li>
              ))}
            </ul>
          )}
        </Load>
      </Card>
    </>
  )
}

function EmployeeFilter({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const { data } = useGet<Employee[]>('/employees')
  return (
    <label className="filter">직원{' '}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">전체</option>
        {data?.map((e) => <option key={e.id} value={e.id}>{e.display_name}</option>)}
      </select>
    </label>
  )
}

export function NewsPage() {
  return (
    <Card title="뉴스·공시">
      <Load<News[]> path="/market/news?limit=100" empty="수집된 뉴스가 없습니다.">
        {(items) => (
          <ul className="list">
            {items.map((n) => (
              <li key={n.id}>
                <div className="row">
                  <a href={safeUrl(n.url)} target="_blank" rel="noreferrer">{n.title}</a>
                  {n.synthetic && <Synthetic />}
                  <span className="muted end">{time(n.published_at, n.date_only)}</span>
                </div>
                <p className="muted">
                  {[label(n.kind), n.category && label(n.category), n.publisher, n.instrument_ids.slice(0, 5).join(', ')].filter(Boolean).join(' · ')}
                </p>
              </li>
            ))}
          </ul>
        )}
      </Load>
    </Card>
  )
}
