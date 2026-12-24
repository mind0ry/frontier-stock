// 표시 형식: 금액·비율·시각을 한국어 화면용 문자열로 바꾸고, 코드 값을 한국어 이름으로 바꾼다.
import type { JobSchedule } from './api'

export function money(value: string | null, currency: string): string {
  if (value === null) return '–'
  const digits = currency === 'KRW' ? 0 : 2
  const text = Number(value).toLocaleString('ko-KR', { minimumFractionDigits: digits, maximumFractionDigits: digits })
  return currency === 'KRW' ? `${text}원` : `$${text}`.replace('$-', '-$')
}

/** 손익 금액: 이익이면 +를 붙인다. 반올림해서 0이면 부호가 없다. */
export function signedMoney(value: string | number, currency: string): string {
  const digits = currency === 'KRW' ? 0 : 2
  const rounded = Number(Number(value).toFixed(digits)) || 0
  return `${rounded > 0 ? '+' : ''}${money(String(rounded), currency)}`
}

/** 0.0123 → "+1.23%". 부호를 붙이지 않으려면 signed=false */
export function percent(value: string | number | null | undefined, signed = true): string {
  if (value === null || value === undefined) return '–'
  const number = Number(value) * 100
  const text = `${number.toFixed(signed ? 2 : 0)}%`
  return signed && number > 0 ? `+${text}` : text
}

export function time(value: string, dateOnly = false): string {
  return new Date(value).toLocaleString('ko-KR', {
    timeZone: 'Asia/Seoul', month: 'numeric', day: 'numeric',
    ...(dateOnly ? {} : { hour: '2-digit', minute: '2-digit', hour12: false }),
  })
}

/** 외부에서 온 주소는 http(s)만 링크로 쓴다 (javascript: 등 차단) */
export function safeUrl(url: string): string | undefined {
  return /^https?:\/\//i.test(url) ? url : undefined
}

const LABELS: Record<string, string> = {
  BUY: '매수', ADD: '추가 매수', HOLD: '보유', SELL: '매도', WAIT: '관망', buy: '매수', sell: '매도',
  proposed: '검토 대기', approved: '승인', rejected: '거절', submitted: '주문 진행 중', shadowed: '검증만 함', executed: '모의 체결', execution_failed: '체결 실패', recorded: '기록만',
  accepted: '접수', submitting: '전송 중', partially_filled: '일부 체결', broker_rejected: '증권사 거절', not_at_broker: '전송 안 됨',
  broker_mock: '모의 체결 계좌', shadow: '검증 전용 계좌', live: '실제 계좌', open: '정상', blocked: '매수 차단',
  queued: '대기', pending: '다음 장 대기', running: '진행 중', succeeded: '완료', failed: '실패', cancelled: '취소', filled: '체결',
  completed: '완료', stopped_budget: '사용량 초과로 중단', testing: '재확인 중', confirmed: '확인됨', refuted: '틀림', inconclusive: '판단 불가',
  dev: '개발', paper: '모의', ai: 'AI', quant: '규칙', index: '지수', quant_ai: '규칙+AI', ai_memory: 'AI+기억', ai_team: 'AI 팀',
  ceo: 'CEO 지시', schedule: '정기', event: '시장 이벤트', employee: '직원 요청',
  disclosure: '공시', news: '뉴스',
  earnings: '실적', risk: '위험', capital: '자본', contract: '계약', structure: '지배구조', management: '경영진',
  daily_pipeline: '일일 수집·전략 실행', ingest_daily_bars: '일봉 수집', ingest_instruments: '종목 수집', ingest_news: '뉴스·공시 수집', ingest_market_bars: '전 종목 시세 수집', ingest_financials: '재무 수집', ingest_macro: '경제지표 수집', pattern_study: '모의 매매 연구', ingest_listed_shares: '상장주식수 수집', pick_backtest: '규칙 조합 비교', issue_playbook: '이슈별 대응 학습', ingest_minute_bars: '1분 시세 수집', day_trade_backtest: '단타 규칙 검증', day_trade: '단타', mix: '투자방식 나눔',
  backtest: '백테스트', walk_forward: '워크포워드', portfolio_backtest: '다종목 백테스트', replay: '과거 재현', run_strategy: '전략 실행',
  count_drop: '종목 수가 평소보다 크게 줄었음', bad_prices: '시가·종가가 고가·저가 범위를 벗어남', big_moves: '분할을 반영하고도 하루 31% 넘게 움직임',
  data_go_kr: '국내 시세', kis: 'KIS 시세', 'fixture-synthetic': '합성 시세',
  momentum: '모멘텀', buy_and_hold: '단순 보유', sma_cross: '이동평균 교차', capital_raise_pause: '유상증자 회피', market_pick: '전 종목 규칙',
}

export const label = (code: string): string => LABELS[code] ?? code

const DAYS = ['월', '화', '수', '목', '금', '토', '일']

/** 일정이 도는 때를 한 줄로: 평일 08:00~18:30 15분마다 (거래일만) */
export function scheduleText(s: Pick<JobSchedule, 'weekdays' | 'local_time' | 'repeat_minutes' | 'until_time' | 'calendar'>): string {
  const days = s.weekdays.join() === '0,1,2,3,4' ? '평일' : s.weekdays.length === 7 ? '매일' : s.weekdays.map((d) => DAYS[d]).join('·')
  const hours = s.repeat_minutes && s.until_time ? `${s.local_time}~${s.until_time} ${s.repeat_minutes}분마다` : s.local_time
  return `${days} ${hours}${s.calendar ? ' (거래일만)' : ''}`
}
