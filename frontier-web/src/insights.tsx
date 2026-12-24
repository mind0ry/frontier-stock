// 화면 4개: 전략 비교(국내·미국), 직원 회의록, 학습(기억 후보와 교훈), 수집 현황(시세 날짜·자동 일정·최근 작업). 모두 조회 전용이다. 회의 자료와 기억에는 외부 글이 섞이므로 글자로만 보여준다.
import { useState } from 'react'
import { MARKETS } from './accounts'
import type { Comparison, DataStatus, Job, JobSchedule, Lesson, Meeting, Memory } from './api'
import { label, money, percent, time } from './format'
import { Card, Change, Load, Segmented, Status, useNames } from './ui'

const Rate = ({ value }: { value: string | number | null }) => <Change value={value}>{percent(value)}</Change>

export function ComparePage() {
  const [data, setData] = useState<'real' | 'all'>('real')
  return (
    <>
      <div className="controls">
        <p className="muted">모든 계좌에 평가 기록이 있는 날만 비교합니다. 수익률은 수수료와 세금을 뺀 값입니다.</p>
        <Segmented label="자료 범위" options={{ real: '실제 자료만', all: '합성 데이터 포함' }} value={data} onChange={setData} />
      </div>
      {Object.entries(MARKETS).map(([currency, [name]]) => (
        <Card key={currency} title={name}>
          <Load<Comparison> path={`/market/paper-comparison?currency=${currency}&include_synthetic=${data === 'all'}`}>
            {(c) => c.accounts.length === 0 ? <p className="muted">비교할 수 있는 계좌가 없습니다. 평가 기록이 2일 이상 겹쳐야 합니다.</p> : <ComparisonTable data={c} />}
          </Load>
        </Card>
      ))}
    </>
  )
}

function ComparisonTable({ data: c }: { data: Comparison }) {
  const rows = [...c.accounts].sort((a, b) => Number(b.return) - Number(a.return))
  return (
    <>
      <p className="muted">
        {c.start} ~ {c.end} ({c.days}일){c.market && <> · 시장({c.market.instrument_id}) <Rate value={c.market.return} /></>}
      </p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>계좌</th><th>구분</th><th>전략</th><th className="num">수익률</th><th className="num">시장 대비</th><th className="num">최대 하락</th>
              <th className="num">끝 평가액</th><th className="num">주문</th><th className="num">수수료·세금</th><th className="num">AI 판단</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((a) => (
              <tr key={a.account_id}>
                <td><a href={`#paper/${a.account_id}`}>{a.name}</a></td>
                <td>{a.comparison_group ? label(a.comparison_group) : '–'}</td>
                <td>{a.strategy ? label(a.strategy) : '–'}</td>
                <td className="num"><b><Rate value={a.return} /></b></td>
                <td className="num"><Rate value={a.market_excess_return} /></td>
                <td className="num">{percent(-Math.abs(a.max_drawdown))}</td>
                <td className="num">{money(a.end_equity, c.currency)}</td>
                <td className="num">{a.orders}건</td>
                <td className="num">{money(a.trading_costs, c.currency)}</td>
                <td className="num">{a.ai_usage.decisions}건</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {c.excluded.length > 0 && <p className="muted">비교에서 빠진 계좌 {c.excluded.length}개: {c.excluded.map((e) => e.name).join(', ')}</p>}
    </>
  )
}

export function MeetingsPage({ detail }: { detail: string }) {
  return (
    <Load<Meeting[]> path="/meetings?limit=50">
      {(items) => items.length === 0 ? <Card title="회의록"><p className="muted">아직 회의가 없습니다. Telegram에서 /meeting 주제 를 보내면 열립니다.</p></Card> : (
        <div className="split">
          <Card title="회의록">
            <ul className="board">
              {items.map((m) => (
                <li key={m.id}>
                  <a className="plain" href={`#meetings/${m.id}`} aria-current={m.id === (detail || items[0].id) ? 'true' : undefined}>
                    <span>{m.topic}<small className="muted">{time(m.created_at)} · 직원 {m.participants.length}명</small></span>
                    <Status code={m.status} />
                  </a>
                </li>
              ))}
            </ul>
          </Card>
          <MeetingDetail id={detail || items[0].id} />
        </div>
      )}
    </Load>
  )
}

function MeetingDetail({ id }: { id: string }) {
  const name = useNames()
  return (
    <Load<Meeting> path={`/meetings/${encodeURIComponent(id)}`}>
      {(m) => (
        <div>
          <Card title={m.topic} note={`참석: ${m.participants.map(name).join(', ')} · 사용량 ${m.tokens_used.toLocaleString('ko-KR')} / ${m.token_limit.toLocaleString('ko-KR')} 토큰`}>
            {m.error && <p className="error">✕ {m.error}</p>}
            {m.summary ? <><h3>결론</h3><p className="pre">{m.summary}</p></> : !m.finished_at && <p className="muted">회의가 끝나면 결론이 나옵니다.</p>}
          </Card>
          <Card title="발언">
            <ul className="list">
              {m.messages.filter((s) => s.round > 0).map((s) => (
                <li key={s.seq}>
                  <div className="row"><b>{name(s.employee_id)}</b><span className="muted">{s.round}번째 순서</span></div>
                  <p className="pre">{s.content}</p>
                </li>
              ))}
            </ul>
            {m.messages.length === 0 && <p className="muted">아직 발언이 없습니다.</p>}
          </Card>
          <Card title="함께 본 자료">
            {m.context.references?.length ? <ul className="list">{m.context.references.map((r, i) => <li key={i}><p className="pre">{r}</p></li>)}</ul>
              : <p className="muted">붙은 자료가 없습니다.</p>}
          </Card>
        </div>
      )}
    </Load>
  )
}

export function LearningPage() {
  const name = useNames()
  return (
    <div className="markets top">
      <Card title="승인을 기다리는 기억" note="승인한 것만 직원이 씁니다. 이 화면에서는 볼 수만 있습니다.">
        <Load<Memory[]> path="/learning/candidates?limit=100" empty="기다리는 기억이 없습니다.">
          {(items) => (
            <ul className="list">
              {items.map((m) => (
                <li key={m.id}>
                  <p className="pre">{m.content}</p>
                  <p className="muted">{[label(m.mode), m.source, time(m.observed_at)].join(' · ')}</p>
                </li>
              ))}
            </ul>
          )}
        </Load>
      </Card>
      <Card title="복기에서 나온 교훈" note="배운 시기와 다른 사례에서 다시 맞아야 확인으로 바뀝니다.">
        <Load<Lesson[]> path="/learning/lessons?limit=100" empty="아직 나온 교훈이 없습니다.">
          {(items) => (
            <ul className="list">
              {items.map((l) => (
                <li key={l.id}>
                  <div className="row"><b>{l.rule}</b><Status code={l.status} />{l.provider === 'mock' && <span className="badge">시험용 AI</span>}</div>
                  <p className="muted">적용할 때: {l.applies_when}</p>
                  <p className="muted">
                    {name(l.employee_id)} · {l.horizon_days}일 뒤 결과 · {l.applied > 0 ? `해당 사례 ${l.applied}건 중 ${l.hits}건 맞음` : '재확인 전'}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Load>
      </Card>
    </div>
  )
}

const DAYS = ['월', '화', '수', '목', '금', '토', '일']

/** 일정이 도는 때를 한 줄로: 평일 08:00~18:30 15분마다 (거래일만) */
export function scheduleText(s: Pick<JobSchedule, 'weekdays' | 'local_time' | 'repeat_minutes' | 'until_time' | 'calendar'>): string {
  const days = s.weekdays.join() === '0,1,2,3,4' ? '평일' : s.weekdays.length === 7 ? '매일' : s.weekdays.map((d) => DAYS[d]).join('·')
  const hours = s.repeat_minutes && s.until_time ? `${s.local_time}~${s.until_time} ${s.repeat_minutes}분마다` : s.local_time
  return `${days} ${hours}${s.calendar ? ' (거래일만)' : ''}`
}

export function CollectionPage() {
  return (
    <>
      <Card title="시세가 어디까지 들어왔나" note="거래일 2일 넘게 밀리면 Telegram으로도 알립니다. 정기 수집 전 몇 시간은 1일이 밀려 보일 수 있습니다.">
        <Load<DataStatus[]> path="/market/data-status" empty="들어온 시세가 없습니다.">
          {(rows) => (
            <div className="scroll">
              <table>
                <thead><tr><th>자료</th><th>시장</th><th>마지막 날짜</th><th>지금쯤 있어야 할 날짜</th><th className="num">종목 수</th><th>상태</th></tr></thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.source + r.currency}>
                      <td>{label(r.source)}</td><td>{MARKETS[r.currency as keyof typeof MARKETS]?.[0] ?? r.currency}</td>
                      <td>{r.last_trade_date ?? '없음'}</td><td>{r.expected_trade_date ?? '–'}</td>
                      <td className="num">{r.instruments?.toLocaleString('ko-KR') ?? '–'}</td>
                      <td>{r.missing_sessions >= 2 ? <span className="status bad"><i aria-hidden="true">!</i>{r.missing_sessions}일 밀림</span>
                        : r.missing_sessions === 1 ? <span className="status warn"><i aria-hidden="true">·</i>1일 대기</span>
                        : <span className="status good"><i aria-hidden="true">✓</i>최신</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Load>
      </Card>
      <div className="markets top">
        <Card title="자동 일정" note="꺼진 일정은 실행되지 않습니다. 켜고 끄는 것은 이 화면에서 할 수 없습니다.">
          <Load<JobSchedule[]> path="/market/job-schedules" empty="등록된 일정이 없습니다. 자동 수집이 돌지 않고 있습니다.">
            {(items) => (
              <div className="scroll">
                <table>
                  <thead><tr><th>하는 일</th><th>언제</th><th>상태</th><th>다음 실행</th><th>마지막 실행</th></tr></thead>
                  <tbody>
                    {items.map((s) => (
                      <tr key={s.id}>
                        <td>{label(s.kind)}{s.params.provider && <span className="muted"> · {s.params.provider}</span>}</td>
                        <td>{scheduleText(s)}</td>
                        <td>{s.enabled ? <span className="status good"><i aria-hidden="true">✓</i>켜짐</span> : <span className="muted">꺼짐</span>}</td>
                        <td>{s.next_run_at ? time(s.next_run_at) : '–'}</td><td>{s.last_run_at ? time(s.last_run_at) : '–'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Load>
        </Card>
        <Card title="최근 수집·분석 작업">
          <Load<Job[]> path="/market/jobs?limit=50" empty="실행된 작업이 없습니다.">
            {(jobs) => (
              <div className="scroll">
                <table>
                  <thead><tr><th>시각</th><th>하는 일</th><th>상태</th><th>실패 이유</th></tr></thead>
                  <tbody>
                    {jobs.map((j) => (
                      <tr key={j.id}><td>{time(j.created_at)}</td><td>{label(j.kind)}</td><td><Status code={j.status} /></td><td className="wrap">{j.error ?? ''}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Load>
        </Card>
      </div>
    </>
  )
}
