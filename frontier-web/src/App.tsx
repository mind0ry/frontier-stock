// 앱 틀: 로그인 여부 확인, 로그인 화면, 메뉴(주소의 # 뒤 값으로 화면 전환), 어두운·밝은 모드 전환, 로그아웃.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useState } from 'react'
import { ApiError, get, login, logout } from './api'
import { LivePage, PaperPage } from './accounts'
import { CollectionPage, ComparePage, LearningPage, MeetingsPage } from './insights'
import { Overview } from './overview'
import { DecisionsPage, NewsPage, TasksPage } from './pages'

// [메뉴 이름, 화면, 제목 옆 표시]
const PAGES = {
  overview: ['개요', Overview, ''], paper: ['모의투자', PaperPage, '가상 자금'], live: ['실계좌', LivePage, '실제 돈'], compare: ['전략 비교', ComparePage, '가상 자금'],
  decisions: ['투자 판단', DecisionsPage, ''], tasks: ['직원 업무', TasksPage, ''], meetings: ['회의록', MeetingsPage, ''],
  learning: ['학습', LearningPage, ''], news: ['뉴스·공시', NewsPage, ''], collection: ['수집 현황', CollectionPage, ''],
} as const
type PageId = keyof typeof PAGES

/** 주소 형식: #화면 또는 #화면/세부 (예: #paper/계좌ID) */
const currentPage = (): { page: PageId; detail: string } => {
  const [id, detail = ''] = location.hash.slice(1).split('/')
  return { page: Object.hasOwn(PAGES, id) ? (id as PageId) : 'overview', detail }
}

export function App() {
  const client = useQueryClient()
  const session = useQuery({ queryKey: ['session'], queryFn: () => get('/session') })
  const [{ page, detail }, setPage] = useState(currentPage)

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

  const [title, Page, tag] = PAGES[page]
  return (
    <div className="app">
      <header>
        <strong>Frontier Stock</strong>
        <nav aria-label="화면">
          {Object.entries(PAGES).map(([id, [name]]) => (
            <a key={id} href={`#${id}`} aria-current={id === page ? 'page' : undefined}>{name}</a>
          ))}
        </nav>
        <div className="tools">
          <ThemeToggle />
          <button onClick={() => logout().then(() => client.resetQueries())}>로그아웃</button>
        </div>
      </header>
      <main>
        <h1 className={page === 'overview' ? 'sr-only' : undefined}>{title}{tag && <span className={`badge ${page}`}>{tag}</span>}</h1>
        <Page key={page} detail={detail} />
      </main>
    </div>
  )
}

/** 첫 적용은 public/theme.js가 한다. 여기서는 바꾸고 저장한다. */
function ThemeToggle() {
  const [light, setLight] = useState(document.documentElement.dataset.theme === 'light')
  const toggle = () => {
    const next = light ? 'dark' : 'light'
    document.documentElement.dataset.theme = next
    try {
      localStorage.setItem('theme', next)
    } catch { /* 저장하지 못해도 이번 화면에는 적용된다 */ }
    setLight(!light)
  }
  return <button type="button" onClick={toggle}>{light ? '어두운 모드' : '밝은 모드'}</button>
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
      <button className="primary" disabled={busy}>{busy ? '확인 중…' : '로그인'}</button>
      <ThemeToggle />
    </form>
  )
}
