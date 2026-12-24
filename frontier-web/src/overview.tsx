// 개요: 모니터에 띄워 두는 상황판. 상태 줄과 모의 계좌의 수익률 그래프만 스크롤 없이 한 화면에 보여준다. 문제가 있을 때만 상태 줄에 경고가 뜬다.
import { useState } from 'react'
import type { Account, DataStatus, EquityPoint, ExecutionOverview, System } from './api'
import { AccountRow, equityPath, MARKETS } from './accounts'
import { Allocation } from './allocation'
import { profitSeries } from './chart'
import { label, percent } from './format'
import { LineChart, percentAxis } from './ProfitChart'
import { Load, useGet } from './ui'

const SERVICES: Record<string, string> = { core: '업무·판단', analytics: '분석·수집', memory: '기억' }

export function Overview() {
  return (
    <div className="wall">
      <StatusStrip />
      <Load<Account[]> path="/market/paper-accounts">
        {(accounts) => {
          // 계좌가 있는 시장만 보여 준다
          const markets = Object.entries(MARKETS).filter(([currency]) => accounts.some((a) => a.currency === currency))
          if (markets.length === 0) return <section className="card panel"><p className="muted">모의 계좌가 없습니다. 설정에서 만들 수 있습니다.</p></section>
          return (
            <div className="wall-markets">
              {markets.map(([currency, [name]]) => <MarketPanel key={currency} name={name} accounts={accounts.filter((a) => a.currency === currency)} />)}
            </div>
          )
        }}
      </Load>
    </div>
  )
}

/** 정상일 때는 짧게, 문제가 있을 때만 무엇이 문제인지 보여 준다 */
function StatusStrip() {
  const { data: system, error, dataUpdatedAt } = useGet<System>('/system')
  const { data: execution } = useGet<ExecutionOverview>('/market/execution')
  const { data: prices } = useGet<DataStatus[]>('/market/data-status')
  const stop = execution?.kill_switch
  const down = system ? Object.entries(system.services).filter(([, ok]) => !ok) : []
  return (
    <div className="strip">
      {system && down.length === 0 && <span className="status good"><i aria-hidden="true">✓</i>서비스 정상</span>}
      {down.map(([name]) => <span key={name} className="status bad" role="alert"><i aria-hidden="true">✕</i>{SERVICES[name] ?? name} 중단</span>)}
      {prices?.map((p) => (p.missing_sessions >= 2
        ? <span key={p.source + p.currency} className="status bad" role="alert"><i aria-hidden="true">!</i>{label(p.source)} {p.last_trade_date ?? '없음'}까지, {p.missing_sessions}일 밀림</span>
        : <span key={p.source + p.currency}>{label(p.source)} <b>{p.last_trade_date?.slice(5) ?? '없음'}</b><span className="muted">까지</span></span>))}
      {system?.live_trading && <span className="status warn"><i aria-hidden="true">!</i>실제 주문 켜짐</span>}
      {system?.ai_provider === 'mock' && <span className="muted">AI 미연결</span>}
      {stop?.engaged && <span className="status bad" role="alert"><i aria-hidden="true">■</i>긴급 정지: {stop.reason}</span>}
      <span className="end">
        {error ? <span className="status bad" role="alert"><i aria-hidden="true">✕</i>서버 연결 끊김</span> : null}
        {dataUpdatedAt > 0 && <span className="muted"> {new Date(dataUpdatedAt).toLocaleTimeString('en-GB', { timeZone: 'Asia/Seoul' })} 갱신</span>}
      </span>
    </div>
  )
}

/** 왼쪽에서 고른 계좌의 누적 수익률을 오른쪽에 그린다. */
function MarketPanel({ name, accounts }: { name: string; accounts: Account[] }) {
  const [selected, setSelected] = useState<string>()
  const account = accounts.find((a) => a.id === selected) ?? accounts[0]
  return (
    <section className="card panel">
      <h2><span>{name} 모의투자 <span className="muted">가상 자금</span></span><a href={`#paper/${account.id}`} aria-label={`${account.name} 상세 보기`}>상세 보기</a></h2>
      <div className={`market${account.allocation ? ' by-method' : ''}`}>
        <div className="side">
          <ul className="board">
            {accounts.map((a) => (
              <li key={a.id}>
                <button type="button" aria-pressed={a.id === account.id} onClick={() => setSelected(a.id)}><AccountRow account={a} trend={false} /></button>
              </li>
            ))}
          </ul>
          {account.allocation && <Allocation parts={account.allocation} currency={account.currency} />}
        </div>
        <div className="market-chart">
          <p className="muted">{account.name} 누적 수익률</p>
          <Load<{ points: EquityPoint[] }> key={account.id} path={equityPath(account.id)}>
            {({ points }) => points.length < 2 ? <p className="muted">기록이 이틀 이상 쌓이면 그래프가 나타납니다.</p>
              : <LineChart fill points={points} series={profitSeries(points, Number(account.initial_cash)).rate}
                versus={profitSeries(points, Number(account.initial_cash)).kind === 'market' ? '시장 ETF' : '단순 보유'} axis={percentAxis} value={(v) => percent(v)} />}
          </Load>
        </div>
      </div>
    </section>
  )
}
