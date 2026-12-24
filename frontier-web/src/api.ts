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
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new ApiError(response.status, data?.detail?.code ?? `http_${response.status}`)
  }
  return response.status === 204 ? (undefined as T) : response.json()
}

export const get = <T>(path: string) => request<T>('GET', path)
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
  strategy_state?: Selection | null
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
  picked?: { instrument_id: string; name?: string | null }[]
  excluded?: { instrument_id: string; name?: string | null; reasons: string[] }[]
  kept_unsold?: string[]
  /** 하락장에 쉬는 규칙을 켠 계좌에만 있다 */
  market_trend?: string | null
  resting?: boolean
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
