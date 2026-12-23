// 여러 화면이 함께 쓰는 조각: 조회 상태 처리(Load), 상태 표시(Status), 합성 데이터 표시, 카드.
import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { ApiError, get } from './api'
import { label } from './format'

export const useGet = <T,>(path: string) => useQuery({ queryKey: [path], queryFn: () => get<T>(path) })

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
  failed: ['bad', '✕'], execution_failed: ['bad', '✕'], rejected: ['plain', '✕'],
  running: ['plain', '▶'], submitted: ['plain', '▶'], proposed: ['warn', '!'],
}

export function Status({ code }: { code: string }) {
  const [tone, icon] = TONES[code] ?? ['plain', '·']
  return <span className={`status ${tone}`}><i aria-hidden="true">{icon}</i>{label(code)}</span>
}

export const Synthetic = () => <span className="badge" title="개발용으로 만든 가짜 데이터입니다">합성 데이터</span>

export function Card({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="card">
      <h2>{title}</h2>
      {note && <p className="muted">{note}</p>}
      {children}
    </section>
  )
}
