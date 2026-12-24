// 설정 화면: 알림 켜고 끄기, 모의 계좌 만들기와 투자 비율, 출금 예정·입출금 기록, 바꾼 기록. 자동 일정과 지금 실행은 수집 화면이 가져다 쓴다.
// 실제 주문, 투자 판단 승인, 위험 정책은 여기서 바꿀 수 없다(서버가 제어 경로 밖의 변경을 거절한다). 바꾼 것은 모두 기록에 남는다.
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useState } from 'react'
import { checkWeights, STYLES, WeightInputs, type Weights } from './allocation'
import { type Account, ApiError, control, type ControlLog, type JobSchedule, type Notifications } from './api'
import { label, money, scheduleText, time } from './format'
import { Card, Load } from './ui'

const ACTIONS: Record<string, string> = {
  notifications: '알림 설정', schedule: '자동 일정', job: '작업 실행', account: '계좌 만들기', reserve: '출금 예정', withdrawals: '출금 기록', deposits: '입금 기록', allocation: '투자 비율',
}
const ERRORS: Record<string, string> = {
  domain_error: '요청이 거절됐습니다. 금액이나 이름을 확인해 주세요.', not_found: '대상을 찾지 못했습니다.', upstream_error: '분석 서비스가 응답하지 않습니다.',
  read_only_session: '이 화면에서는 바꿀 수 없는 항목입니다.',
}

/** 제어 요청 하나: 끝나면 관련 조회를 다시 읽고, 결과나 실패 이유를 돌려준다 */
function useControl() {
  const client = useQueryClient()
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null)
  const mutation = useMutation({
    mutationFn: ({ method = 'POST', path, body }: { method?: 'POST' | 'PUT'; path: string; body: unknown; done: string }) => control(method, path, body),
    onSuccess: (_, variables) => {
      setMessage({ ok: true, text: variables.done })
      return client.invalidateQueries()
    },
    onError: (error) => setMessage({ ok: false, text: ERRORS[error instanceof ApiError ? error.code : ''] ?? '처리하지 못했습니다. 잠시 후 다시 해 주세요.' }),
  })
  const note = message && <p className={message.ok ? 'muted' : 'error'} role="status">{message.ok ? '✓' : '✕'} {message.text}</p>
  return { run: mutation.mutate, busy: mutation.isPending, note }
}

function Switch({ checked, disabled, onChange, children }: { checked: boolean; disabled: boolean; onChange: (next: boolean) => void; children: ReactNode }) {
  return <label className="switch"><input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} /><span>{children}</span></label>
}

function Alerts() {
  const { run, busy, note } = useControl()
  return (
    <Card title="Telegram 알림">
      <Load<Notifications> path="/control/notifications">
        {(n) => {
          const save = (next: Partial<Notifications>, done: string) => run({
            method: 'PUT', path: '/notifications', done,
            body: { muted: n.muted, daily_report: n.daily_report, weekly_report: n.weekly_report, ...next },
          })
          return (
            <div className="switches">
              {Object.entries(n.alerts).map(([kind, text]) => (
                <Switch key={kind} checked={!n.muted.includes(kind)} disabled={busy}
                  onChange={(on) => save({ muted: on ? n.muted.filter((k) => k !== kind) : [...n.muted, kind] }, `${text}: ${on ? '켬' : '끔'}`)}>{text}</Switch>
              ))}
              <Switch checked={n.daily_report} disabled={busy} onChange={(on) => save({ daily_report: on }, `매일 요약: ${on ? '켬' : '끔'}`)}>매일 요약 (평일)</Switch>
              <Switch checked={n.weekly_report} disabled={busy} onChange={(on) => save({ weekly_report: on }, `한 주 요약: ${on ? '켬' : '끔'}`)}>한 주 요약 (토요일)</Switch>
            </div>
          )
        }}
      </Load>
      {note}
    </Card>
  )
}

export function Schedules() {
  const { run, busy, note } = useControl()
  return (
    <Card title="자동 일정">
      <Load<JobSchedule[]> path="/market/job-schedules" empty="등록된 일정이 없습니다.">
        {(items) => (
          <>
            {items.map((s) => (
              <Switch key={s.id} checked={s.enabled} disabled={busy}
                onChange={(on) => run({ path: `/schedules/${s.id}`, body: { enabled: on }, done: `${label(s.kind)}: ${on ? '켬' : '끔'}` })}>
                {label(s.kind)} <span className="muted">· {scheduleText(s)}{s.next_run_at && ` · 다음 ${time(s.next_run_at)}`}</span>
              </Switch>
            ))}
          </>
        )}
      </Load>
      {note}
    </Card>
  )
}

export function Jobs() {
  const { run, busy, note } = useControl()
  return (
    <Card title="지금 실행">
      <Load<{ jobs: Record<string, string> }> path="/control/options">
        {({ jobs }) => (
          <div className="form">
            {Object.entries(jobs).map(([name, text]) => (
              <button key={name} className="act" disabled={busy} onClick={() => run({ path: '/jobs', body: { name }, done: `${text}: 시작했습니다` })}>{text}</button>
            ))}
          </div>
        )}
      </Load>
      {note}
    </Card>
  )
}

/** 투자 계좌 하나를 만들고, 만든 뒤에는 투자방식의 비율만 바꾼다 */
function Investing() {
  return (
    <Load<Account[]> path="/market/paper-accounts">
      {(accounts) => {
        const mixed = accounts.filter((a) => a.strategy === 'mix' && a.allocation)
        return mixed.length === 0 ? <NewAccount /> : <>{mixed.map((a) => <Ratio key={a.id} account={a} />)}</>
      }}
    </Load>
  )
}

function Ratio({ account }: { account: Account }) {
  const { run, busy, note } = useControl()
  const saved = Object.fromEntries((account.allocation ?? []).filter((p) => p.key !== 'cash' && p.key !== 'index').map((p) => [p.key, p.weight])) as Weights
  const [weights, setWeights] = useState(saved)
  const same = (Object.keys(saved) as (keyof Weights)[]).every((k) => saved[k] === weights[k])
  return (
    <Card title={`투자 비율 · ${account.name}`} note="가상 자금. 바꾸면 다음 시세가 들어올 때 사고팔아 맞춥니다. 단타는 자기 몫의 1%를 잃으면 그날 멈춥니다.">
      <WeightInputs value={weights} onChange={setWeights} />
      <div className="form">
        <button className="act" disabled={busy || same || checkWeights(weights).problem !== null}
          onClick={() => run({ path: `/accounts/${account.id}/allocation`, body: { weights }, done: '비율을 바꿨습니다' })}>비율 저장</button>
      </div>
      {note}
    </Card>
  )
}

function NewAccount() {
  const { run, busy, note } = useControl()
  const [name, setName] = useState('내 계좌')
  const [cash, setCash] = useState('10000000')
  const [weights, setWeights] = useState<Weights>(STYLES['균형'])
  const submit = (event: FormEvent) => {
    event.preventDefault()
    run({ path: '/accounts', body: { name: name.trim(), initial_cash: cash, preset: 'mix', weights }, done: `${name.trim()} 계좌를 만들었습니다` })
  }
  return (
    <Card title="모의 계좌 만들기" note="가상 자금. 계좌 하나를 투자방식의 비율로 나눕니다. 단타는 1분 시세(KIS)가 들어와야 움직입니다.">
      <form onSubmit={submit}>
        <div className="form">
          <input aria-label="계좌 이름" placeholder="계좌 이름" value={name} maxLength={100} required onChange={(e) => setName(e.target.value)} />
          <input aria-label="시작 자본(원)" className="amount" inputMode="numeric" pattern="[0-9]+" value={cash} required onChange={(e) => setCash(e.target.value)} />
          <span className="muted">원</span>
        </div>
        <WeightInputs value={weights} onChange={setWeights} />
        <div className="form"><button className="act" disabled={busy || !name.trim() || checkWeights(weights).problem !== null}>만들기</button></div>
      </form>
      {note}
    </Card>
  )
}

function Cash() {
  const { run, busy, note } = useControl()
  const [chosen, setChosen] = useState('')
  const [amount, setAmount] = useState('')
  return (
    <Card title="출금과 입금" note="출금 예정으로 잡은 금액은 매수에 쓰지 않습니다. 실제 출금·입금은 직접 하신 뒤 기록합니다.">
      <Load<Account[]> path="/market/paper-accounts" empty="모의 계좌가 없습니다.">
        {(accounts) => {
          const a = accounts.find((item) => item.id === chosen) ?? accounts[0]
          const reserved = Number(a.reserved_cash ?? 0)
          const send = (action: string, body: unknown, done: string) => {
            run({ path: `/accounts/${a.id}/${action}`, body, done: `${a.name}: ${done}` })
            setAmount('')
          }
          return (
            <>
              <div className="form">
                <select aria-label="계좌" value={a.id} onChange={(e) => setChosen(e.target.value)}>
                  {accounts.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                </select>
                <input aria-label="금액" className="amount" inputMode="numeric" pattern="[0-9]*" placeholder="금액" value={amount}
                  onChange={(e) => setAmount(e.target.value.replace(/[^0-9]/g, ''))} />
                <button className="act" disabled={busy || !amount} onClick={() => send('reserve', { amount }, `출금 예정 ${money(amount, a.currency)}`)}>출금 예정으로 잡기</button>
                <button className="act" disabled={busy || reserved === 0} onClick={() => send('reserve', { amount: '0' }, '출금 예정 해제')}>예정 해제</button>
                <button className="act" disabled={busy || (!amount && reserved === 0)} onClick={() => send('withdrawals', amount ? { amount } : {}, '출금 기록')}>출금했음</button>
                <button className="act" disabled={busy || !amount} onClick={() => send('deposits', { amount }, `입금 기록 ${money(amount, a.currency)}`)}>입금했음</button>
              </div>
              <p className="muted">현금 {money(a.cash, a.currency)}{reserved > 0 && ` · 출금 예정 ${money(a.reserved_cash!, a.currency)}`}</p>
            </>
          )
        }}
      </Load>
      {note}
    </Card>
  )
}

/** 기록 한 줄을 사람이 읽는 말로 */
export function describe({ action, detail: d }: Pick<ControlLog, 'action' | 'detail'>): string {
  const amount = d.amount == null ? '' : `${Number(d.amount).toLocaleString('ko-KR')}`
  if (action === 'notifications') return Array.isArray(d.muted) && d.muted.length ? `끈 알림 ${d.muted.length}종류` : '모든 알림 켬'
  if (action === 'schedule') return `${d.id} ${d.enabled ? '켬' : '끔'}`
  if (action === 'job') return String(d.name ?? '')
  if (action === 'account') return `${d.name ?? ''} · 시작 자본 ${Number(d.initial_cash ?? 0).toLocaleString('ko-KR')}`
  if (action === 'allocation') {
    const w = (d.weights ?? {}) as Partial<Weights>
    return `이슈 ${w.issue ?? 0}% · 단타 ${w.day_trade ?? 0}% · 전 종목 ${w.market_pick ?? 0}%`
  }
  if (action === 'reserve') return amount === '0' ? '해제' : amount
  return amount || '잡아 둔 금액 전부'
}

function History() {
  return (
    <Card title="바꾼 기록">
      <Load<ControlLog[]> path="/control/log?limit=30" empty="아직 바꾼 것이 없습니다.">
        {(items) => (
          <div className="scroll">
            <table>
              <thead><tr><th>시각</th><th>무엇을</th><th>어디서</th><th>내용</th></tr></thead>
              <tbody>
                {items.map((e) => (
                  <tr key={e.id}><td>{time(e.created_at)}</td><td>{ACTIONS[e.action] ?? e.action}</td><td>{e.actor === 'web' ? '화면' : 'Telegram·서비스'}</td>
                    <td className="wrap muted">{describe(e)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Load>
    </Card>
  )
}

export function ControlPage() {
  return (
    <>
      <Alerts />
      <Investing />
      <Cash />
      <History />
    </>
  )
}
