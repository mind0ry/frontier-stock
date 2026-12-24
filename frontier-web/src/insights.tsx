// 화면 4개: 계좌 비교, 직원 회의록, 학습(기억 후보와 교훈), 수집(시세 날짜와 점검, 자동 일정 켜고 끄기, 지금 실행, 최근 작업). 회의 자료와 기억에는 외부 글이 섞이므로 글자로만 보여준다.
import { MARKETS } from './accounts'
import type { Comparison, DataQuality, DataStatus, Job, Lesson, Meeting, Memory } from './api'
import { Jobs, Schedules } from './control'
import { label, money, percent, time } from './format'
import { Card, Change, Load, Status, useNames } from './ui'

const Rate = ({ value }: { value: string | number | null }) => <Change value={value}>{percent(value)}</Change>

export function ComparePage() {
  return (
    <>
      {Object.entries(MARKETS).map(([currency, [name]]) => (
        <Load<Comparison> key={currency} path={`/market/paper-comparison?currency=${currency}&include_synthetic=true`}>
          {/* 미국은 비교할 계좌가 있을 때만 보여 준다 */}
          {(c) => c.accounts.length === 0 && currency !== 'KRW' ? null : (
            <Card title={name}>
              {c.accounts.length === 0 ? <p className="muted">평가 기록이 2일 이상 겹치는 계좌가 둘 이상 있어야 비교할 수 있습니다.</p> : <ComparisonTable data={c} />}
            </Card>
          )}
        </Load>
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

export function CollectionPage() {
  return (
    <>
      <Card title="시세">
        <Load<DataStatus[]> path="/market/data-status" empty="들어온 시세가 없습니다.">
          {(rows) => (
            <ul className="list">
              {rows.map((r) => (
                <li key={r.source + r.currency}>
                  <div className="row">
                    <b>{label(r.source)}</b><span>{r.last_trade_date ?? '없음'}까지</span><span className="muted">{r.instruments?.toLocaleString('ko-KR')}종목</span>
                    {r.missing_sessions >= 2 ? <span className="status bad"><i aria-hidden="true">!</i>{r.missing_sessions}일 밀림</span>
                      : r.missing_sessions === 1 ? <span className="status warn"><i aria-hidden="true">·</i>오늘 자료 대기</span>
                      : <span className="status good"><i aria-hidden="true">✓</i>최신</span>}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Load>
        <Load<DataQuality> path="/market/data-quality">
          {(q) => q.days_checked === 0 ? null : q.issues.length === 0
            ? <p><span className="status good"><i aria-hidden="true">✓</i>최근 {q.days_checked}거래일 자료에 이상 없음</span></p> : (
              <ul className="list">
                {q.issues.map((i) => (
                  <li key={i.code + i.trade_date}>
                    <div className="row"><span className="status bad"><i aria-hidden="true">!</i>{i.trade_date}</span><b>{label(i.code)}</b><span>{i.count.toLocaleString('ko-KR')}종목</span></div>
                    {i.examples.length > 0 && <p className="muted">{i.examples.join(', ')}</p>}
                  </li>
                ))}
              </ul>
            )}
        </Load>
      </Card>
      <div className="markets top">
        <div><Schedules /><Jobs /></div>
        <Card title="최근 작업">
          <Load<Job[]> path="/market/jobs?limit=30" empty="실행된 작업이 없습니다.">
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
