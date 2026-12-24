// 단타 계좌: 오늘의 거래와 손실 한도(모의투자 화면), 저장된 1분 시세로 돌려 본 검증 결과(조건 연구 화면).
import type { Account, DayTradeBacktest, DayTradeState, Job, MinuteCoverage } from './api'
import { money, percent, signedMoney, time } from './format'
import { Card, Change, Load, Stock } from './ui'

const HALTS: Record<string, string> = { daily_loss: '하루 손실 한도', loss_streak: '연속 손실', monthly_loss: '한 달 손실 한도', max_trades: '거래 횟수 소진' }

/** 오늘 잃은 돈이 하루 한도의 몇 %인지 (이익이면 0) */
export function lossUsed(pnl: string, limit: string): number {
  const used = -Number(pnl) / Number(limit)
  return Number.isFinite(used) ? Math.min(Math.max(used, 0), 1) : 0
}

/** 오늘 이 규칙과 금액을 쓰는 이유 */
export function planText({ reason, size, days }: Pick<NonNullable<DayTradeState['plan']>, 'reason' | 'size' | 'days'>): string {
  if (reason === 'learning') return `${days}일째 배우는 중이라 금액을 절반만 씁니다`
  if (reason === 'stopped') return `모의매매 ${days}일 동안 잃어서 쉽니다. 가상으로는 계속 돌려 보고 나아지면 다시 시작합니다`
  return `모의매매 ${days}일 학습${reason === 'switched' ? ', 더 나은 규칙으로 바꿈' : ''}${size < 1 ? `, 성적이 나빠 금액을 ${Math.round(size * 100)}%로 줄임` : ''}`
}

export function DayTradeCard({ account }: { account: Account & { strategy_state: DayTradeState } }) {
  const { strategy_state: s, currency } = account
  const used = lossUsed(s.pnl, s.limits.per_day)
  return (
    <Card title="오늘의 단타" note={`${s.day}${s.last_bar ? ` · ${s.last_bar}까지 반영` : ' · 아직 시세 없음'}${s.final ? ' · 마감' : ''} · 하루를 넘겨 들고 가지 않습니다`}>
      {s.halted_label && <p className="notice" role="status"><b>! {s.halted_label}</b></p>}
      <dl className="facts">
        <div><dt>오늘 손익</dt><dd><Change value={Number(s.pnl)}>{signedMoney(s.pnl, currency)}</Change></dd></div>
        <div><dt>거래</dt><dd>{s.trades.length}번 <span className="muted">중 {s.wins}번 이익 · 최대 {s.rules.max_trades}번</span></dd></div>
        <div><dt>한 번에 잃을 수 있는 돈</dt><dd>{money(s.limits.per_trade, currency)} <span className="muted">자본의 {s.rules.risk_per_trade}%</span></dd></div>
        <div><dt>한 종목에 넣는 돈</dt><dd>{money(s.limits.per_position, currency)} <span className="muted">까지</span></dd></div>
        <div><dt>하루 손실 한도</dt><dd>{money(s.limits.per_day, currency)} <span className="muted">자본의 {s.rules.daily_loss}% · {Math.round(used * 100)}% 사용</span></dd></div>
      </dl>
      {s.market_change != null && (
        <p className="muted">오늘 장 {percent(Number(s.market_change) / 100)}{!!s.weak_market && ` · 장이 약해 사지 않은 신호 ${s.weak_market}번`}{s.market_trend === 'bear' && ' · 하락 추세라 금액을 절반으로 줄였습니다'}</p>
      )}
      <div className="meter" role="img" aria-label={`하루 손실 한도의 ${Math.round(used * 100)}% 사용`}><i style={{ width: `${used * 100}%` }} /></div>
      {s.plan && <p><b>{s.plan.label}</b> <span className="muted">{planText(s.plan)}</span></p>}
      {!!s.ranking?.length && (
        <details>
          <summary>배우는 중인 규칙 {s.ranking.length}벌의 성적</summary>
          <div className="scroll"><table>
            <thead><tr><th>규칙</th><th className="num">하루 평균</th><th className="num">합계</th><th className="num">가장 나쁜 날</th></tr></thead>
            <tbody>
              {s.ranking.map((r) => (
                <tr key={r.variant}><td>{r.label}{r.variant === s.plan?.variant && <b> · 지금 사용</b>}</td><td className="num"><Change value={r.mean}>{percent(r.mean)}</Change></td>
                  <td className="num"><Change value={r.total}>{percent(r.total)}</Change></td><td className="num">{percent(r.worst)}</td></tr>
              ))}
            </tbody>
          </table></div>
        </details>
      )}
      {s.open.length > 0 && (
        <div className="scroll">
          <table>
            <thead><tr><th>들고 있는 종목</th><th>산 시각</th><th className="num">수량</th><th className="num">산 값</th><th className="num">손절가</th><th className="num">목표가</th></tr></thead>
            <tbody>
              {s.open.map((p) => (
                <tr key={p.instrument_id}><td><Stock item={p} /></td><td>{p.at}</td><td className="num">{p.quantity.toLocaleString('ko-KR')}</td>
                  <td className="num">{money(p.entry, currency)}</td><td className="num">{p.stop ? money(p.stop, currency) : '–'}</td>
                  <td className="num">{p.target ? money(p.target, currency) : '–'}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {s.trades.length === 0 ? <p className="muted">{s.open.length ? '아직 끝난 거래가 없습니다.' : `오늘 본 ${s.watched}종목 가운데 조건에 맞는 것이 아직 없습니다.`}</p> : (
        <div className="scroll">
          <table>
            <thead><tr><th>끝난 거래</th><th>시각</th><th className="num">산 값</th><th className="num">판 값</th><th>판 이유</th><th className="num">손익</th></tr></thead>
            <tbody>
              {s.trades.map((t) => (
                <tr key={t.instrument_id}><td><Stock item={t} /></td><td>{t.bought_at}→{t.sold_at}</td>
                  <td className="num">{money(t.entry, currency)}</td><td className="num">{money(t.exit, currency)}</td><td>{t.reason_label}</td>
                  <td className="num"><Change value={Number(t.pnl)}>{signedMoney(t.pnl, currency)}</Change></td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

/** 단타 규칙을 저장된 1분 시세로 돌려 본 결과. 날이 모자라면 믿을 수 없다고 먼저 말한다 */
export function DayTradeCheck() {
  return (
    <Card title="단타 규칙 검증" note="모의 계좌와 같은 규칙, 같은 손실 한도로 지난 날들을 다시 돌려 봅니다.">
      <Load<MinuteCoverage[]> path="/market/minute-bars">
        {(rows) => <p className="muted">{rows.length === 0 ? '1분 시세가 아직 없습니다. KIS를 연결한 날부터 쌓입니다.'
          : rows.map((r) => `1분 시세 ${r.days}거래일 치 (${r.instruments}종목, ${time(r.last_bar_at)}까지)`).join(' · ')}</p>}
      </Load>
      <Load<(Job & { result: DayTradeBacktest | null })[]> path="/market/jobs?kind=day_trade_backtest&status=succeeded&limit=1" empty="아직 검증한 적이 없습니다. 수집 화면의 지금 실행에서 시작할 수 있습니다.">
        {([job]) => {
          const r = job.result
          if (!r || r.days === 0) return <p className="muted">검증할 1분 시세가 없었습니다.</p>
          return (
            <>
              {r.synthetic ? <p className="notice"><b>! 합성 데이터로 돌린 결과라 의미가 없습니다.</b></p>
                : !r.enough && <p className="notice"><b>! {r.days}거래일뿐이라 우연과 구분할 수 없습니다.</b> 60거래일 넘게 쌓인 뒤에 판단하세요.</p>}
              <dl className="facts">
                <div><dt>기간</dt><dd>{r.start} ~ {r.end} <span className="muted">{r.days}거래일</span></dd></div>
                <div><dt>수익률</dt><dd><Change value={Number(r.return)}>{percent(r.return)}</Change></dd></div>
                <div><dt>거래</dt><dd>{r.trades}번 <span className="muted">이익 난 비율 {percent(r.win_rate, false)}</span></dd></div>
                <div><dt>가장 나빴던 하루</dt><dd>{percent(r.worst_day)}</dd></div>
                <div><dt>최대 하락</dt><dd>{percent(r.max_drawdown)}</dd></div>
                <div><dt>평균 이익 / 평균 손실</dt><dd>{r.average_win ? signedMoney(r.average_win, 'KRW') : '–'} / {r.average_loss ? signedMoney(r.average_loss, 'KRW') : '–'}</dd></div>
              </dl>
              <p className="muted">
                판 이유: {Object.values(r.exits).map((e) => `${e.label} ${e.count}번`).join(', ') || '없음'}
                {Object.keys(r.halts).length > 0 && ` · 멈춘 날: ${Object.entries(r.halts).map(([key, h]) => `${HALTS[key] ?? key} ${h.count}일`).join(', ')}`}
              </p>
            </>
          )
        }}
      </Load>
    </Card>
  )
}
