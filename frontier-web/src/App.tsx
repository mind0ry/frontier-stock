// 앱 틀: 로그인 여부 확인, 로그인 화면, 상단 메뉴(주소의 # 뒤 값으로 화면 전환), 로그아웃.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useState } from 'react'
import { ApiError, get, login, logout } from './api'
import { AccountsPage, DecisionsPage, ExecutionPage, NewsPage, Overview, TasksPage } from './pages'

const PAGES = {
  overview: ['개요', Overview], decisions: ['투자 판단', DecisionsPage], tasks: ['직원 업무', TasksPage],
  accounts: ['모의 계좌', AccountsPage], execution: ['모의 주문', ExecutionPage], news: ['뉴스·공시', NewsPage],
} as const
type PageId = keyof typeof PAGES

const currentPage = (): PageId => {
  const id = location.hash.slice(1)
  return Object.hasOwn(PAGES, id) ? (id as PageId) : 'overview'
}

export function App() {
  const client = useQueryClient()
  const session = useQuery({ queryKey: ['session'], queryFn: () => get('/session') })
  const [page, setPage] = useState(currentPage)

  useEffect(() => {
    const update = () => setPage(currentPage())
    addEventListener('hashchange', update)
    return () => removeEventListener('hashchange', update)
  }, [])

  if (session.isPending) return <p className="center muted">불러오는 중…</p>
  if (session.error instanceof ApiError && session.error.status === 401) {
    return <Login onDone={() => client.resetQueries()} />
  }
  if (session.error && session.data === undefined) {
    return (
      <div className="center">
        <p className="error" role="alert">✕ 서버에 연결하지 못했습니다.</p>
        <button onClick={() => session.refetch()}>다시 시도</button>
      </div>
    )
  }

  const Page = PAGES[page][1]
  return (
    <>
      <header>
        <strong>Frontier Stock</strong>
        <nav>
          {Object.entries(PAGES).map(([id, [title]]) => (
            <a key={id} href={`#${id}`} aria-current={id === page ? 'page' : undefined}>{title}</a>
          ))}
        </nav>
        <span className="badge" title="이 화면에서는 주문·승인·설정 변경을 할 수 없습니다">조회 전용</span>
        <button onClick={() => logout().then(() => client.resetQueries())}>로그아웃</button>
      </header>
      <main><h1>{PAGES[page][0]}</h1><Page key={page} /></main>
    </>
  )
}

const LOGIN_ERRORS: Record<string, string> = {
  invalid_password: '비밀번호가 맞지 않습니다.',
  login_disabled: '서버에 로그인 비밀번호(CEO_PASSWORD, 16자 이상)가 설정되지 않았습니다.',
}

function Login({ onDone }: { onDone: () => void }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await login(String(new FormData(event.currentTarget).get('password')))
      onDone()
    } catch (e) {
      setError((e instanceof ApiError && LOGIN_ERRORS[e.code]) || '로그인하지 못했습니다. 잠시 후 다시 시도해 주세요.')
      setBusy(false)
    }
  }

  return (
    <form className="center card" onSubmit={submit}>
      <h1>Frontier Stock</h1>
      <input type="text" name="username" autoComplete="username" value="ceo" readOnly hidden />
      <label>비밀번호<input type="password" name="password" autoComplete="current-password" required autoFocus maxLength={200} /></label>
      {error && <p className="error" role="alert">✕ {error}</p>}
      <button disabled={busy}>{busy ? '확인 중…' : '로그인'}</button>
    </form>
  )
}
