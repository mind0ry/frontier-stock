// 이슈 매매: 이슈별로 과거에 배운 대응(조건 연구 화면)과, 지금 이슈로 들고 있는 종목·판 결과(모의투자 화면).
import { useState } from 'react'
import type { IssueEntry, IssuePlaybook, IssueState, LearnedCondition } from './api'
import { percent, time } from './format'
import { Card, Change, Load, Stock } from './ui'

const GRADES: Record<string, string> = { confirmed: '확인됨', trial: '시험', avoid: '피함', rejected: '안 씀', insufficient: '사례 부족' }
const ORDER = Object.keys(GRADES)

/** 모의매매에서 무엇을 배웠는지 */
export function learned(e: Pick<IssueEntry, 'change' | 'size'>): string {
  const texts: Record<string, string> = {
    paused: '잃어서 멈춤', promoted: '잘돼서 새로 씀', exit: '파는 방법 바꿈', grown: `더 많이 (${e.size.toFixed(1)}배)`, shrunk: `더 적게 (${e.size.toFixed(1)}배)`,
  }
  return e.change ? texts[e.change] ?? '' : '그대로'
}

/** 어떤 장에서 사는지 */
export function whenToBuy(e: Pick<IssueEntry, 'grade_now' | 'works_in' | 'size'>): string {
  if (e.grade_now !== 'confirmed' && e.grade_now !== 'trial') return '–'
  if (e.size === 0) return '쉬는 중'
  const { up, down } = e.works_in ?? { up: false, down: false }
  return up && down ? '언제나' : up ? '상승장만' : down ? '하락장만' : '쉬는 중'
}

const live = (e: IssueEntry) => (e.exit_now ? e.live[e.exit_now] : undefined)

const ROLES = { avoid: '피함', prefer: '먼저 담음' }

/** 전 종목 규칙이 배운 조건. 쓰고 있거나 쓰다가 그만둔 것만 보여 준다 */
function Conditions({ items }: { items: LearnedCondition[] }) {
  const shown = items.filter((c) => c.role || c.origin).sort((a, b) => a.expected - b.expected)
  return (
    <Card title="전 종목 규칙이 배운 조건" note="거래 많은 200종목에서 고를 때 씁니다. 20거래일 들고 있었을 때 전 종목 평균과의 차이이며, 모의매매 결과로 매일 고칩니다.">
      {shown.length === 0 ? <p className="muted">쓸 만큼 뚜렷한 조건이 아직 없습니다.</p> : (
        <div className="scroll"><table>
          <thead><tr><th>조건</th><th>지금</th><th className="num">과거</th><th className="num">모의매매</th><th>모의매매에서 배운 것</th></tr></thead>
          <tbody>
            {shown.map((c) => (
              <tr key={c.signal}><td className="wrap">{c.label}</td><td>{c.role ? ROLES[c.role] : '안 씀'}</td><td className="num"><Change value={c.past}>{percent(c.past)}</Change></td>
                <td className="num"><Change value={c.live?.mean ?? null}>{percent(c.live?.mean)}</Change></td><td>{c.role === c.origin ? '그대로' : c.role ? '새로 씀' : '맞지 않아 그만둠'}</td></tr>
            ))}
          </tbody>
        </table></div>
      )}
    </Card>
  )
}

/** 이슈 하나를 연구한 내용 */
function Study({ e, exits, contexts }: { e: IssueEntry; exits: Record<string, string>; contexts: Record<string, string> }) {
  const path = Object.entries(e.path ?? {}), top = Math.max(...path.map(([, v]) => Math.abs(v)), 0.001)
  const methods = Object.entries(e.methods ?? {}).sort((a, b) => (b[1].holdout ?? -9) - (a[1].holdout ?? -9))
  return (
    <Card title={`연구: ${e.label}`} note={`과거 ${e.events.toLocaleString('ko-KR')}번 · ${Object.entries(e.events_by_year ?? {}).map(([y, n]) => `${y}년 ${n.toLocaleString('ko-KR')}`).join(', ')}`}>
      <div className="markets top">
        <div>
          <h3>산 뒤 어떻게 움직였나 <span className="muted">전 종목 평균과의 차이</span></h3>
          {path.length === 0 ? <p className="muted">사례가 모자랍니다.</p> : (
            <table><tbody>
              {path.map(([day, v]) => (
                <tr key={day}><td>{day === '0' ? '산 날' : `${day}거래일 뒤`}</td><td className="path"><span className="share"><i style={{ width: `${(Math.abs(v) / top) * 100}%` }} /></span></td>
                  <td className="num"><Change value={v}>{percent(v)}</Change></td></tr>
              ))}
            </tbody></table>
          )}
        </div>
        <div>
          <h3>어떤 종목·장세에 어떤 방법이 맞나</h3>
          <table>
            <thead><tr><th>유형·장세</th><th>가장 나은 방법</th><th className="num">고른 기간</th><th className="num">확인 기간</th><th>매매에</th></tr></thead>
            <tbody>
              {Object.entries(e.contexts ?? {}).map(([key, c]) => (
                <tr key={key}><td>{contexts[key] ?? key}</td><td className="wrap">{c.fits ? exits[c.exit] ?? c.exit : '맞는 방법 없음'}</td>
                  <td className="num"><Change value={c.discovery}>{percent(c.discovery)}</Change></td><td className="num"><Change value={c.holdout}>{percent(c.holdout)}</Change></td>
                  <td>{!c.fits ? '사지 않음' : c.use ? '이 방법 사용' : '참고만'}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <h3>방법별 이익과 손실 <span className="muted">확인 기간, 비용을 뺀 실제 수익률</span></h3>
      <div className="scroll">
        <table>
          <thead><tr><th>파는 방법</th><th className="num">전 종목 평균보다</th><th className="num">한 번당 평균</th><th className="num">이긴 비율</th><th className="num">이길 때 평균</th><th className="num">질 때 평균</th><th className="num">최악 5%</th></tr></thead>
          <tbody>
            {methods.map(([how, m]) => (
              <tr key={how}><td>{exits[how] ?? how}{how === e.exit_now && <b> · 지금 사용</b>}</td>
                <td className="num"><Change value={m.holdout}>{percent(m.holdout)}</Change></td><td className="num"><Change value={m.net}>{percent(m.net)}</Change></td>
                <td className="num">{percent(m.win_rate, false)}</td><td className="num">{percent(m.average_gain)}</td><td className="num">{percent(m.average_loss)}</td><td className="num">{percent(m.worst)}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      {!!e.examples?.length && <>
        <h3>실제 사례 <span className="muted">가장 많이 번 것과 잃은 것</span></h3>
        <div className="scroll"><table><tbody>
          {e.examples.map((x) => <tr key={x.instrument_id + x.bought_on}><td><Stock item={x} /></td><td>{x.bought_on} → {x.sold_on}</td><td className="num"><Change value={x.return}>{percent(x.return)}</Change></td></tr>)}
        </tbody></table></div>
      </>}
    </Card>
  )
}

export function Playbook() {
  const [chosen, setChosen] = useState<string>()
  return (
    <Load<IssuePlaybook[]> path="/market/issue-playbooks?limit=1" empty="아직 배우지 않았습니다. 수집 화면의 지금 실행에서 '이슈별 대응 다시 배우기'를 누르면 시작합니다.">
      {([book]) => {
        const { summary: s } = book, past = s.rehearsal
        const rows = [...book.entries].sort((a, b) => ORDER.indexOf(a.grade_now) - ORDER.indexOf(b.grade_now) || (b.holdout?.mean ?? -9) - (a.holdout?.mean ?? -9))
        const shown = rows.filter((e) => e.grade_now !== 'insufficient'), few = rows.length - shown.length
        const detail = shown.find((e) => e.signal === chosen) ?? shown[0]
        return (
          <>
    <Card title="이슈별 대응" note="과거 자료로 시작하고, 모의매매를 시작한 뒤로는 그 결과로 살 양과 파는 방법을 매일 고칩니다. 돈이 모자라 못 산 이슈도 모두 가상으로 매매해 배웁니다.">
              {book.synthetic && <p className="notice"><b>! 합성 데이터로 배운 결과라 의미가 없습니다.</b></p>}
              <p className="muted">{s.live_start ? <b>모의매매 {s.live_days ?? 0}거래일째 학습 중</b> : '모의매매 시작 전'} · 과거 자료 {s.start}부터 · {time(book.created_at)} 학습</p>
              {!!past?.trades && (
                <p>과거 앞 기간에 배운 대로 뒤 기간을 매매했다면 <b><Change value={past.return}>{percent(past.return)}</Change></b>
                  <span className="muted"> · 최대 하락 {percent(past.max_drawdown)} · {past.trades.toLocaleString('ko-KR')}번 거래 · 어림 계산</span></p>
              )}
              <div className="scroll">
                <table>
                  <thead><tr><th>이슈</th><th>판정</th><th>지금 파는 방법</th><th>사는 때</th><th className="num">과거 성적</th><th className="num">모의매매 성적</th><th className="num">모의매매 사례</th><th>모의매매에서 배운 것</th></tr></thead>
                  <tbody>
                    {shown.map((e) => (
                      <tr key={e.signal}>
                        <td className="wrap"><button type="button" className="plain" aria-pressed={e === detail} onClick={() => setChosen(e.signal)}>{e.label}</button></td><td>{GRADES[e.grade_now]}</td><td>{e.grade_now === 'avoid' ? '사지 않음' : e.exit_now_label}</td><td>{whenToBuy(e)}</td>
                        <td className="num"><Change value={e.holdout?.mean ?? null}>{percent(e.holdout?.mean)}</Change></td>
                        <td className="num"><b><Change value={live(e)?.mean ?? null}>{percent(live(e)?.mean)}</Change></b></td>
                        <td className="num">{(live(e)?.events ?? 0).toLocaleString('ko-KR')}</td><td>{learned(e)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="muted">값은 같은 기간 전 종목 평균보다 더 번 것에서 비용을 뺀 한 번당 평균입니다. 과거 성적은 방법을 고르는 데 쓰지 않은 뒤 기간의 것입니다.{few > 0 && ` 사례가 모자란 이슈 ${few}개는 뺐습니다.`} 이슈를 누르면 연구 내용이 아래에 나옵니다.</p>
    </Card>
            <Conditions items={s.conditions ?? []} />
            {detail && <Study e={detail} exits={s.exits ?? {}} contexts={s.contexts ?? {}} />}
          </>
        )
      }}
    </Load>
  )
}

export function IssueCard({ state: s }: { state: IssueState }) {
  const held = Object.entries(s.positions ?? {}), closed = (s.closed ?? []).slice(0, 8)
  return (
    <Card title="이슈 매매" note={s.market ? `지금은 ${s.market === 'down' ? '하락장: 하락장에서도 통한 이슈만 삽니다' : '상승장'} · 쓸 수 있는 이슈 ${s.usable ?? 0}개` : undefined}>
      {held.length === 0 ? <p className="muted">{s.note === 'no issue playbook yet' ? '아직 배운 것이 없어 사지 않습니다.' : '근거 있는 이슈가 난 종목이 없어 현금으로 둡니다.'}</p> : (
        <div className="scroll">
          <table>
            <thead><tr><th>종목</th><th>이슈</th><th>판정</th><th>파는 때</th><th>산 날</th></tr></thead>
            <tbody>
              {held.map(([id, p]) => (
                <tr key={id}><td><Stock item={{ instrument_id: id, name: p.name }} /></td><td className="wrap">{p.label}</td><td>{GRADES[p.grade] ?? p.grade}</td>
                  <td className="wrap">{p.selling ? `매도 주문 중 (${p.selling})` : p.exit_label}{p.basis && p.basis !== '전체' && <span className="muted"> · {p.basis}</span>}</td><td>{p.bought_on ?? '주문 중'}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {closed.length > 0 && (
        <div className="scroll">
          <table>
            <thead><tr><th>판 종목</th><th>이슈</th><th>기간</th><th className="num">결과</th></tr></thead>
            <tbody>
              {closed.map((t) => (
                <tr key={t.instrument_id + t.sold_on}><td><Stock item={t} /></td><td className="wrap">{t.label}</td><td>{t.bought_on} → {t.sold_on}</td>
                  <td className="num"><Change value={t.return}>{percent(t.return)}</Change></td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!!s.paused?.length && <p className="muted">모의매매에서 계속 잃어 멈춘 이슈: {s.paused.map((p) => p.label).join(', ')}</p>}
    </Card>
  )
}
