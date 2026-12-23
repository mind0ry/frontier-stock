// 화면 개발용 가짜 core 서버 (127.0.0.1:8001, MOCK_PORT로 변경). DB·Docker 없이 화면을 확인할 때만 쓴다. 모든 값은 지어낸 것이다.
// 실행: npm run mock (비밀번호 mock). BROKEN=1이면 분석 서비스 장애를 흉내 낸다.
import { createServer } from 'node:http'

const port = Number(process.env.MOCK_PORT ?? 8001)
const now = Date.now()
const ago = (hours) => new Date(now - hours * 3600_000).toISOString()
const account = (id, name, extra) => ({
  id, name, currency: 'KRW', cash: '2150000', equity: '10432000', return: '0.0432', strategy: 'momentum', allow_synthetic: true,
  positions: [{ instrument_id: 'XKRX:005930', quantity: 120, avg_price: '66500', last_price: '69017', market_value: '8282000', unrealized_pnl: '302040' }],
  performance: { closed_trades: 7, win_rate: 0.5714 }, ...extra,
})
const points = Array.from({ length: 60 }, (_, i) => ({
  date: new Date(now - (59 - i) * 86400_000).toISOString().slice(0, 10),
  equity: String(Math.round(10_000_000 + i * 7000 + Math.sin(i / 4) * 160_000)),
  benchmark_equity: i < 5 ? null : String(Math.round(10_000_000 + i * 3000 + Math.cos(i / 6) * 120_000)),
}))
const decision = (id, action, status, extra) => ({
  id, employee_id: 'cio', instrument_id: 'XKRX:005930', action, quantity: 10, confidence: '0.7', mode: 'paper', status, created_at: ago(5),
  rationale: '[가짜] 최근 20일 상승 추세가 이어지고 거래량이 늘어 비중을 조금 늘린다.', context_snapshot: { data: { synthetic: true } },
  reviewer_id: 'risk-manager', review_note: '한 종목 비중 한도 안', ...extra,
})
const routes = {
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
  '/market/paper-accounts': [account('a1', '모멘텀 전략'), account('a2', '새 계좌', { equity: '10000000', cash: '10000000', return: '0', positions: [], performance: {}, allow_synthetic: false })],
  '/market/paper-accounts/a1/equity': { points }, '/market/paper-accounts/a2/equity': { points: [] },
  '/market/paper-accounts/a1/orders': [{ id: 'o1', instrument_id: 'XKRX:005930', side: 'buy', quantity: 120, filled_quantity: 120, status: 'filled', fill_price: '66500', reject_reason: null, created_at: ago(30) }, { id: 'o2', instrument_id: 'XKRX:000660', side: 'buy', quantity: 900, filled_quantity: 0, status: 'rejected', fill_price: null, reject_reason: 'insufficient cash', created_at: ago(31) }],
  '/market/paper-accounts/a2/orders': [],
  '/market/execution': {
    available: true, kill_switch: { engaged: true, actor: 'ceo', reason: '[가짜] 점검', updated_at: ago(1) },
    accounts: [
      { id: 'e1', name: '모의 계좌 1', mode: 'broker_mock', currency: 'KRW', initial_cash: '10000000', cash: '8999349.925', allow_synthetic: true, blocked_reason: null, reconciled_at: ago(0.1), positions: [{ instrument_id: 'XKRX:005930', quantity: 15, avg_price: '66533.25' }] },
      { id: 'e2', name: '검증 계좌', mode: 'shadow', currency: 'USD', initial_cash: '5000', cash: '5000', allow_synthetic: false, blocked_reason: 'reconciliation mismatch: XNAS:AAPL: ledger 0, broker 1', reconciled_at: null, positions: [] },
    ],
    orders: [
      { id: 'i1', account_id: 'e1', instrument_id: 'XKRX:005930', side: 'buy', quantity: 15, filled_quantity: 15, avg_fill_price: '66533.25', status: 'filled', violations: [], error: null, created_at: ago(2) },
      { id: 'i2', account_id: 'e1', instrument_id: 'XKRX:000660', side: 'buy', quantity: 9000, filled_quantity: 0, avg_fill_price: null, status: 'rejected', violations: [{ code: 'max_order_amount', message: '1809000.00 exceeds 1000000.00' }], error: null, created_at: ago(3) },
      { id: 'i3', account_id: 'e1', instrument_id: 'XKRX:000660', side: 'buy', quantity: 5, filled_quantity: 0, avg_fill_price: null, status: 'not_at_broker', violations: [], error: 'submission not confirmed; not resent', created_at: ago(4) },
    ],
  },
  '/market/news': [{ id: 'n1', kind: 'disclosure', title: '[가짜] 단일판매·공급계약 체결', url: 'https://example.com/1', publisher: 'DART', category: 'contract', instrument_ids: ['XKRX:005930'], published_at: ago(20), date_only: true, synthetic: true }, { id: 'n2', kind: 'news', title: '[가짜] 위험한 링크 확인용', url: 'javascript:alert(1)', publisher: '예시 언론', category: null, instrument_ids: ['XNAS:AAPL'], published_at: ago(4), date_only: false, synthetic: true }],
  '/market/jobs': [{ id: 'j1', kind: 'daily_pipeline', status: 'succeeded', error: null, created_at: ago(1), finished_at: ago(1) }, { id: 'j2', kind: 'ingest_news', status: 'failed', error: 'opendart: HTTP 500', created_at: ago(6), finished_at: ago(6) }],
}

createServer(async (req, res) => {
  const send = (status, body, headers = {}) => { res.writeHead(status, { 'Content-Type': 'application/json', ...headers }); res.end(body === undefined ? undefined : JSON.stringify(body)) }
  const path = new URL(req.url, 'http://x').pathname.replace('/api/v1', '')
  if (path === '/session' && req.method === 'POST') {
    let body = ''
    for await (const chunk of req) body += chunk
    return JSON.parse(body).password === 'mock' ? send(200, { role: 'viewer' }, { 'Set-Cookie': 'mock=1; HttpOnly; SameSite=Strict; Path=/api/' }) : send(401, { detail: { code: 'invalid_password' } })
  }
  if (path === '/session' && req.method === 'DELETE') return send(204, undefined, { 'Set-Cookie': 'mock=; Max-Age=0; Path=/api/' })
  if (!req.headers.cookie?.includes('mock=1')) return send(401, { detail: { code: 'unauthorized' } })
  if (path === '/session') return send(200, { role: 'viewer' })
  if (process.env.BROKEN && path.startsWith('/market')) return send(502, { detail: { code: 'upstream_error' } })
  return routes[path] ? send(200, routes[path]) : send(404, { detail: { code: 'not_found' } })
}).listen(port, '127.0.0.1', () => console.log(`mock core: http://127.0.0.1:${port} (password: mock)`))
