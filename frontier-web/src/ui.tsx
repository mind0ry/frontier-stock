// 여러 화면이 함께 쓰는 조각: 조회 상태 처리(Load), 직원 이름(useNames), 상태 표시(Status), 손익 색(Change), 선택 버튼(Segmented), 합성 데이터 표시, 카드.
import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { ApiError, type Employee, get } from './api'
import { label } from './format'

export const useGet = <T,>(path: string) => useQuery({ queryKey: [path], queryFn: () => get<T>(path) })

export function useNames() {
  const { data } = useGet<Employee[]>('/employees')
  return (id: string | null) => data?.find((e) => e.id === id)?.display_name ?? id ?? '–'
}

/** 불러오는 중·실패·빈 목록을 처리하고 데이터가 있을 때만 내용을 그린다. 갱신에 실패하면 이전 내용을 두고 알린다. */
export function Load<T>({ path, empty, children }: { path: string; empty?: string; children: (data: T) => ReactNode }) {
  const { data, error } = useGet<T>(path)
  const problem = error && (
    <p className="error" role="alert">
      ✕ {error instanceof ApiError && error.status === 502 ? '분석 서비스에 연결하지 못했습니다.' : '불러오지 못했습니다.'}
      {data !== undefined && ' 아래는 마지막으로 받은 내용입니다.'}
    </p>
  )
  if (data === undefined) return problem || <p className="muted">불러오는 중…</p>
  if (empty && Array.isArray(data) && data.length === 0) return <>{problem}<p className="muted">{empty}</p></>
  return <>{problem}{children(data)}</>
}

const TONES: Record<string, [string, string]> = {
  succeeded: ['good', '✓'], executed: ['good', '✓'], approved: ['good', '✓'], filled: ['good', '✓'],
  open: ['good', '✓'], blocked: ['bad', '✕'], broker_rejected: ['bad', '✕'], not_at_broker: ['bad', '✕'],
  completed: ['good', '✓'], stopped_budget: ['warn', '!'], confirmed: ['good', '✓'], refuted: ['plain', '✕'],
  failed: ['bad', '✕'], execution_failed: ['bad', '✕'], rejected: ['plain', '✕'],
  running: ['plain', '▶'], submitted: ['plain', '▶'], proposed: ['warn', '!'],
}

export function Status({ code }: { code: string }) {
  const [tone, icon] = TONES[code] ?? ['plain', '·']
  return <span className={`status ${tone}`}><i aria-hidden="true">{icon}</i>{label(code)}</span>
}

/** 이익은 빨강, 손실은 파랑(국내 증시 관례). 내용에는 +/- 부호를 함께 써서 색에만 기대지 않는다. */
export function Change({ value, children }: { value: string | number | null; children: ReactNode }) {
  const number = Number(value)
  return <span className={number > 0 ? 'gain' : number < 0 ? 'loss' : undefined}>{children}</span>
}

export function Segmented<K extends string>({ label, options, value, onChange }: {
  label: string; options: Record<K, string>; value: K; onChange: (key: K) => void
}) {
  // 숫자 모양 키는 객체에서 항상 앞으로 정렬되므로 1·3·6·12·all 순서가 유지된다
  return (
    <div className="segmented" role="group" aria-label={label}>
      {(Object.keys(options) as K[]).map((key) => (
        <button key={key} type="button" aria-pressed={key === value} onClick={() => onChange(key)}>{options[key]}</button>
      ))}
    </div>
  )
}

export const Synthetic = () => <span className="badge" title="개발용으로 만든 가짜 데이터입니다">합성 데이터</span>

/** 종목 이름과 코드. 이름을 모르면 코드만 보여 준다 */
export function Stock({ item }: { item: { instrument_id: string; name?: string | null } }) {
  return item.name ? <>{item.name} <span className="muted code">{item.instrument_id.split(':')[1]}</span></> : <>{item.instrument_id}</>
}

export function Card({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="card">
      <h2>{title}</h2>
      {note && <p className="muted">{note}</p>}
      {children}
    </section>
  )
}
