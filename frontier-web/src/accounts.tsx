// 계좌 화면: 모의투자(가상 자금)와 실계좌(실제 돈)를 분리하고, 각각 국내(원화)와 미국(달러)을 나란히 보여준다. 모두 조회 전용이다.
import type { ReactNode } from 'react'
import type { Account, CashFlow, EquityPoint, ExecutionAccount, ExecutionOrder, ExecutionOverview, Order, Selection, SelectionResult } from './api'
import { label, money, percent, signedMoney, time } from './format'
import { ProfitChart, Sparkline } from './ProfitChart'
import { Allocation } from './allocation'
import { DayTradeCard } from './daytrade'
import { IssueCard } from './issues'
import { Card, Change, Load, Status, Stock, Synthetic, useGet } from './ui'

const count = (n: number) => n.toLocaleString('ko-KR')
export const isLive = (a: ExecutionAccount) => a.mode === 'live'
// 계좌는 통화가 하나이고 그 통화의 시장만 거래한다
export const MARKETS = { KRW: ['국내', '원화'], USD: ['미국', '달러'] } as const

/** 국내와 미국을 좌우 두 칸으로 나눈다. */
function ByMarket<T extends { currency: string }>({ items, empty, children }: { items: T[]; empty: string; children: (items: T[]) => ReactNode }) {
  return (
    <div className="markets">
      {items.length === 0 && <section className="card"><p className="muted">{empty}</p></section>}
      {/* 계좌가 있는 시장만 보여 준다 */}
      {Object.entries(MARKETS).filter(([currency]) => items.some((item) => item.currency === currency)).map(([currency, [name, unit]]) => (
        <section className="card" key={currency}>
          <h2>{name}<span className="muted">{unit}</span></h2>
          {children(items.filter((item) => item.currency === currency))}
        </section>
      ))}
    </div>
  )
}

export function AccountRow({ account: a, trend = true }: { account: Account; trend?: boolean }) {
  return (
    <>
      <span>{a.name}{a.allow_synthetic && <small className="muted">합성 데이터</small>}</span>
      {trend && <Trend id={a.id} />}
      <span className="num"><b>{money(a.equity, a.currency)}</b><small><Change value={a.return}>{percent(a.return)}</Change></small></span>
    </>
  )
}

/** 시장별 모의 계좌 목록. 누르면 모의투자 화면에서 그 계좌의 상세를 연다. */
function AccountBoard({ accounts, current }: { accounts: Account[]; current?: string }) {
  return (
    <ByMarket items={accounts} empty="모의 계좌가 없습니다.">
      {(own) => (
        <ul className="board">
          {own.map((a) => (
            <li key={a.id}>
              <a href={`#paper/${a.id}`} aria-current={a.id === current ? 'true' : undefined}>
                <AccountRow account={a} />
              </a>
            </li>
          ))}
        </ul>
      )}
    </ByMarket>
  )
}

export const equityPath = (id: string) => `/market/paper-accounts/${id}/equity`

/* ---------- 모의투자 ---------- */

export function PaperPage({ detail }: { detail: string }) {
  return <StrategyAccounts selected={detail} />
}

/** 전 종목 규칙 계좌: 이번에 고른 종목과 피한 종목·이유 */
function SelectionCard({ state }: { state: Selection }) {
  const picked = state.picked ?? [], excluded = state.excluded ?? []
  return (
    <Card title="이번에 고른 종목" note={`${state.trade_date} 시세 기준`}>
      <div className="chips">{picked.map((p) => <span className="badge" key={p.instrument_id} title={p.reasons?.map((r) => state.labels?.[r] ?? r).join(', ')}><Stock item={p} />{p.reasons && ' ★'}</span>)}</div>
      {state.resting ? <p>시장이 하락 추세라 이번 달은 새로 담지 않고 현금으로 쉽니다.</p>
        : picked.length === 0 && <p className="muted">담을 종목이 없었습니다.</p>}
      {picked.some((p) => p.reasons) && <p className="muted">★ 먼저 담을 조건에 걸린 종목</p>}
      {!!state.unaffordable && <p className="muted">한 주 값이 배정 금액보다 커서 건너뛴 종목 {state.unaffordable}개</p>}
      {!!state.kept_unsold?.length && <p className="muted">거래가 없어 팔지 못하고 남긴 종목 {state.kept_unsold.length}개</p>}
      <details open={excluded.length > 0 && excluded.length <= 8}>
        <summary>피한 종목 {excluded.length}개</summary>
        <div className="scroll">
          <table>
            <thead><tr><th>종목</th><th>피한 이유</th></tr></thead>
            <tbody>
              {excluded.map((e) => (
                <tr key={e.instrument_id}><td><Stock item={e} /></td><td>{e.reasons.map((r) => state.labels?.[r] ?? r).join(', ')}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </Card>
  )
}

/** 달마다 고른 종목과 피한 종목이 그 뒤 얼마나 올랐는지 */
function SelectionHistory({ id }: { id: string }) {
  return (
    <Card title="피한 것이 도움이 됐나" note="달마다 고른 종목과 피한 종목의 수익률. 몇 달의 차이는 우연일 수 있습니다.">
      <Load<SelectionResult[]> path={`/market/paper-accounts/${id}/selections`} empty="아직 선정 기록이 없습니다.">
        {(rows) => (
          <div className="scroll">
            <table>
              <thead><tr><th>선정일</th><th className="num">고른 종목</th><th className="num">피한 종목</th><th className="num">차이</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.trade_date}>
                    <td>{r.trade_date}{r.ongoing && <span className="muted"> · 진행 중</span>}</td>
                    <td className="num">{r.resting ? <span className="muted">쉼</span> : <><Change value={r.picked_return}>{percent(r.picked_return)}</Change> <span className="muted">{r.picked}개</span></>}</td>
                    <td className="num"><Change value={r.excluded_return}>{percent(r.excluded_return)}</Change> <span className="muted">{r.excluded}개</span></td>
                    <td className="num"><Change value={r.difference}>{r.difference === null ? '–' : `${percent(r.difference)}p`}</Change></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Load>
    </Card>
  )
}

function StrategyAccounts({ selected }: { selected: string }) {
  return (
    <Load<Account[]> path="/market/paper-accounts" empty="등록된 모의 계좌가 없습니다.">
      {(accounts) => {
        const account = accounts.find((a) => a.id === selected) ?? accounts[0]
        const { currency } = account
        const withdrawn = Number(account.withdrawn ?? 0)
        // 전략에 따라 상태의 모양이 다르다
        const state = account.strategy_state
        const selection = state && !('day' in state) ? state : null
        const dayTrade = state && 'day' in state ? state : selection?.day_trade ?? null
        const profit = Number(account.equity) + withdrawn - Number(account.initial_cash)
        return (
          <>
            {accounts.length > 1 && <AccountBoard accounts={accounts} current={account.id} />}
            <div className="detail">
            <div>
            <Card title="수익 그래프">
              <Load<{ points: EquityPoint[] }> key={account.id} path={equityPath(account.id)}>
                {({ points }) => points.length < 2 ? <p className="muted">기록이 이틀 이상 쌓이면 그래프가 나타납니다.</p>
                  : <ProfitChart points={points} currency={currency} initial={Number(account.initial_cash)} />}
              </Load>
            </Card>
            {selection?.trade_date && <SelectionHistory key={`history-${account.id}`} id={account.id} />}
            </div>
            <div>
            <section className="card hero">
              <div>
                <p className="muted">{MARKETS[currency as keyof typeof MARKETS]?.[0]} · {account.name}{account.strategy && label(account.strategy) !== account.name && ` · ${label(account.strategy)}`} {account.allow_synthetic && <Synthetic />}</p>
                <p className="figure">{money(account.equity, currency)}</p>
                <p><Change value={profit}>{signedMoney(profit, currency)} ({percent(account.return)})</Change> <span className="muted">시작 자본 대비, 현금배당 제외{withdrawn !== 0 && ', 입출금 반영'}</span></p>
              </div>
              <dl>
                <div><dt>시작 자본</dt><dd>{money(account.initial_cash, currency)}</dd></div>
                <div><dt>현금</dt><dd>{money(account.cash, currency)}</dd></div>
                {withdrawn !== 0 && <div><dt>{withdrawn > 0 ? '출금한 금액' : '더 넣은 금액'}</dt><dd>{money(String(Math.abs(withdrawn)), currency)}</dd></div>}
                {Number(account.reserved_cash ?? 0) > 0 && (
                  <div><dt>출금 예정</dt><dd>{money(account.reserved_cash!, currency)} <span className="muted">{Number(account.reserve_shortfall ?? 0) > 0
                    ? `${money(account.reserve_shortfall!, currency)} 모자람, 매도 중` : '준비됨'}</span></dd></div>
                )}
                <div><dt>끝난 거래</dt><dd>{account.performance.closed_trades ?? 0}건</dd></div>
                <div><dt>이익 난 거래</dt><dd>{percent(account.performance.win_rate, false)}</dd></div>
              </dl>
            </section>
            {account.allocation && <Card title="투자방식별 비율"><Allocation parts={account.allocation} currency={currency} /><a href="#control">목표 비율 바꾸기</a></Card>}
            <Card title="보유 종목">
              {account.positions.length === 0 ? <p className="muted">보유한 종목이 없습니다.</p> : (
                <div className="scroll">
                  <table>
                    <thead><tr><th>종목</th><th className="num">수량</th><th className="num">평균 단가</th><th className="num">현재가</th><th className="num">평가액</th><th className="num">평가 손익</th></tr></thead>
                    <tbody>
                      {account.positions.map((p) => (
                        <tr key={p.instrument_id}>
                          <td><Stock item={p} /></td><td className="num">{count(p.quantity)}</td>
                          <td className="num">{money(p.avg_price, currency)}</td><td className="num">{money(p.last_price, currency)}</td>
                          <td className="num">{money(p.market_value, currency)}</td>
                          <td className="num"><Change value={p.unrealized_pnl}>{signedMoney(p.unrealized_pnl, currency)}</Change></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
            {selection?.issue && <IssueCard state={selection.issue} />}
            {dayTrade && <DayTradeCard account={{ ...account, strategy_state: dayTrade }} />}
            {selection?.trade_date && <SelectionCard state={selection} />}
            {withdrawn !== 0 && (
              <Card title="입출금 내역">
                <Load<CashFlow[]> key={`flows-${account.id}`} path={`/market/paper-accounts/${account.id}/cash-flows?limit=20`} empty="기록이 없습니다.">
                  {(flows) => (
                    <ul className="list">
                      {flows.map((f) => (
                        <li key={f.id}><div className="row"><span>{time(f.recorded_at)}</span><b>{f.kind === 'deposit' ? '입금' : '출금'} {money(f.amount, currency)}</b>{f.note && <span className="muted">{f.note}</span>}</div></li>
                      ))}
                    </ul>
                  )}
                </Load>
              </Card>
            )}
            <Card title="최근 모의 주문">
              <Load<Order[]> path={`/market/paper-accounts/${account.id}/orders?limit=50`} empty="주문이 없습니다.">
                {(orders) => (
                  <div className="scroll">
                    <table>
                      <thead><tr><th>시각</th><th>종목</th><th>구분</th><th className="num">체결/주문</th><th className="num">체결가</th><th>상태</th><th>거절 이유</th></tr></thead>
                      <tbody>
                        {orders.map((o) => (
                          <tr key={o.id}>
                            <td>{time(o.created_at)}</td><td><Stock item={o} /></td><td>{label(o.side)}</td>
                            <td className="num">{count(o.filled_quantity)}/{count(o.quantity)}</td><td className="num">{money(o.fill_price, currency)}</td>
                            <td><Status code={o.status} /></td><td className="wrap">{o.reject_reason ?? ''}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Load>
            </Card>
            </div>
            </div>
          </>
        )
      }}
    </Load>
  )
}

/* ---------- 실계좌 ---------- */

export function LivePage() {
  return (
    <>
      <Load<ExecutionOverview> path="/market/execution">
        {(overview) => {
          const accounts = overview.accounts.filter(isLive)
          if (!overview.available) return <Card title="연결 상태"><p>주문 서비스가 꺼져 있거나 응답하지 않아 실계좌 연결을 확인할 수 없습니다.</p></Card>
          if (accounts.length === 0) return (
            <section className="card empty">
              <h2>연결된 실계좌가 없습니다</h2>
              <p className="muted">실제 돈이 있는 증권 계좌만 이 화면에 나옵니다. 모의투자 금액은 섞이지 않습니다.</p>
              <h3>연결하려면</h3>
              <ol>
                <li>증권사(KIS) 계좌와 API 키 준비</li>
                <li>잔고를 읽기만 하는 연결 개발</li>
                <li>실제 주문은 따로 승인한 뒤에만 시작</li>
              </ol>
              <a href="#paper">모의투자 보기</a>
            </section>
          )
          return (
            <>
              <KillSwitch overview={overview} />
              <p className="muted intro">평가액과 수익 그래프는 증권사 잔고 기록이 연결된 뒤에 표시됩니다.</p>
              <ExecutionAccounts accounts={accounts} />
              <Card title="최근 주문"><ExecutionOrders orders={overview.orders} accounts={accounts} /></Card>
            </>
          )
        }}
      </Load>
    </>
  )
}

/* ---------- 두 화면이 함께 쓰는 조각 ---------- */

function KillSwitch({ overview: { kill_switch: k } }: { overview: ExecutionOverview }) {
  if (!k?.engaged) return null
  return <p className="notice" role="alert"><b>! 긴급 정지 중입니다.</b> 새 주문을 받지 않습니다. {time(k.updated_at)} · {k.reason}</p>
}

function ExecutionAccounts({ accounts }: { accounts: ExecutionAccount[] }) {
  return (
    <ByMarket items={accounts} empty="계좌가 없습니다.">
      {(own) => <ul className="list">
      {own.map((a) => (
        <li key={a.id}>
          <div className="row">
            <b>{a.name}</b><span>{label(a.mode)}</span>
            <Status code={a.blocked_reason ? 'blocked' : 'open'} />
            {a.allow_synthetic && <Synthetic />}
          </div>
          <p>현금 {money(a.cash, a.currency)} <span className="muted">/ 시작 {money(a.initial_cash, a.currency)}</span></p>
          {a.positions.map((p) => (
            <p key={p.instrument_id}>{p.instrument_id} {count(p.quantity)}주 <span className="muted">· 평균 단가 {money(p.avg_price, a.currency)}</span></p>
          ))}
          {a.blocked_reason && <p className="error">✕ {a.blocked_reason}</p>}
          {a.reconciled_at && <p className="muted">마지막으로 장부가 일치한 시각 {time(a.reconciled_at)}</p>}
        </li>
      ))}
      </ul>}
    </ByMarket>
  )
}

/** 넘겨받은 계좌의 주문만 보여준다(모의·실제 주문이 섞이지 않게). */
function ExecutionOrders({ orders, accounts }: { orders: ExecutionOrder[]; accounts: ExecutionAccount[] }) {
  const rows = orders.flatMap((order) => {
    const account = accounts.find((a) => a.id === order.account_id)
    return account ? [{ order, account }] : []
  })
  if (rows.length === 0) return <p className="muted">주문이 없습니다.</p>
  return (
    <div className="scroll">
      <table>
        <thead><tr><th>시각</th><th>계좌</th><th>종목</th><th>구분</th><th className="num">체결/주문</th><th className="num">평균 체결가</th><th>상태</th><th>이유</th></tr></thead>
        <tbody>
          {rows.map(({ order: o, account }) => (
            <tr key={o.id}>
              <td>{time(o.created_at)}</td><td>{account.name}</td><td>{o.instrument_id}</td><td>{label(o.side)}</td>
              <td className="num">{count(o.filled_quantity)}/{count(o.quantity)}</td>
              <td className="num">{money(o.avg_fill_price, account.currency)}</td>
              <td><Status code={o.status} /></td><td className="wrap">{o.error ?? o.violations.map((v) => v.message).join(', ')}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Trend({ id }: { id: string }) {
  const { data } = useGet<{ points: EquityPoint[] }>(equityPath(id))
  return data && data.points.length > 1 ? <Sparkline points={data.points} /> : <span />
}
