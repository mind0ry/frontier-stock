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
const measured = (mean, events = 5400) => ({ mean, win_rate: 0.5 + mean * 4, events, blocks: 60, t: mean * 200 })
const pattern = (signal, status, found, held, extra) => ({ signal, group: 'all', horizon: 20, status, direction: found > 0 ? 'up' : 'down', discovery: measured(found), holdout: held === null ? null : measured(held), net_return: found > 0 && held !== null ? held - 0.0031 : null, by_year: Object.fromEntries([2021, 2022, 2023, 2024, 2025, 2026].map((y, i) => [y, found * (i === 3 ? -0.4 : 1)])), ...extra })
const study = { id: 's1', synthetic: true, created_at: ago(5), summary: { start: '2020-01-02', end: '2026-12-22', split_date: '2024-02-29', instruments: 2831, round_trip_cost: 0.0031, simulated_trades: 8123456 } }
const span = (r, mdd = -0.21) => ({ start: '2021-01-06', end: '2026-12-22', return: r, yearly_rate: r / 5, max_drawdown: mdd })
const variant = (name, found, held, extra) => ({ name, missing: [], turnover: 0.31, resting: 0, periods: 71, all: span(found + held), discovery: span(found), holdout: span(held), ...extra })
const backtest = { start: '2021-01-06', end: '2026-12-22', instruments: 2831, synthetic: true, market: { all: span(0.41, -0.33), discovery: span(0.18), holdout: span(0.2) },
  variants: [variant('기준 (피하지 않음)', 0.22, 0.17), variant('피할 조건', 0.31, 0.24), variant('피할 조건 + 하락장 쉬기', 0.27, 0.19, { resting: 14, all: span(0.46, -0.12) }), variant('피할 조건 + 먼저 담기: 60일 수익률 상위', 0.52, 0.11, { turnover: 0.62 }),
    { name: '피할 조건 + 먼저 담기: 순자산 대비 쌈', missing: ['valuation:book_cheap'], all: null, discovery: null, holdout: null }] }
const notifications = { muted: ['tasks'], daily_report: true, weekly_report: true, alerts: { services: '서비스가 멈추거나 다시 살아났을 때', safety: '긴급 정지와 매수 차단', stale: '시세가 2거래일 넘게 밀렸을 때', quality: '시세가 틀리게 들어온 것 같을 때', day_trade: '단타의 하루 결과와 손실 한도로 멈춤', jobs: '수집·분석 작업 실패', tasks: '직원 업무 실패', decisions: '투자 판단 (제안·체결·실패)', accounts: '전 종목 계좌의 종목 교체', news: '보유 종목의 중요 공시', reserve: '출금할 현금이 준비됐을 때', studies: '조건 연구 완료', backtests: '규칙 조합 비교 완료' } }
// 단타 계좌의 오늘 상태와 검증 결과 (모두 가짜 값)
const dayTrader = {
  strategy: 'day_trade', initial_cash: '3000000', cash: '2442400', equity: '3004300', return: '0.0014', positions: [{ instrument_id: 'XKRX:035420', name: 'NAVER', quantity: 3, avg_price: '187300', last_price: '187300', market_value: '561900', unrealized_pnl: '0' }], performance: { closed_trades: 2, win_rate: 0.5 },
  strategy_state: {
    day: new Date().toISOString().slice(0, 10), last_bar: '11:42', final: false, halted: null, halted_label: null, watched: 30, pnl: '4300', wins: 1,
    rules: { risk_per_trade: '0.3', daily_loss: '1', monthly_loss: '5', max_trades: 6, max_positions: 3 },
    limits: { per_trade: '9000', per_day: '30000', per_position: '180000' },
    open: [{ instrument_id: 'XKRX:035420', name: 'NAVER', quantity: 3, entry: '187300', at: '10:58', stop: '184500', target: '192900' }],
    trades: [
      { instrument_id: 'XKRX:000660', name: 'SK하이닉스', bought_at: '09:34', sold_at: '10:12', entry: '176500', exit: '180100', reason_label: '목표가', pnl: '13200' },
      { instrument_id: 'XKRX:005380', name: '현대차', bought_at: '09:51', sold_at: '10:03', entry: '241000', exit: '238000', reason_label: '손절', pnl: '-8900' },
    ],
  },
}
const dayBacktest = {
  synthetic: false, start: '2026-12-08', end: '2026-12-23', days: 12, trades: 31, win_rate: '0.42', average_win: '11800', average_loss: '-7600',
  return: '0.0031', worst_day: '-0.0082', max_drawdown: '-0.014', enough: false,
  exits: { close: { label: '마감 전 정리', count: 9 }, stop: { label: '손절', count: 15 }, target: { label: '목표가', count: 7 } },
  halts: { loss_streak: { label: '연속으로 잃어 오늘은 새로 사지 않습니다', count: 3 } },
}
const controlLog = [{ id: 'c0', actor: 'service', action: 'reserve', detail: { account_id: 'a4', amount: '500000' }, created_at: ago(30) }]
const singles = [account('a5', '단타', dayTrader), account('a1', '모멘텀 전략'), account('a3', '이동평균 전략', { strategy: 'sma_cross' }), account('a4', '전 종목 규칙', { strategy: 'market_pick', reserved_cash: '500000', reserve_shortfall: '0', withdrawn: '300000', positions: [{ instrument_id: 'XKRX:000660', name: 'SK하이닉스', quantity: 30, avg_price: '171000', last_price: '176500', market_value: '5295000', unrealized_pnl: '165000' }],
    strategy_state: { trade_date: '2026-12-01', candidates: 200, unaffordable: 3, labels: { jump_up: '급등', volatile: '변동성 상위', week_losers: '5일 수익률 하위' },
      picked: [['000660', 'SK하이닉스'], ['035420', 'NAVER'], ['005380', '현대차'], ['373220', 'LG에너지솔루션'], ['207940', '삼성바이오로직스'], ['068270', null]].map(([c, name]) => ({ instrument_id: `XKRX:${c}`, name })),
      excluded: [{ instrument_id: 'XKRX:005930', name: '삼성전자', reasons: ['jump_up'] }, { instrument_id: 'XKOS:247540', name: '에코프로비엠', reasons: ['volatile', 'week_losers'] }] } }), account('a2', '새 계좌', { allow_synthetic: false }), usAccount('u1', '미국 모멘텀', 'momentum'), usAccount('u2', '미국 지수 보유', 'buy_and_hold')]
// 한 계좌를 투자방식으로 나눈 계좌 (비율은 제어 요청으로 바뀐다)
const weights = { issue: 50, day_trade: 15, market_pick: 25 }
const plan = (name, label, grade, exit_label, bought_on) => ({ name, label, grade, exit_label, bought_on, ordered_at: ago(48) })
const issueState = {
  market: 'up', usable: 4, note: null, paused: [{ signal: 'p', label: '[가짜] 영업이익 급증 발표' }],
  positions: { 'XKRX:000660': plan('SK하이닉스', '[가짜] 공급계약 공시가 나온 종목', 'confirmed', '20거래일 보유 뒤 매도', '2026-12-21'), 'XKOS:247540': plan('에코프로비엠', '[가짜] 거래량이 20일 평균의 3배 이상이고 오른 종목', 'trial', '20일 이동평균 아래로 내려가면 매도') },
  closed: [{ instrument_id: 'XKRX:035720', name: '카카오', label: '[가짜] 자기주식 소각 공시가 나온 종목', bought_on: '2026-12-10', sold_on: '2026-12-17', return: 0.041 }, { instrument_id: 'XKRX:051910', name: 'LG화학', label: '[가짜] 영업이익 급증 발표', bought_on: '2026-12-08', sold_on: '2026-12-15', return: -0.023 }],
}
const research = (m) => ({
  events_by_year: { 2020: 120, 2021: 164, 2022: 131, 2023: 158, 2024: 170, 2025: 157 }, path: { 0: m * 0.5, 2: m * 0.7, 5: m, 10: m * 1.2, 20: m * 1.4 },
  methods: Object.fromEntries([['day', 0.4], ['hold_5', 0.9], ['hold_20', 1.3], ['stop', 1.2], ['sma', 0.8], ['momentum', 0.6]].map(([how, k], n) => [how, { discovery: m * k, holdout: m * k * 0.9, net: m * k, win_rate: 0.47 + n * 0.01, average_gain: 0.02 + n * 0.012, average_loss: -0.018 - n * 0.007, worst: how === 'stop' ? -0.098 : -0.04 - n * 0.022 }])),
  contexts: { big_calm: { exit: 'hold_20', discovery: m, holdout: m * 0.8, fits: m > 0, use: m > 0.01 }, big_wild: { exit: 'stop', discovery: m * 1.1, holdout: m * 0.6, fits: m > 0, use: false }, small_calm: { exit: 'hold_5', discovery: m * 0.6, holdout: m * 0.2, fits: m > 0, use: false }, small_wild: { exit: 'day', discovery: m * 1.6, holdout: m * 1.3, fits: m > 0, use: m > 0 },
    up: { exit: 'hold_20', discovery: m * 1.2, holdout: m, fits: m > 0, use: m > 0 }, down: { exit: 'day', discovery: m * 0.3, holdout: m * 0.1, fits: m > 0, use: false } },
  examples: [{ instrument_id: 'XKRX:000660', name: '[가짜] SK하이닉스', bought_on: '2024-05-13', sold_on: '2024-06-11', return: 0.312 }, { instrument_id: 'XKRX:005380', name: '[가짜] 현대차', bought_on: '2023-02-03', sold_on: '2023-03-06', return: -0.171 }],
})
const issue = (label, grade, exit_label, past, mean, change, size, down = true) => ({ signal: label, label: `[가짜] ${label}`, grade, exit: 'hold_20', exit_label, events: 900, holdout: { mean: past, win_rate: 0.5 }, works_in: { up: true, down },
  grade_now: change === 'promoted' ? 'trial' : grade, exit_now: 'hold_20', exit_now_label: exit_label, size, change, ...research(mean), live: { hold_20: { events: 40 + Math.round(Math.abs(mean) * 9000), mean, win_rate: 0.5 } } })
const playbook = {
  id: 'pb1', synthetic: true, created_at: ago(2), summary: { start: '2020-01-02', end: '2026-12-22', split_date: '2024-03-04', live_start: '2026-10-12', live_days: 51, conditions: [{ signal: 'volatile', label: '[가짜] 최근 20거래일 가격 변동이 상위 10%로 큰 종목', role: 'avoid', origin: 'avoid', past: -0.021, live: { mean: -0.018, events: 900 }, expected: -0.02 }, { signal: 'jump_up', label: '[가짜] 하루에 8% 이상 오른 종목', role: null, origin: 'avoid', past: -0.009, live: { mean: 0.031, events: 210 }, expected: 0.002 }, { signal: 'half_year_winners', label: '[가짜] 최근 120거래일 수익률이 상위 10%인 종목', role: 'prefer', origin: null, past: 0.004, live: { mean: 0.022, events: 880 }, expected: 0.012 }], exits: { day: '당일 매도', hold_5: '5거래일 보유 뒤 매도', hold_20: '20거래일 보유 뒤 매도', stop: '20거래일 보유, 8% 내리면 손절', sma: '20일 이동평균 아래로 내려가면 매도', momentum: '20일 전보다 싸지면 매도' }, contexts: { big_calm: '대형, 출렁임 작음', big_wild: '대형, 출렁임 큼', small_calm: '소형, 출렁임 작음', small_wild: '소형, 출렁임 큼', up: '상승장', down: '하락장' }, rehearsal: { trades: 412, return: 0.127, max_drawdown: -0.164 } },
  entries: [issue('공급계약 공시', 'confirmed', '20거래일 보유 뒤 매도', 0.009, 0.014, 'grown', 1.3), issue('자기주식 소각 공시', 'confirmed', '당일 매도', 0.012, 0.008, 'exit', 1), issue('영업이익 급증 발표', 'confirmed', '5거래일 보유 뒤 매도', 0.007, -0.011, 'paused', 0),
    issue('거래량 3배, 상승', 'trial', '20일 이동평균 아래로 내려가면 매도', 0.004, 0.001, 'shrunk', 0.6, false), issue('조회공시·풍문', 'rejected', '당일 매도', -0.002, 0.013, 'promoted', 1, false),
    issue('유상증자 공시', 'avoid', '당일 매도', -0.015, -0.018, null, 0), issue('하루 8% 이상 하락', 'rejected', '5거래일 보유 뒤 매도', -0.002, -0.004, null, 0), { signal: 'x', label: 'x', grade: 'insufficient', grade_now: 'insufficient', exit: null, exit_now: null, events: 3, live: {}, size: 0, change: null }],
}
function mixAccount() {
  const pick = singles.find((a) => a.id === 'a4'), equity = Number(histories.a4.at(-1).equity)
  const row = (key, label, weight, share, profit) => ({ key, label, weight, value: String(Math.round(equity * share)), actual: String(share * 100), profit })
  const index = Math.round(equity * 0.412), stock = Math.round(equity * 0.389)
  return {
    ...pick, id: 'a6', name: '내 계좌', strategy: 'mix', reserved_cash: '0', withdrawn: '0', cash: String(equity - index - stock),
    positions: [{ instrument_id: 'XKRX:035720', name: '카카오', quantity: 98, avg_price: '45100', last_price: String(Math.round(index / 98)), market_value: String(index), unrealized_pnl: '530000' }, ...pick.positions],
    strategy_state: { ...pick.strategy_state, day_trade: { ...dayTrader.strategy_state, plan: { variant: 'more_volume', label: '거래량 3배일 때만', size: 1, reason: 'switched', days: 51 }, ranking: [{ variant: 'more_volume', label: '거래량 3배일 때만', mean: 0.0009, total: 0.046, worst: -0.008 }, { variant: 'base', label: '기본 (30분 최고가 돌파)', mean: 0.0001, total: 0.004, worst: -0.0098 }, { variant: 'early', label: '15분 최고가 돌파', mean: -0.0006, total: -0.031, worst: -0.0099 }], market_change: '0.34', weak_market: 0, market_trend: 'bull' }, issue: issueState },
    allocation: [row('issue', '이슈 매매', weights.issue, 0.471, '1320000'), row('day_trade', '단타', weights.day_trade, 0.047, '18600'), row('market_pick', '전 종목 규칙', weights.market_pick, 0.244, '674000'),
      row('cash', '현금', 100 - Object.values(weights).reduce((a, b) => a + b, 0), 0.238, null)],
  }
}
const routes = {
  '/market/paper-accounts/a4/cash-flows': [{ id: 'f2', kind: 'withdrawal', amount: '800000', note: 'Telegram 기록', recorded_at: ago(30) }, { id: 'f1', kind: 'deposit', amount: '500000', note: null, recorded_at: ago(200) }],
  '/market/paper-accounts/a4/selections': [
    { trade_date: '2026-12-01', start: '2026-12-03', end: '2026-12-23', ongoing: true, resting: false, picked: 6, picked_return: 0.0121, excluded: 2, excluded_return: -0.0312, difference: 0.0433 },
    { trade_date: '2026-11-02', start: '2026-11-04', end: '2026-12-01', ongoing: false, resting: false, picked: 6, picked_return: 0.0204, excluded: 41, excluded_return: 0.0331, difference: -0.0127 },
    { trade_date: '2026-10-01', start: '2026-10-06', end: '2026-11-02', ongoing: false, resting: true, picked: 0, picked_return: null, excluded: 38, excluded_return: -0.0412, difference: null },
  ],
  '/market/pattern-studies': [study, { ...study, id: 's0', created_at: ago(80) }],
  '/market/pattern-studies/s0': { ...study, id: 's0', results: [], labels: {} },
  '/market/pattern-studies/s1': { ...study, labels: { 'valuation:book_cheap': '시가총액이 순자산에 비해 가장 싼 10%인 종목', jump_up: '하루에 8% 이상 오른 종목', volatile: '최근 20거래일 가격 변동이 상위 10%로 큰 종목', calm: '최근 20거래일 가격 변동이 하위 10%로 작은 종목', year_high: '종가가 직전 250거래일 최고 종가를 넘은 종목' },
    results: [pattern('valuation:book_cheap', 'confirmed', 0.0112, 0.0087), pattern('jump_up', 'confirmed', -0.0141, -0.0123), pattern('jump_up', 'confirmed', -0.0052, -0.0061, { horizon: 5, group: 'small' }), pattern('volatile', 'confirmed', -0.0204, -0.0188, { group: 'large' }),
      pattern('calm', 'confirmed', 0.0031, 0.0022), pattern('year_high', 'inconclusive', 0.0044, 0.0011), pattern('year_high', 'insufficient', 0.0044, null, { discovery: null, direction: null })] },
  '/control/notifications': () => notifications, '/control/log': () => controlLog,
  '/control/options': { jobs: { market_bars: '국내 전 종목 시세 받기 (마지막 날 다음부터)', disclosures: '오늘 공시 받기', listed_shares: '상장주식수 과거분 채우기', pattern_study: '조건 연구 실행', pick_backtest: '규칙 조합 비교 실행', issue_playbook: '이슈별 대응 다시 배우기', minute_bars: '오늘 1분 시세 받기 (단타 계좌도 함께 돈다)', day_trade_backtest: '단타 규칙 검증 실행' }, presets: ['rules', 'baseline', 'rest_in_downtrend', 'day_trade'] },
  '/market/data-status': [{ source: 'data_go_kr', currency: 'KRW', last_trade_date: '2026-12-23', expected_trade_date: '2026-12-23', instruments: 2831, missing_sessions: process.env.LATE ? 3 : 0 }],
  '/market/data-quality': { source: 'data_go_kr', last_trade_date: '2026-12-23', days_checked: 5, issues: process.env.LATE ? [{ code: 'big_moves', trade_date: '2026-12-23', count: 2, examples: ['XKRX:000020', 'XKOS:247540'] }] : [] },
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
  '/market/issue-playbooks': [playbook],
  '/market/minute-bars': [{ source: 'kis', days: 12, first_bar_at: ago(60 * 24 * 16), last_bar_at: ago(3), instruments: 30 }],
  '/market/paper-accounts/a5/equity': { points: histories.a4.map((p, i) => ({ ...p, equity: String(3000000 + i * 180 + Math.round(Math.sin(i / 5) * 9000)), benchmark_equity: null, market_return: String(i * 0.0004) })) }, '/market/paper-accounts/a5/orders': [],
  '/market/paper-accounts': () => (process.env.MOCK_ACCOUNTS === 'all' ? [mixAccount(), ...singles] : [mixAccount()]),
  '/market/paper-accounts/a6/equity': { points: histories.a4.map((p, i) => ({ ...p, benchmark_equity: null, market_return: String(i * 0.0004) })) }, '/market/paper-accounts/a6/orders': [], '/market/paper-accounts/a6/cash-flows': [], '/market/paper-accounts/a6/selections': () => routes['/market/paper-accounts/a4/selections'],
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
  '/market/jobs': (url) => (url.searchParams.get('kind') === 'day_trade_backtest' ? [{ id: 'j8', kind: 'day_trade_backtest', status: 'succeeded', error: null, created_at: ago(2), finished_at: ago(2), result: dayBacktest }] : url.searchParams.get('kind') === 'pick_backtest' ? [{ id: 'j9', kind: 'pick_backtest', status: 'succeeded', error: null, created_at: ago(3), finished_at: ago(3), result: backtest }] : [{ id: 'j1', kind: 'daily_pipeline', status: 'succeeded', error: null, created_at: ago(1), finished_at: ago(1) }, { id: 'j2', kind: 'ingest_news', status: 'failed', error: 'opendart: HTTP 500', created_at: ago(6), finished_at: ago(6) }]),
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
  if (path.startsWith('/control/') && req.method !== 'GET') {
    // 제어 요청: 헤더를 확인하고, 받은 내용을 기록에 남긴 뒤 알림 설정만 실제로 바꾼다
    if (req.headers['x-frontier-control'] !== '1') return send(403, { detail: { code: 'read_only_session' } })
    let text = ''
    for await (const chunk of req) text += chunk
    const body = JSON.parse(text || '{}')
    if (path === '/control/notifications') Object.assign(notifications, body)
    if (path.endsWith('/allocation')) Object.assign(weights, body.weights)
    controlLog.unshift({ id: `c${controlLog.length}`, actor: 'web', action: path.split('/').at(-1) === 'notifications' ? 'notifications' : path.split('/')[2] === 'accounts' ? (path.split('/')[4] ?? 'account') : path.split('/')[2].replace(/s$/, ''), detail: body, created_at: new Date().toISOString() })
    return send(200, path === '/control/notifications' ? notifications : { id: 'x', ...body })
  }
  if (typeof routes[path] === 'function') return send(200, routes[path](url))
  return routes[path] ? send(200, routes[path]) : send(404, { detail: { code: 'not_found' } })
}).listen(port, '127.0.0.1', () => console.log(`mock core: http://127.0.0.1:${port} (password: mock)`))
