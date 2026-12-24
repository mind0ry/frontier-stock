// 앱 틀: 로그인 여부 확인, 로그인 화면, 메뉴(주소의 # 뒤 값으로 화면 전환), 어두운·밝은 모드 전환, 로그아웃.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useState } from 'react'
import { type Account, ApiError, type ExecutionOverview, get, login, logout, type System } from './api'
import { LivePage, PaperPage } from './accounts'
import { CollectionPage, ComparePage, LearningPage, MeetingsPage } from './insights'
import { ControlPage } from './control'
import { Overview } from './overview'
import { DecisionsPage, NewsPage, TasksPage } from './pages'
import { useGet } from './ui'
import { ResearchPage } from './research'

// [메뉴 이름, 화면, 제목 옆 표시]
const PAGES = {
  overview: ['개요', Overview, ''], paper: ['모의투자', PaperPage, '가상 자금'], live: ['실계좌', LivePage, '실제 돈'], compare: ['계좌 비교', ComparePage, '가상 자금'],
  research: ['조건 연구', ResearchPage, '가상 거래'],
  decisions: ['투자 판단', DecisionsPage, ''], tasks: ['직원 업무', TasksPage, ''], meetings: ['회의록', MeetingsPage, ''],
  learning: ['학습', LearningPage, ''], news: ['뉴스·공시', NewsPage, ''], collection: ['수집', CollectionPage, ''], control: ['설정', ControlPage, ''],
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
          <Menu page={page} />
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

// 늘 보이는 메뉴. 나머지는 볼 것이 생겼을 때만 나온다
const ALWAYS: PageId[] = ['overview', 'paper', 'research', 'news', 'collection', 'control']
// 실제 AI가 연결돼야 내용이 생기는 화면
const NEEDS_AI: PageId[] = ['decisions', 'tasks', 'meetings', 'learning']

/** 메뉴: 계좌 비교는 계좌가 둘 이상일 때, 실계좌는 연결된 계좌가 있을 때, AI 화면들은 실제 AI가 연결됐을 때만 보여 준다. 주소로는 언제나 열 수 있다. */
function Menu({ page }: { page: PageId }) {
  const { data: system } = useGet<System>('/system')
  const { data: execution } = useGet<ExecutionOverview>('/market/execution')
  const { data: accounts } = useGet<Account[]>('/market/paper-accounts')
  const shown = new Set<PageId>([...ALWAYS, page])
  // 계좌가 하나면 비교할 것이 없다
  if (accounts && accounts.length > 1) shown.add('compare')
  if (execution?.accounts.some((a) => a.mode === 'live')) shown.add('live')
  if (system && system.ai_provider !== 'mock') NEEDS_AI.forEach((id) => shown.add(id))
  return (
    <>
      {(Object.keys(PAGES) as PageId[]).filter((id) => shown.has(id)).map((id) => (
        <a key={id} href={`#${id}`} aria-current={id === page ? 'page' : undefined}>{PAGES[id][0]}</a>
      ))}
    </>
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
