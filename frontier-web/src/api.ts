// core API 호출과 응답 타입. 계약 원본은 frontier-core/contracts/openapi-v1.json이며 화면에서 쓰는 항목만 적는다.
// 금액·비율은 정밀도를 지키려고 문자열로 온다.

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string) {
    super(code)
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    method,
    // X-Frontier-Control: 다른 사이트의 페이지는 이 헤더를 붙여 보낼 수 없다. 서버는 제어 요청에 이 헤더를 요구한다
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json', 'X-Frontier-Control': '1' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new ApiError(response.status, data?.detail?.code ?? `http_${response.status}`)
  }
  return response.status === 204 ? (undefined as T) : response.json()
}

export const get = <T>(path: string) => request<T>('GET', path)
/** 제어 API(/control)에 바꾸는 요청을 보낸다. 다른 경로는 화면 로그인으로 바꿀 수 없다. */
export const control = <T>(method: 'POST' | 'PUT', path: string, body: unknown) => request<T>(method, `/control${path}`, body)
export const login = (password: string) => request('POST', '/session', { password })
export const logout = () => request('DELETE', '/session')

export interface System {
  ai_provider: string
  live_trading: boolean
  services: Record<string, boolean>
  tasks: Record<string, number>
}

export interface Employee {
  id: string
  display_name: string
  responsibilities: string
}

export interface Task {
  id: string
  employee_id: string
  title: string
  status: string
  origin: string
  run_mode: string
  result: string | null
  error: string | null
  created_at: string
}

export interface Decision {
  id: string
  employee_id: string
  instrument_id: string
  action: string
  quantity: number | null
  rationale: string
  confidence: string | null
  mode: string
  status: string
  context_snapshot: { data?: { synthetic?: boolean; name?: string } | null }
  reviewer_id: string | null
  review_note: string | null
  as_of: string | null
  created_at: string
}

export interface Evaluation {
  decision_id: string
  horizon_days: number
  status: string
  price_return: string | null
  market_return: string | null
  hit: boolean | null
}

export interface EmployeeScore {
  employee_id: string
  horizon_days: number
  evaluated: number
  directional: number
  hit_rate: number | null
  avg_directional_return: number | null
  market_compared: number
  avg_directional_excess_return: number | null
}

export interface Position {
  instrument_id: string
  name?: string | null
  quantity: number
  avg_price: string
  last_price: string
  market_value: string
  unrealized_pnl: string
}

/** 한 계좌 안의 투자방식 하나. weight 목표 %, actual 지금 % */
export interface AllocationPart {
  key: string
  label: string
  weight: number
  value: string
  actual: string
  profit: string | null
}

export interface Account {
  id: string
  name: string
  currency: string
  initial_cash: string
  cash: string
  equity: string
  return: string
  strategy: string | null
  allow_synthetic: boolean
  positions: Position[]
  performance: { closed_trades?: number; win_rate?: number | null }
  /** 투자방식을 나눈 계좌(mix)는 선정 기록 안의 day_trade에 단타 상태가 있다 */
  strategy_state?: (Selection & { day_trade?: DayTradeState; issue?: IssueState }) | DayTradeState | null
  allocation?: AllocationPart[] | null
  /** 출금 예정 금액(매수에 쓰지 않음)과 그 금액에 모자란 현금 */
  reserved_cash?: string
  reserve_shortfall?: string
  /** 지금까지의 출금 - 입금 (더 넣었으면 음수). return은 입출금의 영향을 뺀 수익률이다 */
  withdrawn?: string
}

/** 전 종목 규칙 계좌가 마지막으로 고른 종목과 피한 종목·이유 */
export interface Selection {
  trade_date?: string
  candidates?: number
  unaffordable?: number
  labels?: Record<string, string>
  picked?: { instrument_id: string; name?: string | null; reasons?: string[] }[]
  excluded?: { instrument_id: string; name?: string | null; reasons: string[] }[]
  kept_unsold?: string[]
  /** 하락장에 쉬는 규칙을 켠 계좌에만 있다 */
  market_trend?: string | null
  resting?: boolean
}

/** 모의 계좌에 넣거나 뺀 돈의 기록 */
export interface CashFlow {
  id: string
  kind: 'withdrawal' | 'deposit'
  amount: string
  note: string | null
  recorded_at: string
}

/** 전 종목 규칙 계좌의 선정 한 번과 그 뒤 성적 (종목별 같은 비중 평균, 비용 제외) */
export interface SelectionResult {
  trade_date: string
  start: string | null
  end: string | null
  ongoing: boolean
  resting: boolean
  picked: number
  picked_return: number | null
  excluded: number
  excluded_return: number | null
  difference: number | null
}

export interface EquityPoint {
  date: string
  equity: string
  /** 그때까지의 출금 - 입금과, 돈을 넣거나 빼지 않았다면의 평가액 */
  withdrawn?: string
  adjusted_equity?: string | null
  benchmark_equity: string | null
  /** 첫 비교 가능 기록부터의 시장 ETF 누적 수익률 */
  market_return?: string | null
}

/** 최근 거래일 시세의 점검 결과 */
export interface DataQuality {
  last_trade_date: string | null
  days_checked: number
  issues: { code: string; trade_date: string; count: number; examples: string[] }[]
}

/** 출처별 시세가 어디까지 들어왔는지 */
export interface DataStatus {
  source: string
  currency: string
  last_trade_date: string | null
  expected_trade_date?: string | null
  instruments?: number
  missing_sessions: number
}

export interface Order {
  id: string
  instrument_id: string
  name?: string | null
  side: string
  quantity: number
  filled_quantity: number
  status: string
  fill_price: string | null
  reject_reason: string | null
  created_at: string
}

export interface News {
  id: string
  kind: string
  title: string
  url: string
  publisher: string
  category: string | null
  instrument_ids: string[]
  published_at: string
  date_only: boolean
  synthetic: boolean
}

export interface Job {
  id: string
  kind: string
  status: string
  error: string | null
  created_at: string
  finished_at: string | null
}

/** 조건별 모의 매매 연구 */
export interface PatternStudySummary {
  id: string
  synthetic: boolean
  summary: {
    start: string; end: string; split_date: string; instruments: number; round_trip_cost: number; simulated_trades: number
  }
  created_at: string
}

interface Measured { mean: number; win_rate: number; events: number }

export interface PatternResult {
  signal: string
  group: string
  horizon: number
  status: string
  direction: string | null
  discovery: Measured | null
  holdout: Measured | null
  net_return: number | null
  /** 해마다의 평균 초과수익 */
  by_year?: Record<string, number>
}

export interface PatternStudy extends PatternStudySummary {
  results: PatternResult[]
  labels?: Record<string, string>
}

/** 규칙 조합의 한 기간 성적 */
export interface Span { start: string; end: string; return: number; yearly_rate: number | null; max_drawdown: number }

/** 전 종목 규칙 계좌의 규칙 조합을 과거 자료로 비교한 결과 (작업 pick_backtest의 result) */
export interface PickBacktest {
  start: string
  end: string
  instruments: number
  synthetic: boolean
  market: { all: Span | null; discovery: Span | null; holdout: Span | null } | null
  variants: {
    name: string
    missing: string[]
    turnover?: number | null
    resting?: number
    periods?: number
    all: Span | null
    discovery: Span | null
    holdout: Span | null
  }[]
}

/** 이슈 하나에 대해 과거에서 배운 대응 */
export interface IssueEntry {
  signal: string
  label: string
  grade: string
  exit: string | null
  exit_label: string | null
  events: number
  discovery?: { mean: number; win_rate: number } | null
  holdout?: { mean: number; win_rate: number } | null
  works_in?: { up: boolean; down: boolean }
  /** 모의매매에서 배운 지금의 대응. size는 살 양의 배수(0이면 쉼), live는 매도 방법별 모의매매 기록 */
  grade_now: string
  exit_now: string | null
  exit_now_label: string | null
  size: number
  change: string | null
  /** 연구 내용: 해마다의 횟수와 성적, 산 뒤 며칠째의 평균 움직임, 방법별 이익·손실, 유형·장세별로 나은 방법, 실제 사례 */
  events_by_year?: Record<string, number>
  by_year?: Record<string, number>
  path?: Record<string, number>
  methods?: Record<string, { discovery: number | null; holdout: number | null; net: number; win_rate: number; average_gain: number; average_loss: number; worst: number }>
  contexts?: Record<string, { exit: string; discovery: number; holdout: number | null; fits: boolean; use: boolean }>
  examples?: { instrument_id: string; name?: string | null; bought_on: string; sold_on: string; return: number }[]
  live: Record<string, { events: number; mean: number; win_rate: number }>
}

/** 전 종목 규칙이 피하거나 먼저 담는 조건 */
export interface LearnedCondition {
  signal: string
  label: string
  role: 'avoid' | 'prefer' | null
  origin: 'avoid' | 'prefer' | null
  past: number | null
  live: { mean: number; events: number } | null
  expected: number
}

export interface IssuePlaybook {
  id: string
  synthetic: boolean
  created_at: string
  entries: IssueEntry[]
  summary: { start: string; end: string; split_date: string; live_start?: string | null; live_days?: number; conditions?: LearnedCondition[]; exits?: Record<string, string>; contexts?: Record<string, string>; rehearsal?: { trades: number; return: number; max_drawdown: number } }
}

/** 이슈 매매의 지금 상태 */
export interface IssueState {
  market?: 'up' | 'down'
  usable?: number
  note?: string | null
  positions?: Record<string, { name?: string | null; label: string; grade: string; exit_label: string; basis?: string; bought_on?: string; selling?: string }>
  closed?: { instrument_id: string; name?: string | null; label: string; bought_on: string; sold_on: string; return: number }[]
  paused?: { signal: string; label: string }[]
}

/** 단타 계좌의 오늘 상태 */
export interface DayTradeState {
  day: string
  last_bar: string | null
  final: boolean
  halted: string | null
  halted_label: string | null
  /** 볼 종목들의 시가 대비 평균(%)과, 장이 약해 사지 않은 신호 수 */
  market_change?: string | null
  weak_market?: number
  market_trend?: string | null
  /** 모의매매로 배워 오늘 쓰는 규칙과 금액 배수, 규칙별 성적 */
  plan?: { variant: string; label: string; size: number; reason: string; days: number }
  ranking?: { variant: string; label: string; mean: number; total: number; worst: number }[]
  watched: number
  pnl: string
  wins: number
  rules: { risk_per_trade: string; daily_loss: string; monthly_loss: string; max_trades: number; max_positions: number }
  limits: { per_trade: string; per_day: string; per_position: string }
  open: { instrument_id: string; name?: string | null; quantity: number; entry: string; at: string; stop: string | null; target: string | null }[]
  trades: { instrument_id: string; name?: string | null; bought_at: string; sold_at: string; entry: string; exit: string; reason_label: string; pnl: string }[]
}

/** 단타 규칙을 저장된 1분 시세로 돌려 본 결과 */
export interface DayTradeBacktest {
  synthetic: boolean
  start: string | null
  end: string | null
  days: number
  trades: number
  win_rate: string | null
  average_win: string | null
  average_loss: string | null
  return: string
  worst_day: string
  max_drawdown: string
  enough: boolean
  exits: Record<string, { label: string; count: number }>
  halts: Record<string, { label: string; count: number }>
}

export interface MinuteCoverage {
  source: string
  days: number
  last_bar_at: string
  instruments: number
}

/** 알림 설정 */
export interface Notifications {
  muted: string[]
  daily_report: boolean
  weekly_report: boolean
  alerts: Record<string, string>
}

/** 제어 기록 */
export interface ControlLog {
  id: string
  actor: string
  action: string
  detail: Record<string, unknown>
  created_at: string
}

/** 자동 수집·분석 일정 */
export interface JobSchedule {
  id: string
  kind: string
  params: { provider?: string }
  weekdays: number[]
  local_time: string
  timezone: string
  calendar: string | null
  repeat_minutes?: number | null
  until_time?: string | null
  enabled: boolean
  next_run_at: string | null
  last_run_at: string | null
}

export interface Comparison {
  currency: string
  start: string | null
  end: string | null
  days: number
  market: { instrument_id: string; return: string } | null
  accounts: {
    account_id: string; name: string; comparison_group: string | null; strategy: string | null; end_equity: string; return: string
    max_drawdown: number; market_excess_return: string | null; orders: number; trading_costs: string; ai_usage: { decisions: number }
  }[]
  excluded: { name: string }[]
}

export interface Meeting {
  id: string
  topic: string
  participants: string[]
  token_limit: number
  tokens_used: number
  status: string
  summary: string | null
  error: string | null
  context: { references?: string[] }
  created_at: string
  finished_at: string | null
  messages: { round: number; seq: number; employee_id: string; content: string }[]
}

export interface Memory {
  id: string
  content: string
  mode: string
  source: string
  observed_at: string
}

export interface Lesson {
  id: string
  employee_id: string
  rule: string
  applies_when: string
  horizon_days: number
  provider: string
  status: string
  applied: number
  hits: number
}

export interface ExecutionAccount {
  id: string
  name: string
  mode: string
  currency: string
  initial_cash: string
  cash: string
  allow_synthetic: boolean
  blocked_reason: string | null
  reconciled_at: string | null
  positions: { instrument_id: string; quantity: number; avg_price: string }[]
}

export interface ExecutionOrder {
  id: string
  account_id: string
  instrument_id: string
  side: string
  quantity: number
  filled_quantity: number
  avg_fill_price: string | null
  status: string
  violations: { code: string; message: string }[]
  error: string | null
  created_at: string
}

export interface ExecutionOverview {
  available: boolean
  kill_switch: { engaged: boolean; actor: string; reason: string; updated_at: string } | null
  accounts: ExecutionAccount[]
  orders: ExecutionOrder[]
}
