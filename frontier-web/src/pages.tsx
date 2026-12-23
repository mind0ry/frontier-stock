// 화면 5개: 개요, 투자 판단, 직원 업무, 모의 계좌, 뉴스·공시. 모두 조회 전용이다.
import { useState } from 'react'
import type { Account, Decision, Employee, EmployeeScore, EquityPoint, Evaluation, ExecutionOverview, Job, News, Order, System, Task } from './api'
import { EquityChart } from './EquityChart'
import { label, money, percent, safeUrl, time } from './format'
import { Card, Load, Status, Synthetic, useGet } from './ui'

const SERVICES: Record<string, string> = { core: '업무·판단', analytics: '분석·수집', memory: '기억' }

function useNames() {
  const { data } = useGet<Employee[]>('/employees')
  return (id: string | null) => data?.find((e) => e.id === id)?.display_name ?? id ?? '–'
}

export function Overview() {
  return (
    <>
      <Card title="시스템 상태">
        <Load<System> path="/system">
          {(s) => (
            <>
              <ul className="tiles">
                {Object.entries(s.services).map(([name, ok]) => (
                  <li key={name}>
                    <span className="muted">{SERVICES[name] ?? name}</span>
                    <span className={`status ${ok ? 'good' : 'bad'}`}><i aria-hidden="true">{ok ? '✓' : '✕'}</i>{ok ? '정상' : '중단'}</span>
                  </li>
                ))}
                {['queued', 'running', 'failed'].map((code) => (
                  <li key={code}><span className="muted">업무 {label(code)}</span><b>{s.services.core ? (s.tasks[code] ?? 0) : '–'}</b></li>
                ))}
              </ul>
              {s.ai_provider === 'mock' && <p className="notice">AI가 연결되지 않아 직원의 답변과 판단은 시험용 문장입니다.</p>}
            </>
          )}
        </Load>
      </Card>
      <Card title="모의 계좌">
        <Load<Account[]> path="/market/paper-accounts" empty="등록된 모의 계좌가 없습니다.">{(a) => <AccountTable accounts={a} />}</Load>
      </Card>
      <Card title="최근 투자 판단"><Decisions limit={5} /></Card>
      <Card title="최근 수집·분석 작업">
        <Load<Job[]> path="/market/jobs?limit=5" empty="실행한 작업이 없습니다.">
          {(jobs) => (
            <div className="scroll">
              <table>
                <thead><tr><th>작업</th><th>상태</th><th>등록</th><th>오류</th></tr></thead>
                <tbody>
                  {jobs.map((j) => (
                    <tr key={j.id}><td>{label(j.kind)}</td><td><Status code={j.status} /></td><td>{time(j.created_at)}</td><td className="wrap">{j.error ?? ''}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Load>
      </Card>
    </>
  )
}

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
                <b>{d.instrument_id}</b>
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

function AccountTable({ accounts }: { accounts: Account[] }) {
  return (
    <div className="scroll">
      <table>
        <thead><tr><th>계좌</th><th className="num">평가액</th><th className="num">수익률</th><th className="num">현금</th><th className="num">끝난 거래</th><th className="num">이익 비율</th></tr></thead>
        <tbody>
          {accounts.map((a) => (
            <tr key={a.id}>
              <td>{a.name} {a.allow_synthetic && <Synthetic />}</td>
              <td className="num">{money(a.equity, a.currency)}</td><td className="num">{percent(a.return)}</td>
              <td className="num">{money(a.cash, a.currency)}</td><td className="num">{a.performance.closed_trades ?? 0}건</td>
              <td className="num">{percent(a.performance.win_rate, false)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function AccountsPage() {
  const [selected, setSelected] = useState<string>()
  return (
    <Load<Account[]> path="/market/paper-accounts" empty="등록된 모의 계좌가 없습니다.">
      {(accounts) => {
        const account = accounts.find((a) => a.id === selected) ?? accounts[0]
        return (
          <>
            <label className="filter">계좌{' '}
              <select value={account.id} onChange={(e) => setSelected(e.target.value)}>
                {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </select>
            </label>
            <Card title={account.name} note="실제 돈이 아닌 모의투자입니다. 현금배당은 수익률에 들어 있지 않습니다."><AccountTable accounts={[account]} /></Card>
            <Card title="평가액 추이">
              <Load<{ points: EquityPoint[] }> path={`/market/paper-accounts/${account.id}/equity`}>
                {({ points }) => points.length < 2 ? <p className="muted">기록이 이틀 이상 쌓이면 그래프가 나타납니다.</p>
                  : <EquityChart points={points} currency={account.currency} />}
              </Load>
            </Card>
            <Card title="보유 종목">
              {account.positions.length === 0 ? <p className="muted">보유한 종목이 없습니다.</p> : (
                <div className="scroll">
                  <table>
                    <thead><tr><th>종목</th><th className="num">수량</th><th className="num">평균 단가</th><th className="num">현재가</th><th className="num">평가액</th><th className="num">평가 손익</th></tr></thead>
                    <tbody>
                      {account.positions.map((p) => (
                        <tr key={p.instrument_id}>
                          <td>{p.instrument_id}</td><td className="num">{p.quantity.toLocaleString('ko-KR')}</td>
                          <td className="num">{money(p.avg_price, account.currency)}</td><td className="num">{money(p.last_price, account.currency)}</td>
                          <td className="num">{money(p.market_value, account.currency)}</td><td className="num">{money(p.unrealized_pnl, account.currency)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
            <Card title="최근 모의 주문">
              <Load<Order[]> path={`/market/paper-accounts/${account.id}/orders?limit=50`} empty="주문이 없습니다.">
                {(orders) => (
                  <div className="scroll">
                    <table>
                      <thead><tr><th>시각</th><th>종목</th><th>구분</th><th className="num">체결/주문</th><th className="num">체결가</th><th>상태</th><th>거절 이유</th></tr></thead>
                      <tbody>
                        {orders.map((o) => (
                          <tr key={o.id}>
                            <td>{time(o.created_at)}</td><td>{o.instrument_id}</td><td>{label(o.side)}</td>
                            <td className="num">{o.filled_quantity.toLocaleString('ko-KR')}/{o.quantity.toLocaleString('ko-KR')}</td><td className="num">{money(o.fill_price, account.currency)}</td>
                            <td><Status code={o.status} /></td><td className="wrap">{o.reject_reason ?? ''}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Load>
            </Card>
          </>
        )
      }}
    </Load>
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

export function ExecutionPage() {
  return (
    <Load<ExecutionOverview> path="/market/execution">
      {({ available, kill_switch, accounts, orders }) => {
        if (!available) return <Card title="모의 주문"><p className="muted">모의 주문 서비스가 꺼져 있거나 응답하지 않습니다.</p></Card>
        const account = (id: string) => accounts.find((a) => a.id === id)
        return (
          <>
            {kill_switch?.engaged && (
              <p className="notice" role="alert"><b>! 긴급 정지 중입니다.</b> 새 주문을 받지 않습니다. {time(kill_switch.updated_at)} · {kill_switch.reason}</p>
            )}
            <Card title="계좌" note="실제 돈이 아닌 모의 주문입니다. 증권사로 주문을 보내지 않습니다.">
              {accounts.length === 0 ? <p className="muted">등록된 계좌가 없습니다.</p> : (
                <ul className="list">
                  {accounts.map((a) => (
                    <li key={a.id}>
                      <div className="row">
                        <b>{a.name}</b><span>{label(a.mode)}</span>
                        <Status code={a.blocked_reason ? 'blocked' : 'open'} />
                        {a.allow_synthetic && <Synthetic />}
                      </div>
                      <p>현금 {money(a.cash, a.currency)} <span className="muted">/ 시작 {money(a.initial_cash, a.currency)}</span></p>
                      {a.positions.map((p) => (
                        <p key={p.instrument_id}>{p.instrument_id} {p.quantity.toLocaleString('ko-KR')}주 <span className="muted">· 평균 단가 {money(p.avg_price, a.currency)}</span></p>
                      ))}
                      {a.blocked_reason && <p className="error">✕ {a.blocked_reason}</p>}
                      {a.reconciled_at && <p className="muted">마지막으로 장부가 일치한 시각 {time(a.reconciled_at)}</p>}
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <Card title="최근 주문">
              {orders.length === 0 ? <p className="muted">주문이 없습니다.</p> : (
                <div className="scroll">
                  <table>
                    <thead><tr><th>시각</th><th>계좌</th><th>종목</th><th>구분</th><th className="num">체결/주문</th><th className="num">평균 체결가</th><th>상태</th><th>이유</th></tr></thead>
                    <tbody>
                      {orders.map((o) => (
                        <tr key={o.id}>
                          <td>{time(o.created_at)}</td><td>{account(o.account_id)?.name ?? '–'}</td><td>{o.instrument_id}</td><td>{label(o.side)}</td>
                          <td className="num">{o.filled_quantity.toLocaleString('ko-KR')}/{o.quantity.toLocaleString('ko-KR')}</td>
                          <td className="num">{o.avg_fill_price === null ? '–' : money(o.avg_fill_price, account(o.account_id)?.currency ?? 'KRW')}</td>
                          <td><Status code={o.status} /></td><td>{o.error ?? o.violations.map((v) => v.message).join(', ')}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </>
        )
      }}
    </Load>
  )
}
