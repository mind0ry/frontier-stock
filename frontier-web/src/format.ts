// 표시 형식: 금액·비율·시각을 한국어 화면용 문자열로 바꾸고, 코드 값을 한국어 이름으로 바꾼다.

export function money(value: string | null, currency: string): string {
  if (value === null) return '–'
  const digits = currency === 'KRW' ? 0 : 2
  const text = Number(value).toLocaleString('ko-KR', { minimumFractionDigits: digits, maximumFractionDigits: digits })
  return currency === 'KRW' ? `${text}원` : `$${text}`.replace('$-', '-$')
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
  broker_mock: '모의 체결 계좌', shadow: '검증 전용 계좌', open: '정상', blocked: '매수 차단',
  queued: '대기', pending: '다음 장 대기', running: '진행 중', succeeded: '완료', failed: '실패', cancelled: '취소', filled: '체결',
  ceo: 'CEO 지시', schedule: '정기', event: '시장 이벤트', employee: '직원 요청',
  disclosure: '공시', news: '뉴스',
  earnings: '실적', risk: '위험', capital: '자본', contract: '계약', structure: '지배구조', management: '경영진',
  daily_pipeline: '일일 수집·전략 실행', ingest_daily_bars: '일봉 수집', ingest_instruments: '종목 수집', ingest_news: '뉴스·공시 수집',
  backtest: '백테스트', walk_forward: '워크포워드', portfolio_backtest: '다종목 백테스트', replay: '과거 재현', run_strategy: '전략 실행',
}

export const label = (code: string): string => LABELS[code] ?? code
