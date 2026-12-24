// 화면 개발용 가짜 core 서버 (127.0.0.1:8001, MOCK_PORT로 변경). DB·Docker 없이 화면을 확인할 때만 쓴다. 모든 값은 지어낸 것이다.
// 실행: npm run mock (비밀번호 mock). BROKEN=1이면 분석 서비스 장애, LIVE=1이면 실계좌가 연결된 상태를 흉내 낸다.
import { createServer } from 'node:http'

const port = Number(process.env.MOCK_PORT ?? 8001)
const now = Date.now()
const ago = (hours) => new Date(now - hours * 3600_000).toISOString()
// 평일 약 14개월치 평가액. 실행할 때마다 같은 모양이 나오도록 고정된 난수를 쓴다.
const history = (seed, drift, swing, start = 10_000_000) => {
  let x = seed
  const random = () => (x = (x * 16807) % 2147483647) / 2147483647 - 0.5
  let [equity, benchmark] = [start, start]
  const days = Array.from({ length: 420 }, (_, i) => new Date(now - (419 - i) * 86400_000)).filter((d) => d.getUTCDay() % 6 !== 0)
  return days.map((d, i) => {
    if (i > 0) {
      const market = random() * 0.018 + 0.0003
      equity *= 1 + market * 0.5 + random() * swing + drift
      benchmark *= 1 + market
    }
    return { date: d.toISOString().slice(0, 10), equity: equity.toFixed(0), benchmark_equity: i < 5 ? null : benchmark.toFixed(0) }
  })
}
const histories = { a1: history(7, 0.0006, 0.014), a3: history(99, -0.0005, 0.02), a4: history(51, 0.0003, 0.011), u1: history(1234, 0.0004, 0.012, 10_000), u2: history(4321, 0.0002, 0.016, 10_000) }
const account = (id, name, extra) => {
  const equity = Number(histories[id]?.at(-1).equity ?? 10_000_000)
  const value = histories[id] ? 120 * 69017 : 0
  return {
    id, name, currency: 'KRW', initial_cash: '10000000', cash: String(equity - value), equity: String(equity), return: String(equity / 10_000_000 - 1), strategy: 'momentum', allow_synthetic: true,
    positions: value ? [{ instrument_id: 'XKRX:005930', quantity: 120, avg_price: '66500', last_price: '69017', market_value: String(value), unrealized_pnl: '302040' }] : [],
    performance: value ? { closed_trades: 7, win_rate: 0.5714 } : {}, ...extra,
  }
}
const usAccount = (id, name, strategy) => {
  const equity = Number(histories[id].at(-1).equity)
  return account(id, name, {
    strategy, currency: 'USD', initial_cash: '10000', equity: String(equity), return: String(equity / 10_000 - 1), cash: String(equity - 5000),
    positions: [{ instrument_id: 'XNAS:AAPL', quantity: 20, avg_price: '262.5', last_price: '250', market_value: '5000', unrealized_pnl: '-250' }],
  })
}
const decision = (id, action, status, extra) => ({
  id, employee_id: 'cio', instrument_id: 'XKRX:005930', action, quantity: 10, confidence: '0.7', mode: 'paper', status, created_at: ago(5),
  rationale: '[가짜] 최근 20일 상승 추세가 이어지고 거래량이 늘어 비중을 조금 늘린다.', context_snapshot: { data: { synthetic: true, name: '삼성전자' } },
  reviewer_id: 'risk-manager', review_note: '한 종목 비중 한도 안', ...extra,
})
const comparison = ({ searchParams: q }) => {
  const currency = q.get('currency')
  const row = (id, name, group, strategy, rate, excess, drawdown, orders, decisions) => ({ account_id: id, name, comparison_group: group, strategy, end_equity: String(Math.round((currency === 'KRW' ? 1e7 : 1e4) * (1 + rate))), return: String(rate), market_excess_return: String(excess), max_drawdown: drawdown, orders, trading_costs: currency === 'KRW' ? '48210' : '12.4', ai_usage: { decisions } })
  const accounts = currency === 'USD' || q.get('include_synthetic') !== 'true' ? [] : [
    row('a1', '모멘텀 전략', 'quant', 'momentum', 0.344, -0.03, 0.081, 14, 0), row('a3', '이동평균 전략', 'quant', 'sma_cross', -0.1116, -0.486, 0.19, 22, 0), row('a2', '[가짜] AI 계좌', 'ai', null, 0.052, -0.322, 0.06, 9, 31)]
  return { currency, start: '2026-01-02', end: '2026-12-23', days: 240, market: { instrument_id: 'XKRX:069500', return: '0.374' }, accounts, excluded: accounts.length ? [{ name: '새 계좌' }] : [] }
}
const meeting = (id, topic, extra) => ({
  id, topic, participants: ['market-analyst', 'risk-manager'], token_limit: 60000, tokens_used: 8240, status: 'completed', error: null, created_at: ago(5), finished_at: ago(5),
  summary: '[가짜] 합의: 업황은 좋다.\n이견: 이미 많이 올랐다.\n확인할 근거: 다음 분기 실적.\n다음 업무: 기업 분석가가 재고 추이를 조사한다.',
  context: { references: ['[시세] 삼성전자(XKRX:005930) 2026-12-23 종가 69,017 KRW, 수익률 1일 +0.4% (출처: fixture-synthetic, 합성 데이터)'] },
  messages: [[1, 'market-analyst', '[가짜] 업황이 좋아지고 있어 비중을 늘릴 만하다.'], [1, 'risk-manager', '[가짜] 한 업종에 몰리면 손실이 커질 수 있다.'], [2, 'market-analyst', '추가 의견 없음'], [0, 'cio', '요약']].map(([round, employee_id, content], seq) => ({ round, seq, employee_id, content })), ...extra,
})
const routes = {
  '/market/paper-accounts/a4/selections': [
    { trade_date: '2026-12-01', start: '2026-12-03', end: '2026-12-23', ongoing: true, resting: false, picked: 6, picked_return: 0.0121, excluded: 2, excluded_return: -0.0312, difference: 0.0433 },
    { trade_date: '2026-11-02', start: '2026-11-04', end: '2026-12-01', ongoing: false, resting: false, picked: 6, picked_return: 0.0204, excluded: 41, excluded_return: 0.0331, difference: -0.0127 },
    { trade_date: '2026-10-01', start: '2026-10-06', end: '2026-11-02', ongoing: false, resting: true, picked: 0, picked_return: null, excluded: 38, excluded_return: -0.0412, difference: null },
  ],
  '/market/data-status': [{ source: 'data_go_kr', currency: 'KRW', last_trade_date: '2026-12-23', expected_trade_date: '2026-12-23', instruments: 2831, missing_sessions: process.env.LATE ? 3 : 0 }],
  '/market/job-schedules': [
    { id: 'market-bars', kind: 'ingest_market_bars', params: { provider: 'data_go_kr' }, weekdays: [0, 1, 2, 3, 4], local_time: '14:00', timezone: 'Asia/Seoul', calendar: 'XKRX', enabled: true, next_run_at: ago(-20), last_run_at: ago(4) },
    { id: 'disclosures-intraday', kind: 'ingest_news', params: { provider: 'opendart' }, weekdays: [0, 1, 2, 3, 4], local_time: '08:00', repeat_minutes: 15, until_time: '18:30', timezone: 'Asia/Seoul', calendar: 'XKRX', enabled: true, next_run_at: ago(-0.2), last_run_at: ago(0.05) },
    { id: 'financials', kind: 'ingest_financials', params: { provider: 'opendart' }, weekdays: [5], local_time: '09:00', timezone: 'Asia/Seoul', calendar: null, enabled: false, next_run_at: null, last_run_at: null },
  ],
  '/system': { ai_provider: 'mock', live_trading: false, services: { core: true, analytics: !process.env.BROKEN, memory: true }, tasks: { queued: 3, succeeded: 41, failed: 1 } },
  '/employees': [['cio', 'CIO (투자총괄)'], ['risk-manager', '리스크 관리자'], ['market-analyst', '시장 분석가']].map(([id, display_name]) => ({ id, display_name, responsibilities: '' })),
  '/tasks': [
    { id: 't1', employee_id: 'market-analyst', title: '장 마감 시황 정리', status: 'succeeded', origin: 'schedule', run_mode: 'normal', result: '[가짜] 지수는 보합.\n반도체 업종이 강세였다.', error: null, created_at: ago(2) },
    { id: 't2', employee_id: 'risk-manager', title: '기억 후보 검증', status: 'failed', origin: 'employee', run_mode: 'replay', result: null, error: 'provider timeout', created_at: ago(3) },
  ],
  '/decisions': [decision('d1', 'BUY', 'executed'), decision('d2', 'SELL', 'proposed', { reviewer_id: null, review_note: null }), decision('d3', 'WAIT', 'recorded', { quantity: null }),
    decision('d4', 'ADD', 'submitted', { mode: 'execution' }), decision('d5', 'BUY', 'shadowed', { mode: 'execution' })],
  '/evaluations': [{ decision_id: 'd1', horizon_days: 7, status: 'evaluated', price_return: '0.031', market_return: '0.012', hit: true }],
  '/evaluations/summary': { employees: [{ employee_id: 'cio', horizon_days: 7, evaluated: 12, directional: 9, hit_rate: 0.5556, avg_directional_return: 0.0121, market_compared: 8, avg_directional_excess_return: -0.0034 }], reviewers: [] },
  '/market/paper-accounts': [account('a1', '모멘텀 전략'), account('a3', '이동평균 전략', { strategy: 'sma_cross' }), account('a4', '전 종목 규칙', { strategy: 'market_pick', reserved_cash: '500000', reserve_shortfall: '0', positions: [{ instrument_id: 'XKRX:000660', name: 'SK하이닉스', quantity: 30, avg_price: '171000', last_price: '176500', market_value: '5295000', unrealized_pnl: '165000' }],
    strategy_state: { trade_date: '2026-12-01', candidates: 200, unaffordable: 3, labels: { jump_up: '급등', volatile: '변동성 상위', week_losers: '5일 수익률 하위' },
      picked: [['000660', 'SK하이닉스'], ['035420', 'NAVER'], ['005380', '현대차'], ['373220', 'LG에너지솔루션'], ['207940', '삼성바이오로직스'], ['068270', null]].map(([c, name]) => ({ instrument_id: `XKRX:${c}`, name })),
      excluded: [{ instrument_id: 'XKRX:005930', name: '삼성전자', reasons: ['jump_up'] }, { instrument_id: 'XKOS:247540', name: '에코프로비엠', reasons: ['volatile', 'week_losers'] }] } }), account('a2', '새 계좌', { allow_synthetic: false }), usAccount('u1', '미국 모멘텀', 'momentum'), usAccount('u2', '미국 지수 보유', 'buy_and_hold')],
  '/market/paper-accounts/a1/equity': { points: histories.a1 }, '/market/paper-accounts/a2/equity': { points: [] }, '/market/paper-accounts/a3/equity': { points: histories.a3 },
  '/market/paper-accounts/a1/orders': [{ id: 'o1', instrument_id: 'XKRX:005930', side: 'buy', quantity: 120, filled_quantity: 120, status: 'filled', fill_price: '66500', reject_reason: null, created_at: ago(30) }, { id: 'o2', instrument_id: 'XKRX:000660', side: 'buy', quantity: 900, filled_quantity: 0, status: 'rejected', fill_price: null, reject_reason: 'insufficient cash', created_at: ago(31) }],
  '/market/paper-accounts/u1/equity': { points: histories.u1 }, '/market/paper-accounts/u2/equity': { points: histories.u2 }, '/market/paper-accounts/u1/orders': [], '/market/paper-accounts/u2/orders': [],
  '/market/paper-accounts/a2/orders': [], '/market/paper-accounts/a3/orders': [],
  '/market/paper-accounts/a4/equity': { points: histories.a4.map((p, i) => ({ ...p, benchmark_equity: null, market_return: String(i * 0.0004) })) }, '/market/paper-accounts/a4/orders': [{ id: 'o9', instrument_id: 'XKRX:000660', name: 'SK하이닉스', side: 'buy', quantity: 30, filled_quantity: 30, status: 'filled', fill_price: '171000', reject_reason: null, created_at: ago(20) }],
  '/market/execution': {
    available: true, kill_switch: { engaged: true, actor: 'ceo', reason: '[가짜] 점검', updated_at: ago(1) },
    accounts: [
      { id: 'e1', name: '모의 계좌 1', mode: 'broker_mock', currency: 'KRW', initial_cash: '10000000', cash: '8999349.925', allow_synthetic: true, blocked_reason: null, reconciled_at: ago(0.1), positions: [{ instrument_id: 'XKRX:005930', quantity: 15, avg_price: '66533.25' }] },
      { id: 'e2', name: '검증 계좌', mode: 'shadow', currency: 'USD', initial_cash: '5000', cash: '5000', allow_synthetic: false, blocked_reason: 'reconciliation mismatch: XNAS:AAPL: ledger 0, broker 1', reconciled_at: null, positions: [] },
      ...(process.env.LIVE ? [{ id: 'e3', name: '[가짜] 실계좌', mode: 'live', currency: 'KRW', initial_cash: '1000000', cash: '931000', allow_synthetic: false, blocked_reason: null, reconciled_at: ago(0.1), positions: [{ instrument_id: 'XKRX:005930', quantity: 1, avg_price: '69000' }] }] : []),
    ],
    orders: [
      { id: 'i1', account_id: 'e1', instrument_id: 'XKRX:005930', side: 'buy', quantity: 15, filled_quantity: 15, avg_fill_price: '66533.25', status: 'filled', violations: [], error: null, created_at: ago(2) },
      { id: 'i2', account_id: 'e1', instrument_id: 'XKRX:000660', side: 'buy', quantity: 9000, filled_quantity: 0, avg_fill_price: null, status: 'rejected', violations: [{ code: 'max_order_amount', message: '1809000.00 exceeds 1000000.00' }], error: null, created_at: ago(3) },
      { id: 'i3', account_id: 'e1', instrument_id: 'XKRX:000660', side: 'buy', quantity: 5, filled_quantity: 0, avg_fill_price: null, status: 'not_at_broker', violations: [], error: 'submission not confirmed; not resent', created_at: ago(4) },
      ...(process.env.LIVE ? [{ id: 'i4', account_id: 'e3', instrument_id: 'XKRX:005930', side: 'buy', quantity: 1, filled_quantity: 1, avg_fill_price: '69000', status: 'filled', violations: [], error: null, created_at: ago(5) }] : []),
    ],
  },
  '/market/news': [{ id: 'n1', kind: 'disclosure', title: '[가짜] 단일판매·공급계약 체결', url: 'https://example.com/1', publisher: 'DART', category: 'contract', instrument_ids: ['XKRX:005930'], published_at: ago(20), date_only: true, synthetic: true }, { id: 'n2', kind: 'news', title: '[가짜] 위험한 링크 확인용', url: 'javascript:alert(1)', publisher: '예시 언론', category: null, instrument_ids: ['XNAS:AAPL'], published_at: ago(4), date_only: false, synthetic: true }],
  '/market/paper-comparison': comparison,
  '/meetings': [meeting('m1', '반도체 비중을 늘릴까'), meeting('m2', '[가짜] 다음 달 연구 주제', { status: 'running', summary: null, finished_at: null, messages: [], context: {} })],
  '/meetings/m1': meeting('m1', '반도체 비중을 늘릴까'), '/meetings/m2': meeting('m2', '[가짜] 다음 달 연구 주제', { status: 'running', summary: null, finished_at: null, messages: [], context: {} }),
  '/learning/candidates': [{ id: 'k1', content: '[가짜] 하루에 15% 넘게 오른 종목은 이후 20거래일 동안 같은 날 살 수 있던 종목 평균보다 덜 올랐다.', mode: 'replay', source: 'pattern-study', observed_at: ago(30) }],
  '/learning/lessons': [
    { id: 'l1', employee_id: 'cio', rule: '[가짜] 단기간에 크게 오른 종목은 이후 시장보다 덜 오른다', applies_when: '최근 20일 수익률이 높을 때', horizon_days: 30, provider: 'mock', status: 'testing', applied: 8, hits: 5 },
    { id: 'l2', employee_id: 'cio', rule: '[가짜] 거래량이 줄며 오르면 약하다', applies_when: '거래량 감소', horizon_days: 30, provider: 'mock', status: 'refuted', applied: 20, hits: 9 },
  ],
  '/market/jobs': [{ id: 'j1', kind: 'daily_pipeline', status: 'succeeded', error: null, created_at: ago(1), finished_at: ago(1) }, { id: 'j2', kind: 'ingest_news', status: 'failed', error: 'opendart: HTTP 500', created_at: ago(6), finished_at: ago(6) }],
}

createServer(async (req, res) => {
  const send = (status, body, headers = {}) => { res.writeHead(status, { 'Content-Type': 'application/json', ...headers }); res.end(body === undefined ? undefined : JSON.stringify(body)) }
  const url = new URL(req.url, 'http://x')
  const path = url.pathname.replace('/api/v1', '')
  if (path === '/session' && req.method === 'POST') {
    let body = ''
    for await (const chunk of req) body += chunk
    return JSON.parse(body).password === 'mock' ? send(200, { role: 'viewer' }, { 'Set-Cookie': 'mock=1; HttpOnly; SameSite=Strict; Path=/api/' }) : send(401, { detail: { code: 'invalid_password' } })
  }
  if (path === '/session' && req.method === 'DELETE') return send(204, undefined, { 'Set-Cookie': 'mock=; Max-Age=0; Path=/api/' })
  if (!req.headers.cookie?.includes('mock=1')) return send(401, { detail: { code: 'unauthorized' } })
  if (path === '/session') return send(200, { role: 'viewer' })
  if (process.env.BROKEN && path.startsWith('/market')) return send(502, { detail: { code: 'upstream_error' } })
  if (typeof routes[path] === 'function') return send(200, routes[path](url))
  return routes[path] ? send(200, routes[path]) : send(404, { detail: { code: 'not_found' } })
}).listen(port, '127.0.0.1', () => console.log(`mock core: http://127.0.0.1:${port} (password: mock)`))
