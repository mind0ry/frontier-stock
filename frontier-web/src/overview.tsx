// 개요: 모니터에 띄워 두는 상황판. 상태 줄, 국내·미국 모의투자, 실계좌·판단·작업·뉴스를 스크롤 없이 한 화면에 보여준다.
import { type ReactNode, useState } from 'react'
import type { Account, DataStatus, Decision, EquityPoint, ExecutionOverview, Job, News, System } from './api'
import { AccountRow, equityPath, isLive, MARKETS } from './accounts'
import { profitSeries } from './chart'
import { label, money, percent, safeUrl, time } from './format'
import { LineChart, percentAxis } from './ProfitChart'
import { Load, Status, Stock, useGet } from './ui'

const SERVICES: Record<string, string> = { core: '업무·판단', analytics: '분석·수집', memory: '기억' }

export function Overview() {
  return (
    <div className="wall">
      <StatusStrip />
      <Load<Account[]> path="/market/paper-accounts">
        {(accounts) => (
          <div className="wall-markets">
            {Object.entries(MARKETS).map(([currency, [name]]) => (
              <MarketPanel key={currency} name={name} accounts={accounts.filter((a) => a.currency === currency)} />
            ))}
          </div>
        )}
      </Load>
      <div className="wall-feeds">
        <Panel title="실계좌" link="#live"><LiveAccounts /></Panel>
        <Panel title="최근 투자 판단" link="#decisions"><RecentDecisions /></Panel>
        <Panel title="수집·분석 작업"><RecentJobs /></Panel>
        <Panel title="뉴스·공시" link="#news"><RecentNews /></Panel>
      </div>
    </div>
  )
}

function Panel({ title, link, children }: { title: string; link?: string; children: ReactNode }) {
  return (
    <section className="card panel">
      <h2>{title}{link && <a href={link} aria-label={`${title} 전체 보기`}>전체 보기</a>}</h2>
      <div className="panel-body">{children}</div>
    </section>
  )
}

function StatusStrip() {
  const { data: system, error, dataUpdatedAt } = useGet<System>('/system')
  const { data: execution } = useGet<ExecutionOverview>('/market/execution')
  const { data: prices } = useGet<DataStatus[]>('/market/data-status')
  const stop = execution?.kill_switch
  return (
    <div className="strip">
      {system && Object.entries(system.services).map(([name, ok]) => (
        <span key={name} className={`status ${ok ? 'good' : 'bad'}`}><i aria-hidden="true">{ok ? '✓' : '✕'}</i>{SERVICES[name] ?? name} {ok ? '정상' : '중단'}</span>
      ))}
      {system?.services.core && (
        <span>업무 <span className="muted">대기</span> <b>{system.tasks.queued ?? 0}</b> <span className="muted">진행</span> <b>{system.tasks.running ?? 0}</b> <span className="muted">실패</span> <b>{system.tasks.failed ?? 0}</b></span>
      )}
      {system && <span>실제 주문 <b>{system.live_trading ? '켜짐' : '꺼짐'}</b></span>}
      {prices?.map((p) => (p.missing_sessions >= 2
        ? <span key={p.source + p.currency} className="status bad" role="alert"><i aria-hidden="true">!</i>{label(p.source)} {p.last_trade_date ?? '없음'}까지, {p.missing_sessions}일 밀림</span>
        : <span key={p.source + p.currency}>{label(p.source)} <b>{p.last_trade_date?.slice(5) ?? '없음'}</b><span className="muted">까지</span></span>))}
      {system?.ai_provider === 'mock' && <span className="status warn"><i aria-hidden="true">!</i>AI 미연결, 판단은 시험용</span>}
      {stop?.engaged && <span className="status bad" role="alert"><i aria-hidden="true">■</i>긴급 정지: {stop.reason}</span>}
      <span className="end">
        {error ? <span className="status bad" role="alert"><i aria-hidden="true">✕</i>서버 연결 끊김</span> : null}
        {dataUpdatedAt > 0 && <span className="muted"> 마지막 갱신 {new Date(dataUpdatedAt).toLocaleTimeString('en-GB', { timeZone: 'Asia/Seoul' })}</span>}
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
      <h2><span>{name} <span className="muted">모의투자 · 가상 자금</span></span>{account && <a href={`#paper/${account.id}`} aria-label={`${account.name} 상세 보기`}>상세 보기</a>}</h2>
      {!account ? <p className="muted">{name} 모의 계좌가 없습니다.</p> : (
        <div className="market">
          <ul className="board">
            {accounts.map((a) => (
              <li key={a.id}>
                <button type="button" aria-pressed={a.id === account.id} onClick={() => setSelected(a.id)}><AccountRow account={a} trend={false} /></button>
              </li>
            ))}
          </ul>
          <div className="market-chart">
            <p className="muted">{account.name} 누적 수익률</p>
            <Load<{ points: EquityPoint[] }> key={account.id} path={equityPath(account.id)}>
              {({ points }) => points.length < 2 ? <p className="muted">기록이 이틀 이상 쌓이면 그래프가 나타납니다.</p>
                : <LineChart fill points={points} series={profitSeries(points, Number(account.initial_cash)).rate}
                  versus={profitSeries(points, Number(account.initial_cash)).kind === 'market' ? '시장 ETF' : '단순 보유'} axis={percentAxis} value={(v) => percent(v)} />}
            </Load>
          </div>
        </div>
      )}
    </section>
  )
}

function LiveAccounts() {
  return (
    <Load<ExecutionOverview> path="/market/execution">
      {({ available, accounts }) => {
        if (!available) return <p className="muted">주문 서비스가 꺼져 있어 확인할 수 없습니다.</p>
        const live = accounts.filter(isLive)
        if (live.length === 0) return <p className="muted">연결된 실계좌가 없습니다.</p>
        return (
          <ul className="feed">
            {live.map((a) => (
              <li key={a.id}>
                <div><b>{MARKETS[a.currency as keyof typeof MARKETS]?.[0]} {a.name}</b><Status code={a.blocked_reason ? 'blocked' : 'open'} /></div>
                <p className="muted">현금 {money(a.cash, a.currency)} · 보유 {a.positions.length}종목</p>
              </li>
            ))}
          </ul>
        )
      }}
    </Load>
  )
}

function RecentDecisions() {
  return (
    <Load<Decision[]> path="/decisions?limit=20" empty="투자 판단이 없습니다.">
      {(items) => (
        <ul className="feed">
          {items.map((d) => (
            <li key={d.id}>
              <div>
                <b><Stock item={{ instrument_id: d.instrument_id, name: d.context_snapshot.data?.name }} /></b><span>{label(d.action)}{d.quantity ? ` ${d.quantity.toLocaleString('ko-KR')}주` : ''}</span><Status code={d.status} />
              </div>
              <p className="muted" title={d.rationale}>{d.as_of ? `재생 ${time(d.as_of)}` : time(d.created_at)} · {d.context_snapshot?.data?.synthetic && '합성 데이터 · '}{d.rationale}</p>
            </li>
          ))}
        </ul>
      )}
    </Load>
  )
}

function RecentJobs() {
  return (
    <Load<Job[]> path="/market/jobs?limit=20" empty="실행한 작업이 없습니다.">
      {(jobs) => (
        <ul className="feed">
          {jobs.map((j) => (
            <li key={j.id}>
              <div><b>{label(j.kind)}</b><Status code={j.status} /><time className="muted">{time(j.created_at)}</time></div>
              {j.error && <p className="muted" title={j.error}>{j.error}</p>}
            </li>
          ))}
        </ul>
      )}
    </Load>
  )
}

function RecentNews() {
  return (
    <Load<News[]> path="/market/news?limit=20" empty="수집된 뉴스가 없습니다.">
      {(items) => (
        <ul className="feed">
          {items.map((n) => (
            <li key={n.id}>
              <div><a href={safeUrl(n.url)} target="_blank" rel="noreferrer" title={n.title}>{n.title}</a><time className="muted">{time(n.published_at, n.date_only)}</time></div>
              <p className="muted">{[n.synthetic && '합성 데이터', label(n.kind), n.publisher, n.instrument_ids.slice(0, 3).join(', ')].filter(Boolean).join(' · ')}</p>
            </li>
          ))}
        </ul>
      )}
    </Load>
  )
}
