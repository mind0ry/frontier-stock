// 조건 연구 화면: 전 종목에 조건을 적용해 모의로 사고판 연구의 결과. 사서 이익이 확인된 조건과 피할 조건을 나눠 보여 준다. 조회 전용이다.
import { useState } from 'react'
import type { Job, PatternResult, PatternStudy, PatternStudySummary, PickBacktest } from './api'
import { DayTradeCheck } from './daytrade'
import { percent, time } from './format'
import { Playbook } from './issues'
import { Card, Change, Load, Segmented } from './ui'

const GROUPS: Record<string, string> = { all: '전체', large: '거래 많은 200종목', small: '그 밖의 종목' }

/** 확인된 결과를 쓸모에 따라 나눈다. 비용을 빼면 남지 않는 조건은 사는 규칙이 아니다. */
export function verdict(r: Pick<PatternResult, 'status' | 'direction' | 'net_return'>): 'buy' | 'cost' | 'avoid' | 'unclear' | 'none' {
  if (r.status === 'confirmed') return r.direction === 'down' ? 'avoid' : (r.net_return ?? 0) > 0 ? 'buy' : 'cost'
  return r.status === 'inconclusive' || r.status === 'refuted' ? 'unclear' : 'none'
}

/** 해마다 같은 방향이었는지: [같은 방향인 해, 전체 해] */
export function steady(r: Pick<PatternResult, 'direction' | 'by_year'>): [number, number] {
  const years = Object.values(r.by_year ?? {})
  return [years.filter((v) => (r.direction === 'down' ? v < 0 : v > 0)).length, years.length]
}

const VIEWS = { buy: '사서 이익', avoid: '피할 조건', cost: '비용 빼면 손해', unclear: '재확인 실패', none: '효과 없음·표본 부족' }
const EMPTY = {
  buy: '사서 이익이 난다고 확인된 조건이 아직 없습니다.', avoid: '피할 조건으로 확인된 것이 없습니다.', cost: '해당하는 조건이 없습니다.',
  unclear: '해당하는 조건이 없습니다.', none: '해당하는 조건이 없습니다.',
}

/** 규칙 조합 비교: 고르는 기간의 성적 순으로 놓고, 확인 기간의 성적을 강조한다 */
function Comparison() {
  return (
    <Card title="규칙 조합 비교" note="앞 기간 성적 순. 뒤 기간(확인 기간)에서도 통하는지 봅니다.">
      <Load<(Job & { result: PickBacktest | null })[]> path="/market/jobs?kind=pick_backtest&status=succeeded&limit=1" empty="아직 비교한 적이 없습니다. 수집 화면의 지금 실행에서 시작할 수 있습니다.">
        {([job]) => {
          const r = job.result
          if (!r) return <p className="muted">결과가 없습니다.</p>
          const rows = r.variants.filter((v) => v.all).sort((a, b) => (b.discovery?.return ?? -9) - (a.discovery?.return ?? -9))
          const skipped = r.variants.filter((v) => !v.all)
          const beat = (v: PickBacktest['variants'][number]) => (v.holdout && r.market?.holdout ? v.holdout.return - r.market.holdout.return : null)
          return (
            <>
              <p className="muted">{r.start} ~ {r.end} · {time(job.created_at)} 실행{r.synthetic && ' · 합성 데이터라 의미가 없습니다'}</p>
              <div className="scroll">
                <table>
                  <thead><tr><th>조합</th><th className="num">고르는 기간</th><th className="num">확인 기간</th><th className="num">확인 기간 시장 대비</th><th className="num">한 해 평균</th><th className="num">최대 하락</th><th className="num">달마다 바뀌는 비율</th></tr></thead>
                  <tbody>
                    {rows.map((v) => (
                      <tr key={v.name}>
                        <td className="wrap">{v.name}{!!v.resting && <span className="muted"> · {v.resting}달 쉼</span>}</td>
                        <td className="num"><Change value={v.discovery?.return ?? null}>{percent(v.discovery?.return)}</Change></td>
                        <td className="num"><b><Change value={v.holdout?.return ?? null}>{percent(v.holdout?.return)}</Change></b></td>
                        <td className="num"><Gap value={beat(v)} /></td>
                        <td className="num">{percent(v.all?.yearly_rate)}</td>
                        <td className="num">{percent(v.all?.max_drawdown)}</td>
                        <td className="num">{percent(v.turnover, false)}</td>
                      </tr>
                    ))}
                    {r.market?.all && (
                      <tr>
                        <td className="muted">시장 ETF (그냥 들고 있기)</td><td className="num">{percent(r.market.discovery?.return)}</td>
                        <td className="num">{percent(r.market.holdout?.return)}</td><td className="num">–</td>
                        <td className="num">{percent(r.market.all.yearly_rate)}</td><td className="num">{percent(r.market.all.max_drawdown)}</td><td className="num">–</td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
              {skipped.length > 0 && <p className="muted">자료가 없어 계산하지 않은 조합 {skipped.length}개: {skipped.map((v) => v.name).join(', ')}</p>}
            </>
          )
        }}
      </Load>
    </Card>
  )
}

export function ResearchPage({ detail }: { detail: string }) {
  return (
    <>
      <Playbook />
      <DayTradeCheck />
      <Comparison />
      <Studies detail={detail} />
    </>
  )
}

function Studies({ detail }: { detail: string }) {
  return (
    <Load<PatternStudySummary[]> path="/market/pattern-studies?limit=20" empty="아직 연구가 없습니다. 전 종목 시세를 받은 뒤 실행할 수 있습니다.">
      {(items) => (
        <>
          {items.length > 1 && (
            <div className="chips">
              {items.map((s) => <a className="badge" key={s.id} href={`#research/${s.id}`} aria-current={s.id === (detail || items[0].id) ? 'true' : undefined}>{time(s.created_at)}</a>)}
            </div>
          )}
          <Study key={detail || items[0].id} id={detail || items[0].id} />
        </>
      )}
    </Load>
  )
}

function Study({ id }: { id: string }) {
  const [view, setView] = useState<keyof typeof VIEWS | null>(null)
  return (
    <Load<PatternStudy> path={`/market/pattern-studies/${encodeURIComponent(id)}`}>
      {({ summary: s, results, labels, synthetic }) => {
        const count = (key: keyof typeof VIEWS) => results.filter((r) => verdict(r) === key).length
        // 처음에는 쓸모 있는 결과부터 보여 준다
        const shown = view ?? (count('buy') ? 'buy' : 'avoid')
        const rows = results.filter((r) => verdict(r) === shown).sort((a, b) => Math.abs(b.holdout?.mean ?? 0) - Math.abs(a.holdout?.mean ?? 0))
        return (
          <>
            <Card title={count('buy') ? `사서 이익이 확인된 조건 ${count('buy')}개` : '사서 이익이 확인된 조건은 아직 없습니다'}
              note={`${s.start} ~ ${s.end} · ${s.instruments.toLocaleString('ko-KR')}종목 · 가상 거래 ${s.simulated_trades.toLocaleString('ko-KR')}건 · 매매 비용 ${(s.round_trip_cost * 100).toFixed(2)}%`}>
              <p>피할 조건으로 확인된 것은 {count('avoid')}개입니다. {synthetic && '합성 데이터로 돌린 결과라 의미가 없습니다.'}</p>
            </Card>
            <Card title="조건별 결과">
              <Segmented label="결과 종류" value={shown} onChange={setView}
                options={Object.fromEntries(Object.entries(VIEWS).map(([k, v]) => [k, `${v} ${count(k as keyof typeof VIEWS)}`])) as Record<keyof typeof VIEWS, string>} />
              {rows.length === 0 ? <p className="muted">{EMPTY[shown]}</p> : (
                <div className="scroll">
                  <table>
                    <thead><tr><th>조건</th><th>대상</th><th className="num">보유</th><th className="num">찾은 기간</th><th className="num">확인 기간</th><th className="num">비용 뺀 값</th><th className="num">같은 방향인 해</th><th className="num">이긴 비율</th><th className="num">사례</th></tr></thead>
                    <tbody>
                      {rows.map((r) => (
                        <tr key={`${r.signal}-${r.group}-${r.horizon}`}>
                          <td className="wrap">{labels?.[r.signal] ?? r.signal}</td><td>{GROUPS[r.group] ?? r.group}</td><td className="num">{r.horizon}일</td>
                          <td className="num"><Gap value={r.discovery?.mean} /></td><td className="num"><b><Gap value={r.holdout?.mean} /></b></td>
                          <td className="num"><Gap value={r.net_return} /></td>
                          <td className="num" title={Object.entries(r.by_year ?? {}).map(([y, v]) => `${y}년 ${percent(v)}p`).join('\n')}>{steady(r)[1] ? `${steady(r)[1]}년 중 ${steady(r)[0]}년` : '–'}</td>
                          <td className="num">{percent(r.holdout?.win_rate ?? null, false)}</td>
                          <td className="num">{r.holdout?.events.toLocaleString('ko-KR') ?? '–'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <p className="muted">값은 같은 날 전 종목 평균과의 차이입니다.</p>
            </Card>
          </>
        )
      }}
    </Load>
  )
}

const Gap = ({ value }: { value: number | null | undefined }) => <Change value={value ?? null}>{value == null ? '–' : `${percent(value)}p`}</Change>
