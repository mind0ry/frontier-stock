# PROGRESS — 진행 현황 및 세션 인수인계 로그

> Codex와 Claude Code가 **세션 연속성 없이** 교대로, Mac과 Windows를 오가며 작업한다. 이 파일만 읽어도 "지금 어디까지 왔고, 누가 무엇을 하고 있으며, 다음에 무엇을 할지" 알 수 있어야 한다.
> 기록과 코드가 다르면 **코드와 테스트가 우선**이며, 차이를 발견한 세션이 이 파일에 기록한다.
> 운영 방식: **기능 개발 우선, 테스트는 주로 Mac에서 일괄 진행**. 실행하지 못한 테스트는 §3 테스트 대기 목록에 등록한다.

---

## 0. 작업 잠금 (세션 시작 시 가장 먼저 확인)

| 항목 | 값 |
|---|---|
| 상태 | `IN_PROGRESS` |
| 작업자 | Codex |
| 머신 | Mac |
| 시작 시각 (KST) | 2026-12-22 22:36 |
| 작업 범위 (저장소/파일) | core·analytics worker 복구와 임대 소유권 검증 |

규칙
- 작업 시작 시 상태를 `IN_PROGRESS`로 바꾸고 작업자(`Claude Code` / `Codex`), 머신(`Mac` / `Windows`), 시각, 범위를 적는다. 종료 시 `IDLE`로 되돌린다.
- 이미 `IN_PROGRESS`인데 오래됐다면(세션이 중간에 끊긴 경우) 세션 로그와 `git status`/`git diff`로 남은 변경을 파악한 뒤 이어받고, 이어받은 사실을 로그에 남긴다.
- 같은 저장소/파일을 두 도구가 동시에 수정하지 않는다.

---

## 1. 현재 스냅샷 (매 세션 종료 시 갱신)

- **현재 단계**: Phase 1 거의 완료, Phase 2·3 기반 구현, Phase 4 일부 (Windows Docker에서 통합 테스트·주요 E2E 통과)
- **마지막 갱신**: 2026-12-22, Codex (Mac)
- **한 줄 요약**: Mac Docker에서 가치평가·현금배당·ONNX·Restic에 이어 서비스 토큰 교체·복구와 빈 볼륨 첫 기동을 확인했다. SEC 실제 수집과 Telegram 봇 토큰 점검을 마쳤다. KIS·OpenDART·경제지표 키와 Telegram 개인 사용자 ID는 확인 대기다.
- **다음 작업**: `docs/NEXT_TASK.md`
- **이어받을 때**: `docs/HANDOFF.md` 먼저 읽기
- **Docker가 있으면 할 일**: §3에 남은 항목
- **사용자 할 일**: `docs/USER_ACTIONS.md`

### 전체 진행률 (대략적 추정, 매 세션 갱신)

**전체: 구현 기준 약 59% / 검증 기준 약 42%** (2026-12-22)

- 단계 비중은 작업량 추정치다(실측 아님). 구현 = 코드 작성 완료(검증 대기 포함), 검증 = Docker/DB에서 실제 확인 완료.
- 진행률 = Σ(단계 비중 × 단계 내 완료율). 단계 내 완료율은 ROADMAP 작업 단위 기준으로 어림한다.

| 단계 | 비중 | 구현 | 검증 | 비고 |
|---|---|---|---|---|
| 0 통합 환경·기반 | 5% | 95% | 94% | Git·내부 인증 완료, Mac에서 빈 볼륨 첫 기동·DB 격리와 앱 ARM64 빌드 확인 |
| 1 MEMORY·CORE 기본 | 15% | 97% | 80% | 1-A~G, 문서·지식 그래프·기억 통합·ONNX 자동 선택. 한국어 문서 평가·재임베딩·ARM64 추론 확인 |
| 2 ANALYTICS 수집 | 15% | 90% | 50% | 시세·공시·뉴스·재무·경제지표·주식 수 어댑터. SEC 실제 확인, KIS·OpenDART·경제지표·배당 자동 수집·장중 시세 남음 |
| 3 전략 연구·PAPER/REPLAY | 15% | 91% | 67% | 백테스트·워크포워드·전략 4종·평가액·ETF 비교·가치평가·현금배당·replay. 실제 배당 자료·손실 한도(U6) 남음 |
| 4 AI 연동·학습·Telegram | 15% | 42% | 30% | 투자 판단·사후 평가, 학습 루프, 기억·문서·관계·시장 자료 컨텍스트, 회의, 정책. 실제 공급자·Telegram 남음 |
| 5 통합 운영·이전 | 10% | 29% | 22% | DB 백업·복원, Restic 보관, 서비스 토큰 교체·복구 검증. 운영 백업 저장 위치와 서버 이전 남음 |
| 6 WEB·모니터링 | 10% | 35% | 15% | 지표·경고 규칙·Grafana 대시보드, CEO 조회 화면 초안. 화면 확인·알림 전송 남음 |
| 7 EXECUTION mock/shadow | 10% | 0% | 0% | core 판단은 paper 전용 |
| 8 제한적 LIVE | 5% | 0% | 0% | 사용자 승인 전 착수 불가 |

| 서비스 | 대략 진행 | 상태 |
|---|---|---|
| frontier-stock (운영) | 61% | 통합 Compose 11개 서비스, 모니터링 4개, 백업·복원·Restic, 신규 DB 준비 검사·토큰 교체 |
| frontier-memory | 70% | 기억·문서·지식 그래프·기억 통합, ONNX 자동 선택·한국어 검색 평가 |
| frontier-core | 69% | 직원·업무·이벤트·판단·학습·정책·시장 자료와 가치평가 첨부·CEO 로그인. Telegram·실제 AI 미구현 |
| frontier-analytics | 89% | 데이터 수집·가격 조정·주식 수·가치평가·배당·시장 ETF·백테스트·모의투자·replay·작업 큐 |
| frontier-web | 40% | CEO 조회 화면 5개 초안 (브라우저 확인 전) |

> 아래 "구현됨(검증 대기)" 표시는 2026-12-22 통합 테스트 이전에 적은 것이다. 실제 공급자 호출, CEO 화면, §3에 남은 항목을 빼고는 통합 테스트 또는 합성 데이터 E2E로 확인됐다.

### 기능 상태
| 기능 | 상태 |
|---|---|
| 통합 Compose(11 서비스) / DB 초기화 / 백업 스크립트 / migrate 작업 | Windows Docker에서 T1~T5 확인. Mac에서 앱 4개 ARM64 빌드 확인 |
| 공통: JSON 로그, 요청 ID, `/metrics` | 구현됨(단위 테스트 통과) |
| 공통: 내부 토큰 인증 (`/api/`, Bearer, 미설정 시 503) + 클라이언트·outbox 토큰 전송, bootstrap 토큰 생성 | 구현됨(단위 테스트 통과, 통합 검증 대기) |
| core: 학습 루프 1단계 — 성공 업무 결과 → memory 기억 후보(episodic, mock은 mode=dev) outbox 전달 | 구현됨(검증 대기) |
| analytics: 워크포워드 검증 (학습 구간 파라미터 선택 → 미사용 구간 검증, trials·성과 저하 기록) | 구현됨(검증 대기) |
| memory: 기억 목록 조회, 문서 수집(텍스트·마크다운·HTML·PDF → 청크·색인·임베딩, 내용 해시 중복 방지)·청크 검색(as_of, untrusted 표시) | 구현됨(검증 대기) |
| core: 학습 루프 2단계 — dev 아닌 후보마다 리스크 관리자 검증 업무, CEO·memory:verify 권한자 승인/거절(dev 승격 금지·근거 필수) | 구현됨(검증 대기) |
| core: 업무 실행 시 기억 컨텍스트(replay면 as_of까지만), replay 업무(run_mode·as_of) | 구현됨(검증 대기) |
| analytics: replay 실행 — 과거 이벤트를 시점 순으로 새 event_id·mode=replay·as_of로 재발행 | 구현됨(검증 대기) |
| 운영: 백업(worker 일시 정지, 역할·DB 덤프, manifest) / 복원(체크섬·RESTORE 확인·행 수 대조), `make restore` | 구현됨(복원 체크섬 검증만 로컬 확인) |
| memory: 기억 후보·조회·상태 전이·하이브리드 검색(as_of) | 구현됨(검증 대기) |
| memory: multilingual-e5-small ONNX 임베딩·다운로드·재임베딩 | Docker 테스트 DB의 문서·기억 재임베딩 및 ARM64 컨테이너 추론 확인. 모델이 준비되면 기본 `auto`가 ONNX 선택 |
| core: 직원 5명, 대화(MockProvider), memory 컨텍스트 | 구현됨(검증 대기) |
| core: 업무 큐(SKIP LOCKED 임대·재시도·취소·깊이·토큰 한도), worker, 정기 일정 | 구현됨(검증 대기) |
| core: 이벤트 수신(중복 제거) → 시장 분석가 업무 | 구현됨(검증 대기) |
| core: 투자 판단 제안 → 독립 리스크 검토 → 모의 주문 실행 | 구현됨(검증 대기) |
| analytics: 종목·일봉 수집·품질·as_of 조회, 공급자 레지스트리, 합성 공급자 | 구현됨(검증 대기) |
| analytics: 이벤트 감지(가격 급변·거래량 급증) → outbox → core 전달 | 구현됨(검증 대기) |
| analytics: 시점 기준 Market Context | 구현됨(검증 대기) |
| analytics: 단일 종목 백테스트(sma_cross v1, buy_and_hold 벤치마크, 비용 반영) | 구현됨(검증 대기) |
| analytics: 모의 계좌·주문(최근 종가 체결, 거절 규칙, 멱등) | 구현됨(검증 대기) |
| analytics: 다종목 백테스트(동일 비중·리밸런싱 주기), 전략 연결 모의 계좌·일일 실행·계좌 비교 | 구현됨(검증 대기) |
| analytics: 성과 지표(초과수익·추적오차·정보비율, 승률·거래당 기대수익·손익비·실현손익) | 구현됨(단위 테스트 통과, 통합 검증 대기) |
| analytics: 장기 작업 큐(등록 202·멱등·취소·임대 연장·재시도)와 `analytics-worker` | 구현됨(검증 대기) |
| core: 제한된 직원 회의(2~5명, 최대 3라운드, 토큰 예산, CIO 요약) | 구현됨(검증 대기) |
| core: CEO 승인 정책(버전, 활성 1개), `risk.paper` 1회 매수 금액 한도 — 활성 정책이 없으면 검사 안 함 | 구현됨(검증 대기, 한도 값은 U6) |
| memory: 지식 그래프(개체·관계, 확인/추론·유효기간·근거, 이웃 탐색 깊이 2) | 구현됨(검증 대기) |
| 실제 AI 공급자·Telegram | 미착수 (사용자 확인·승인 필요) |
| analytics: 정기 작업 일정(기본 비활성)·일일 파이프라인(수집 → 전략 계좌 → 평가액 기록) | 구현됨(검증 대기) |
| analytics: 모의 계좌 평가액 시계열·최대 낙폭·동일 비중 벤치마크 대비 초과수익 | 구현됨(검증 대기) |
| analytics: 모의 계좌 KODEX 200·SPY 수익률 및 초과수익 | Mac Docker 테스트 DB에서 검증. 실데이터 ETF 수집은 T35·T40에서 확인 대기 |
| core: 업무 실행 시 관련 문서·지식 그래프 관계를 참고 자료로 첨부(외부 데이터 구역 분리, replay는 as_of까지) | 구현됨(검증 대기) |
| core: 투자 판단 사후 평가(7일·30일)와 직원·검토자별 집계 | 구현됨(검증 대기) |
| analytics: 뉴스·공시 수집(제목·링크), 종목 연결, 중복 제거·사건 묶음, 관심 종목 이벤트 → core 업무 | 구현됨(검증 대기) |
| analytics: 한국투자증권 일봉·종목 마스터, OpenDART 공시, RSS 어댑터와 연결 점검 명령 | 구현됨(키 검증 대기, 종목 마스터만 실제 파일로 확인) |
| analytics: momentum v1, mean_reversion v1 전략 | 구현됨(단위 테스트 통과, 실제 데이터 검증 대기) |
| analytics: 액면분할·병합·권리락 비율 추출, 읽을 때 적용(이벤트·Market Context·백테스트·전략·벤치마크), 모의 계좌 수량 조정 | 구현됨(검증 대기) |
| analytics: 워크포워드 디플레이티드 샤프·확률적 샤프 | 구현됨(단위 테스트 통과) |
| 모니터링: 대기열·수집 지표, VictoriaMetrics·vmalert·Grafana 오버레이 | 구현됨(검증 대기) |
| analytics: KIS 미국 종목·일봉, SEC EDGAR 공시(관심 종목) | SEC Apple 실제 공시·접수 시각 확인. KIS 실검증 대기 |
| core: 판단의 시장 대비 초과 수익률(KODEX 200·SPY 기준) | 구현됨(검증 대기) |
| analytics: 재무 주요 계정(OpenDART·SEC), Market Context에 포함 | SEC Apple 실제 재무 수집·중복 방지 확인. OpenDART 실검증 대기 |
| analytics·core: 유통 주식 수·시가총액·TTM PER·PBR 및 업무 참고자료 | Docker 통합·계약 검증. SEC Apple 실제 유통 주식 수와 자본 확인, OpenDART 실검증 대기 |
| analytics: 현금배당 API·백테스트·모의 계좌 | Docker 통합 확인. 실제 공시를 통한 배당 자료 등록 검증 대기 |
| 운영: Restic 보관 | 임시 로컬 저장소에 보관·복원·체크섬·재실행 검증. 운영 목적지 U8 대기 |
| 운영: 서비스 토큰 교체·자동 복구 | 별도 Compose에서 토큰 3개, 이전 토큰 거부, 중지 컨테이너 상태 보존 및 테스트 오류 복구 확인 |
| 운영: PostgreSQL 초기화·준비 검사 | 초기화 파일 내장 이미지로 빈 볼륨의 DB 3개·vector 및 앱 기동 확인 |
| Telegram: 봇 연결 준비 | 실제 봇 토큰을 확인했다. 개인 대화 `/start`, 허용 사용자 ID와 runtime worker 구현이 남아 있다 |
| analytics: 경제지표 8종(ECOS·FRED) | 구현됨(검증 대기, ECOS 응답은 공개 시험 키로 확인) |
| core: 업무 프롬프트에 언급 종목의 시세·재무, 시장 담당 직원에게 경제지표 첨부 | 구현됨(검증 대기) |
| core·web: CEO 조회 전용 로그인과 화면 5개 | 구현됨(빌드·단위 테스트만, 브라우저 확인 대기) |
| memory: 비슷한 기억 묶음 제안·명시적 병합, 본문에 언급된 개체·관계 조회 | 구현됨(검증 대기) |

### 개발 환경 현황
| 도구 | Windows PC (2026-12-22) | Mac |
|---|---|---|
| Docker | 직전 세션에서 통합 기동 확인 | Docker 27.5.1, Compose 2.32.4. analytics 전용 테스트 DB 확인 |
| Python | 3.12.10 | 3.12.4 |
| uv | 미설치 (임시로 venv 안 `uv==0.7.8` 사용) | 0.14.0 |
| make | 미설치 → README의 Windows 명령 사용 | 기본 제공 |
| git | `core.autocrlf=true` → `.gitattributes`로 LF 강제 | |
| Git 저장소 | 단일 저장소 `mind0ry/frontier-stock` (main) 연결됨 | 같은 원격에서 clone |

---

## 2. 단계별 체크리스트 (상세 계획은 `docs/ROADMAP.md`)

### Phase 0 — 통합 환경 및 기반
- [x] 저장소 골격, Compose, DB init, 지침·인수인계 문서, LF 강제, 한국어 주석, 구조 문서, 기술 스택
- [x] 세 앱 공통 기반: config·db·Alembic·migrate·uv 잠금·JSON 로그·요청 ID·`/metrics`·계약 파일
- [x] Docker 실제 기동·DB 격리·영속성·백업 — Windows에서 T1~T5 확인 (2026-12-22)
- [x] Git: 단일 저장소(monorepo) 연결 (2026-12-22, 사용자)
- [x] 서비스 간 내부 인증 (R8) — 통합 확인 2026-12-22

### Phase 1 — MEMORY 및 CORE 기본
- [x] 1-A~C memory 계약·저장소·하이브리드 검색 — 한국어 문서 24개 평가(T8)
- [x] 1-D ONNX e5-small 다운로드·자동 선택·재임베딩 — Mac 테스트 DB 재임베딩과 ARM64 컨테이너 추론 확인(T14)
- [x] 1-E core 직원·대화·MockProvider — 통합 확인 2026-12-22
- [x] 1-F core 업무 큐·worker·일정 (자체 SKIP LOCKED 큐) — 통합 확인 2026-12-22
- [x] 1-G core→memory 연동 — 통합 확인 2026-12-22

### Phase 2 — ANALYTICS 데이터 수집
- [x] 파이프라인 기반 (종목·정규화·품질·레지스트리·합성 공급자·배치 수집)
- [x] 이벤트 감지 → outbox → core `POST /api/v1/events` → 업무 — 통합 확인 2026-12-22
- [ ] 실제 공급자 (국내 1, 미국 1) — 국내(KIS) 어댑터 구현, 미국(KIS) 어댑터 구현, 키로 실검증 대기 T35·T40
- [x] 뉴스·공시 수집, 중복 제거 — 기본 동작 확인, 남은 확인 T36
- [x] 정기 수집 작업 (analytics 일정 → 작업 큐) — 통합 확인 2026-12-22

### Phase 3 — 전략 연구 및 PAPER/REPLAY
- [x] 시점 기준 Market Context — 통합 확인 2026-12-22
- [x] 단일 종목 일봉 백테스트 + 벤치마크 — 통합 확인 2026-12-22
- [x] 모의 계좌·주문 — 통합 확인 2026-12-22
- [x] 워크포워드·미사용 구간 검증 — 통합 확인 2026-12-22
- [x] replay: 과거 이벤트 재생 → core 가상 시각 업무 — 통합 확인 2026-12-22
- [x] 다종목 백테스트·전략별 다계좌 비교·성과 지표 — 통합 확인 2026-12-22
- [x] 모의 계좌의 시장 ETF 비교 — Mac Docker analytics 테스트 DB 확인 2026-12-22
- [x] 시점 기준 유통 주식 수와 가치평가, 현금배당 — Mac Docker 통합 테스트 확인 2026-12-22
- [x] 장기 작업 큐 (`POST /api/v1/jobs` 202 + worker) — 기본 동작 확인, 남은 확인 T29

### Phase 4 — AI 연동 및 학습
- [x] 투자 판단 흐름 (제안 → 독립 검토 → paper 실행) — 통합 확인 2026-12-22
- [x] 업무 결과 → 기억 후보 (core memory_outbox) — 통합 확인 2026-12-22
- [x] 후보 검증 업무·승인/거절 — 기본 동작 확인, 남은 확인 T25
- [x] 제한된 직원 회의, CEO 승인 정책(버전·risk.paper 한도) — 통합 확인 2026-12-22
- [ ] 실제 AI 공급자 (사용자 승인 U4), Telegram (U5)

---

## 3. 테스트 대기 목록 (통과한 항목은 삭제됨. Docker가 있는 PC에서 실행 → 결과를 세션 로그에 기록하고 항목 삭제)

공통 준비 (Mac, 최상위 디렉터리): Docker Desktop 실행, uv 설치(`brew install uv` / `winget install astral-sh.uv`). Windows도 Docker가 켜져 있으면 실행할 수 있다(명령은 Git Bash 기준).
통합 테스트 DB는 각 앱 단독 compose의 `test` 프로필(`docker compose --profile test up -d --wait test-db`, 끝나면 `stop test-db`).

| ID | 대상 | 실행 명령 | 기대 결과 |
|---|---|---|---|
| T18 | worker 강제 종료 (남은 업무 재개는 확인함. 실행 중이던 업무의 임대 만료 후 재실행은 미확인) | 업무 실행 중 `docker compose kill core-worker` → 재기동 | 임대 만료 후 재실행, 최대 시도 초과 시 failed |
| T25 | 학습 승격 중 general 후보 승인 (dev 차단·거절은 확인함) | worker 실행 후 `GET :8001/api/v1/learning/candidates` → dev 후보 approve 시 409, 거절 가능 / mode=general 후보(실제 AI 도입 후 또는 memory에 직접 등록)를 risk-manager로 approve | verified 전환, memory 상태 이력 기록, 검증 업무 생성 |
| T27 | 실제 PDF 수집 (HTML은 확인함) | 실제 PDF(텍스트 PDF)·뉴스 HTML 1건씩 base64로 `POST :8003/api/v1/documents` → 청크 수·검색 결과 확인 | 추출 성공(스캔 PDF는 400), 한국어 검색 결과 관찰 기록 |
| T29 | 실행 중 강제 종료 (큐 실행은 확인함) | `POST :8002/api/v1/jobs`(walk_forward) → 202 → `GET /jobs/{id}` / 실행 중 `docker compose kill analytics-worker` → 재기동 | succeeded + 결과 id, 강제 종료 시 임대(120초) 만료 후 재실행. replay는 재실행 없이 failed |
| T34 | 판단 평가 | 7일 이상 지난 판단이 있는 DB에서 `POST :8001/api/v1/evaluations/run` → `GET /summary?include_synthetic=true` | 평가 기록 생성, worker 로그에 1시간마다 실행. 합성 데이터는 기본 집계에서 제외 |
| T35 | 실제 공급자 키 점검 | `.env`에 키 입력 후 `docker compose -f compose.yaml -f compose.local.yaml run --rm analytics python -m frontier_analytics.check_providers` (Docker 없이: `frontier-analytics`에서 `PYTHONPATH=src uv run python -m frontier_analytics.check_providers --env-file ../.env`) | kis·opendart `[정상]`, 키 값은 출력되지 않음. 삼성전자 최근 일봉을 증권사 화면과 대조 |
| T36 | 공시 → 업무 | 종목 수집(provider=kis) → `POST :8002/api/v1/jobs` {"kind":"ingest_news","params":{"provider":"opendart","instrument_ids":["XKRX:005930"],"lookback_days":3}} → `GET :8002/api/v1/news` | 공시 목록 저장, 중요 공시가 있으면 company-analyst 업무 1건. 재실행해도 늘지 않음 |
| T37 | 실제 일봉 이력 | `ingest_daily_bars`(provider=kis)로 1년치 수집 → `GET /ingestion/runs/{id}` | 기간 누락 없음(130일 단위 분할 확인), 거래정지일은 rows_rejected로 기록 |
| T38 | 실제 액면분할 | KIS로 분할 이력이 있는 종목을 분할일 전후로 수집(예: 삼성전자 2018-05-04 전후, `ingest_daily_bars` 2018-04-01~2018-06-30) → `GET /instruments/{id}/context?as_of=2018-05-31T00:00:00Z` | price_adjustments에 2018-05-04, ratio 0.02. 그날 price_jump 이벤트 없음 |
| T39 | 경고 발생·해소 (수집 대상 4개, 규칙 7개, 대시보드는 확인함) | `infra/monitoring/README.md`대로 실행 → Grafana 대시보드 확인 → `docker compose stop core-worker`로 대기 업무가 20분 이상 밀리게 한 뒤 경고 확인 | 서비스 3개 정상 표시, QueueStalled 경고 발생·해소 |
| T40 | KIS 미국 실제 일봉 (SEC 공시 시각은 확인함) | 키로 T35 연결 점검 → 미국 전략 계좌 등록 후 일일 작업 | Apple·SPY 저장, 마지막 거래일이 미국 시장과 일치 |
| T41 | OpenDART 실제 재무·주식 수 (SEC는 확인함) | `ingest_financials`(opendart, 삼성전자와 보통주 단일 회사) → 재무와 Market Context 조회 | 주요 계정과 주식 수가 같은 접수번호의 공시와 일치. 복수 종류 회사는 보통주 시가총액만 표시 |
| T42 | 실제 경제지표 (합성 데이터와 업무 첨부는 확인함) | `ingest_macro`(ecos, fred) → `GET /macro` → CEO 업무로 "XKRX:005930 분석" 등록 | 값이 한국은행·FRED 화면과 일치. 업무 결과 `result_meta`에 market_status·macro_status ok |
| T43 | CEO 화면 (로그인·조회 전용 API는 확인함, 화면은 미확인) | `npm run mock` + `npm run dev`(비밀번호 mock)로 5개 화면·그래프·좁은 화면·로그아웃 확인 → 통합 실행 http://127.0.0.1:8080 에서 `CEO_PASSWORD`로 로그인 | 화면 깨짐·콘솔 오류 없음. 로그인 상태에서 POST 요청은 403 |
| T44 | 실제 배당 자료 | 배당락일·지급일·주당 현금액이 모두 공식 확인된 종목을 선택해 `PUT /api/v1/instruments/{id}/dividends/{ex_date}` → 테스트 백테스트·모의 계좌 실행 | 공시와 지급액·시점이 일치하고, 배당락 전 보유분에 한 번 지급 |
| T45 | 운영 Restic 목적지 | U8 이후 `make backup-archive BACKUP=<검증된 백업>` → 대상 저장소에서 새 디렉터리에 `restic restore --verify` → `make restore-verify` | 세 덤프·역할 파일이 원본과 일치 |

---

## 4. 알려진 위험 / 미해결 이슈

| # | 내용 | 대응 |
|---|---|---|
| R1 | Windows `core.autocrlf=true`로 `.sh`가 CRLF가 되면 init 스크립트 실패 | `.gitattributes` LF 강제 |
| R2 | init 스크립트는 빈 볼륨 최초 기동 시에만 실행 | 재초기화는 사용자 승인 후 (`down -v` 무단 금지) |
| R4 | alembic.ini를 OS 기본 인코딩으로 읽음 (Windows cp949) | 설정은 `pyproject.toml [tool.alembic]` |
| R5 | kiwipiepy에 Linux ARM64 휠 없음 | 한글 bigram |
| R6 | 모델 파일이 준비되기 전에는 `auto`가 hash를 사용하므로 의미 검색 품질이 낮음 | 준비한 뒤 ONNX 재임베딩·재시작 절차는 memory README 참조 |
| R7 | memory `as_of` 검색의 status는 현재 값 | 시점 상태 조회는 후속 |
| R8 | CEO 화면은 조회 전용 쿠키를 쓴다. CEO 비밀번호·core 서비스 토큰을 바꾸면 기존 로그인은 무효 | 서비스 토큰 교체·복구 검증 완료. 화면 쓰기 기능 도입 전 추가 인증 설계 |
| R23 | 검증 업무 결과(AI 텍스트)는 자동으로 승인/거절되지 않는다 — 최종 결정은 API 호출(CEO 또는 risk-manager 이름으로) | 실제 AI 도입 후 구조화 출력으로 자동 권고 반영 검토 |
| R25 | 백업 중에도 API 쓰기는 가능 (worker만 정지) → 서비스 간 완전한 일관 스냅샷은 아님 | 서버 이전 시 API도 정지하는 절차 추가 |
| R26 | replay 이벤트는 한꺼번에 outbox에 들어가므로 core 업무가 대량 생성될 수 있음 (직원별 대기 상한 50에서 거절) | 소량 구간부터 실행, 필요 시 재생 속도 제어 추가 |
| R27 | 문서 수집은 OCR 미지원(스캔 PDF 거절), 원문 HTML 전체를 저장하지 않고 추출 텍스트만 저장 | 필요 시 원본 파일 저장소 추가 (라이선스 확인) |
| R24 | 워크포워드는 단일 종목 대상. 시도 횟수 보정(디플레이티드 샤프)은 한 번의 실행 안에서 시도한 조합만 반영하고, 여러 번 나눠 실행한 시도는 모름 | 실행 이력 전체의 시도 수 집계는 후속 |
| R9 | Windows 콘솔 한글 깨짐 | `PYTHONIOENCODING=utf-8` |
| R10 | 로컬 오버레이는 src만 bind mount → 마이그레이션 변경 시 재빌드 | `make up`(--build) |
| R11 | core 비동기 엔진이 이벤트 루프에 묶임 | 통합 테스트에서 엔진 캐시 초기화 |
| R12 | 일봉 재수집 값 변경 시 덮어쓰기(이력 없음) | 필요 시 bar_revisions |
| R13 | fixture = 실제 종목명 + 가짜 가격 | source 구분, 조회·context·모의 체결 기본 제외, 운영 비활성 |
| R14 | analytics 동기 API도 호환을 위해 남아 있음 | 오래 걸리는 작업은 `POST /api/v1/jobs` 사용 |
| R28 | 장기 작업 worker는 한 번에 1건, 실행 중 취소·작업별 시간 제한 없음 | 부하 측정 후 worker 수·제한 추가 |
| R29 | risk.paper 한도는 1회 매수 금액만 검사하고 판단 당시 종가 기준. 전략 계좌 주문(analytics)에는 적용되지 않음 | 일일 손실·종목 비중 한도는 U6 결정 후 설계 |
| R31 | 판단 평가와 모의 계좌 시장 비교는 같은 거래일·출처의 ETF 일봉을 사용한다. 각 평가 시점에 ETF 일봉이 없으면 비교값은 비어 있다. 두 비교 모두 배당 미반영 | 일일 작업이 기준 ETF를 함께 수집. 배당 총수익률은 R38 |
| R32 | 정기 일정은 요일만 보고 거래소 휴일을 모름 (휴일에도 실행되지만 새 일봉이 없으면 같은 기준일이라 주문 없음) | 거래소 달력 도입 시 반영 |
| R33 | 참고 자료 구역 분리는 지시 주입 위험을 줄일 뿐 막지 못함 | AI 직원에게 주문 권한을 주지 않는 원칙 유지 |
| R34 | KIS·OpenDART·RSS의 저장·이용 조건과 KIS 호출 한도를 공식 약관으로 확인하지 못함 (`verified=false`) | 키 발급 시 약관 확인 후 ProviderInfo 갱신. 재배포 금지 |
| R35 | 가격 조정은 KIS 수정주가 종가로 역산한 값이라 반올림 오차 이내의 작은 조정은 놓칠 수 있음. 공급자가 나중에 정정한 조정을 지우지는 않음 | T38로 실제 분할 검증 |
| R36 | KIS 토큰을 프로세스별로 보관(API·worker 각각 발급)해 재시작을 반복하면 발급 제한에 걸릴 수 있음 | 작업 재시도로 회복. 잦으면 공유 보관 방식 검토 |
| R37 | 뉴스의 종목 연결은 제목 속 이름 일치라 세 글자 미만 종목명은 놓치고, 일반 단어와 같은 이름은 잘못 연결될 수 있음 | 실제 기사로 정확도 측정 후 별칭·제외어 추가 |
| R38 | 등록된 현금배당은 백테스트·모의 계좌의 지급 현금에 반영한다. 미수배당·세금·시장 ETF 벤치마크 배당과 같은 날 복수 지급은 미반영 | T44 실자료 확인 후 자동 수집 및 벤치마크 총수익 범위 정의 |
| R39 | 경고가 Grafana 화면에만 표시되고 전송되지 않음 | Telegram(U5) 연동 후 알림 전송 |
| R40 | SEC 제출 목록 UTC 시각과 공시 페이지 미국 동부 시각은 일치했다. 실제 공개 시각은 접수 후 약 3분으로 추정 | 관측 시각보다 늦게 기록하지 않는다. 기존에 저장한 공시는 재작성하지 않는다 |
| R41 | KIS의 "아멕스" ETF를 모두 ARCX로 표기해 실제 상장 거래소와 다를 수 있음(시세 조회에는 영향 없음). 미국 일봉의 원주가·수정주가 구분과 응답 건수는 공식 예제만 보고 구현 | T40 |
| R42 | 결산기가 12월이 아닌 국내 회사와 일부 계정·주식 수의 자료가 비어 있을 수 있다. SEC 다중 티커의 회사 주식 수는 종목별로 배분하지 않는다. TTM 필수 기간과 양의 분모가 빠지면 비율은 null | OpenDART 실검증 T41 |
| R43 | 경제지표 발표 시각을 주지 않는 ECOS는 일별 다음 날, 월별은 다음 달 11일부터 알 수 있었던 것으로 근사. 과거분은 개정 전 값이 아닐 수 있음 | 과거 재현 해석 시 유의 |
| R30 | 정책 활성화의 `ceo`는 요청 본문 이름으로만 확인 (서비스 토큰 보유자면 가능) | R8과 함께 CEO 인증 설계 |
| R15 | fixture 휴일은 주말만 | 실제 공급자·거래소 달력 도입 시 반영 |
| R16 | memory 장애 시 core 대화가 재시도로 최대 ~1초 지연 | 측정 후 조정 |
| R17 | 모의 체결은 "최근 일봉 종가 + 슬리피지" (실시간 시세 아님, 장중 가격 변동 미반영) | 실시간 공급자 도입 시 개선. 결과 해석 시 주의 |
| R18 | 모의 주문 멱등 키 경합(동시 같은 키) 시 IntegrityError 가능 | 빈도 낮음, 필요 시 재조회 처리 추가 |
| R19 | 판단 실행이 거절되면 같은 멱등 키 때문에 재실행해도 같은 거절 | 새 판단을 만들어야 함 (의도된 동작, 문서화) |
| R20 | 이벤트 임계값(±8%, 3배)·백테스트 비용(수수료 1.5bp, 슬리피지 5bp, 매도세 18bp)은 초기 가정 | 실제 데이터·증권사 조건 확인 후 조정 |
| R21 | (해소 2026-12-22) ONNX 모델 다운로드·로딩·추론 확인. 로딩 약 5초, 메모리 약 1.2GB | 서버 메모리 산정에 반영 |
| R22 | 백테스트 결과는 합성 데이터일 경우 의미 없음 (`synthetic: true` 표시) | 실제 데이터 확보 후 연구 |

---

## 5. 세션 로그 (최신이 위, 세션마다 한 블록 추가)

형식:
```
### YYYY-MM-DD — 도구명 (머신) — 작업 제목
- 목표:
- 변경 파일:
- 실행한 명령과 결과:
- 미실행/실패와 사유 (→ 테스트 대기 ID):
- 남은 일 / 다음 세션에게:
```

### 2026-12-22 — Codex (Mac) — 토큰 교체·첫 기동 복구·사용자 설정 인수인계
- 서비스 토큰 교체 스크립트 및 `make rotate-token`을 추가했다. Compose에서 수신자와 호출자를 찾아 관련 컨테이너만 갱신하고, 중지 상태 유지·새 토큰 인증·이전 토큰 거부·실패 시 이전 환경 파일 복구를 검증한다. 격리 프로젝트의 테스트 토큰 3개로 확인했다.
- 첫 격리 프로젝트에서는 Mac 바인드 초기화 파일 권한 문제로 세 DB가 빠졌는데 PostgreSQL 준비 검사가 통과하는 문제가 재현됐다. `infra/database/Dockerfile`로 초기화 파일을 이미지에 포함하고 TCP로 세 DB·vector 확장 준비를 확인하도록 바꿨다. 새 빈 볼륨에서 마이그레이션 3개, 앱·worker 기동, DB 3개·vector·계정별 접근 분리와 실제 CLI 토큰 교체를 확인했다. 테스트 프로젝트 컨테이너는 중지하고 볼륨은 보존했다.
- 외부 키 신청 링크와 `.env` 입력 위치, Telegram BotFather와 개인 사용자 ID 확인 절차를 `docs/USER_ACTIONS.md`에 정리했다. Mac의 기본 DB 볼륨이 없는 것을 확인한 뒤 내부 DB·서비스용 예시 값·빈값 9개만 무작위값으로 채웠다. SEC 연락처와 Telegram 토큰은 보존했다.
- `python3 infra/scripts/check_telegram.py`로 사용자가 넣은 토큰의 `getMe` 연결을 확인했다. 개인 `/start`와 허용 사용자 ID를 확인한 뒤 Telegram 알림·응답 연동을 진행한다. KIS·OpenDART·ECOS·FRED는 사용자가 키 입력을 알린 뒤 공급자별로 검증한다.
- `python3 -m unittest discover -s infra/tests` 7건, infra ruff·셸 문법·`git diff --check` 통과. 임시 Compose 테스트에서는 세 토큰의 교체·중지 서비스 유지·이전 토큰 401과 고의 검증 실패 뒤 인증 복구를 확인했다. 다음 작업과 남은 검증의 위치는 NEXT_TASK 및 HANDOFF에 정리했다.

### 2026-12-22 — Codex (Mac) — 가치평가·현금배당·ONNX 검색·Restic 및 SEC 실검증
- 유통 주식 수와 최근 12개월 순이익을 사용해 Market Context에 시가총액·PER·PBR을 추가했다. core 업무 참고자료와 OpenAPI v1을 갱신했다. 마이그레이션 `0013`은 기존 보고서 계정을 보존하며 같은 공시의 주식 수를 보강할 수 있다. 마이그레이션 `0014`는 확인된 현금배당과 모의 계좌 지급 이력을 저장한다. 단일·다종목·워크포워드 백테스트 및 모의 계좌에서 배당금을 지급일 이후 반영한다.
- SEC 사용자가 제공한 연락처로 Apple 최근 100일 공시 44건과 Apple·Berkshire 재무를 읽었다. Apple 10-K `0000320193-26-000026`의 2026-09-26 유통 주식 수 14,532,259,000주와 자기자본 USD 112,093,000,000이 공식 공시와 일치했다. `ingest_financials`를 전용 Docker DB에서 실행하면 8건 저장, 같은 범위 재수집은 0건 저장이었다. Berkshire 복수 티커는 회사 전체 주식 수를 특정 티커로 배분하지 않는다.
- SEC Apple 10-K 접수 API `13:05:15Z`와 공시 페이지 `08:05:15 EST`, 10-Q API `10:01:02Z`와 페이지 `06:01:02 EDT`가 동일했다. 임시 5시간 여유를 제거하고 공개 지연을 3분으로 조정했다. `PYTHONPATH=src python -m frontier_analytics.check_providers --env-file ../.env --provider sec_edgar`는 정상, 최근 400일 Apple 보고서 4건 모두 주식 수 포함.
- memory 한국어 문서 24개를 각 2가지 표현으로 검색하고, 문서 24청크·기억 1건을 재임베딩했다. 바꿔 쓴 질의 top-3는 hash 14/24, ONNX 18/24, MRR@5는 0.470 → 0.680이었다. 같은 실행의 바꿔 쓴 질의 API p50은 6.3ms → 15.3ms, ONNX 로딩·첫 질의 1.09초, 프로세스 최고 RSS 약 1,150MiB였다. 소규모 수작업 평가로 운영 품질을 추정할 수 없다. model 파일이 준비된 `auto`에서 Mac과 ARM64 컨테이너 모두 384차원 추론을 확인했다.
- 최종 테스트: 전용 Docker DB를 연결한 `.venv/bin/python -m pytest -q --tb=short -x`에서 analytics 144건, core 93건 통과. memory는 `MEMORY_TEST_MODEL_DIR`를 더해 54건 통과. ruff·Alembic `upgrade head --sql`·Compose 설정 검증·`bash -n`·`git diff --check` 통과. `docker compose --env-file .env.example -f compose.yaml build core analytics memory web` 및 `docker image inspect`로 4개 모두 `linux/arm64` 확인(T7).
- Restic 0.20.0 임시 로컬 저장소에서 합성 백업 5개 파일 보관·재실행 스냅샷 생략·`restore --verify`·`check --read-data`·매니페스트 검증을 확인했다. `.env` 제외 및 변조된 역할 파일 거부도 확인했다. 운영 DB 복원과 원격 전송은 수행하지 않았다.
- memory 기존 55432 포트가 사용 중이어서 별도 Compose 프로젝트의 56432에 전용 DB를 생성했다. 이번에 사용한 세 전용 테스트 DB는 중지했다. Python 테스트의 기존 의존성 경고는 기능 검증을 막지 않았다.
- 다음은 `NEXT_TASK.md`의 서비스 토큰 교체 절차다. KIS·OpenDART·경제지표 키가 추가되면 해당 연결 점검을 우선한다. 실제 배당 수집과 운영 백업 위치는 T44·T45에 남겼다.

### 2026-12-22 — Codex (Mac) — 인수인계 및 모의 계좌 시장 ETF 비교
- 목표: 문서·Git·코드를 대조하고 사용자 지시에 따라 키 없이 진행할 모의 계좌 시장 비교를 구현한다. 작업 시작 시 `main`과 로컬 `origin/main`은 `f0cabf7`이었고 작업 트리는 깨끗했다. 설계 문서에 남은 독립 Git·submodule은 DECISIONS의 monorepo 결정으로 대체됐다.
- 변경: analytics `paper_trading/{service,snapshots}.py`, `pipelines/daily.py`, 응답 스키마·OpenAPI v1, nullable 마이그레이션 `0012`, 시장 비교 통합 테스트. 한국·미국 ETF 비교, 늦게 이용 가능한 일봉, 거래일·출처 불일치, 분할, 기존 평가액·동일 비중 비교, 현금 보유 및 동일 날짜 재실행을 확인했다.
- 결과: Mac analytics `uv --no-cache run --locked pytest -q` 변경 전 116 passed / 24 skipped. 변경 후 `docker compose --profile test up -d --wait test-db` 및 `ANALYTICS_TEST_DATABASE_URL`을 설정한 `.venv/bin/python -m pytest -q --tb=short -x` 142 passed. `.venv/bin/ruff check .`, `.venv/bin/alembic upgrade head --sql`, core `uv --no-cache run --locked pytest -q tests/contract --tb=short` 4 passed. 로컬·운영 Compose 설정 검증은 `.env.example`을 명시해 통과했다.
- 테스트 중 샌드박스에서 PyPI 다운로드 및 로컬 Docker DB 접속이 제한됐다. 승인된 재실행에서 의존성 설치와 통합 테스트가 성공했다. analytics 전용 테스트 DB는 검증 후 중지했다.
- 남은 일: Mac에 최상위 `.env`가 없어 실제 공급자 검증(T35~T38, T40~T42)은 키 입력 후 진행한다. 키 입력 전에는 상장 주식 수 및 가치평가 지표(NEXT_TASK 1순위)를 이어간다. T7·T43과 나머지 운영 항목은 §3 참조. 코드는 작업 트리에 있다.

### 2026-12-22 — Claude Code (Windows) — 테스트 대기 목록 실행
- 목표: Docker로 통합 테스트와 서비스 간 E2E 확인 (검증 기준 약 2% → 36%).
- 고친 버그: ① analytics 재무 저장 건수가 음수로 기록됨(`fundamentals/service.py`, rowcount → RETURNING) ② memory ONNX 임베더가 tokenizers 1.0과 맞지 않아 시작 실패(`embeddings/onnx.py`, 회귀 테스트 추가).
- 테스트 쪽 수정: core conftest에 Windows용 이벤트 루프, 프롬프트 버전 v2 반영, 미등록 공급자 404 확인을 `nope`로 변경. 테스트 DB 주소를 `127.0.0.1`로 변경(Windows에서 `localhost`는 첫 연결에 130초 이상 걸림).
- 결과(통합 포함): core **92 passed** / analytics **140 passed** / memory **52 passed**, ruff 통과.
- E2E(합성 데이터) 통과: T1~T5, T11, T13, T15~T17, T19~T24, T26, T28, T30~T33. T18·T25·T27·T29·T39·T41~T43은 일부만 확인했고 남은 부분을 §3에 적었다. T28은 두 전략 모두 신호가 0이라 주문이 없었다(주문 경로는 통합 테스트로 확인). T34는 7일 지난 판단이 없어 API 응답만 확인.
- 관찰: 5년 일봉 백테스트 0.1초, 워크포워드 약 1초. ONNX 질의 약 10ms, 뜻이 비슷한 한국어 5문장 중 5개를 맞게 찾음(소규모 확인일 뿐 품질 평가 아님).
- 미실행: T7(ARM64), T8, T35~T38, T40(키 없음), T43 화면.
- 현재 환경: 통합 서비스가 Windows에서 실행 중이고 DB에 합성 시험 데이터가 있다. `e2e-daily` 일정은 꺼 두었다. 변경은 커밋·푸시함.

### 2026-12-22 — Claude Code (Windows) — Codex 인수인계 정리
- 목표: 다음 작업자(Codex)가 문서만 읽고 재개할 수 있게 정리. 코드 변경 없음.
- 변경 파일: `docs/{HANDOFF,USER_ACTIONS,NEXT_TASK,PROGRESS}.md`, `README.md`, `frontier-analytics/NEXT_TASK.md`.
- 실행한 명령과 결과: 새로 만든 uv 환경에서 `uv lock --check`(세 앱 일치), `uv run --locked pytest -q` → core **72 passed, 20 skipped** / analytics **116 passed, 24 skipped** / memory **36 passed, 15 skipped**, ruff 통과. web `npm test` 5 passed, 빌드 성공.
- 미실행/실패와 사유: 통합 테스트 59건·Docker·실제 키 검증(Docker 꺼짐, `.env` 없음).
- 남은 일 / 다음 세션에게: HANDOFF §2 순서대로. 이전 세션의 미커밋 변경까지 모두 커밋·푸시함(be45f5d~).

### 2026-12-22 — Claude Code (Windows) — 재무·경제지표, 업무 시장 자료, CEO 화면 초안
- 목표: NEXT_TASK 1·2순위. 도중에 사용자가 화면보다 나머지 기능을 우선하라고 지시해 화면은 초안에서 중단 (구현 기준 약 51% → 55%).
- 변경 파일:
  - analytics: `fundamentals/`·`macro/`·`api/macro.py`·`providers/{opendart_financials,sec_financials,ecos,fred}.py`·마이그레이션 0010·0011(신규), `providers/{opendart,sec_edgar,fixture,registry,base}.py`, `market_context/builder.py`, `jobs/handlers.py`, `api/{schemas,instruments}.py`, `check_providers.py`, 계약, tests
  - core: `context/market_context.py`·`session.py`·`api/{session,market}.py`(신규), `tasks/executor.py`, `worker.py`, `security.py`, `clients/`, 계약, tests
  - web: `frontier-web/`(신규). 최상위: `compose.yaml`·`compose.local.yaml`(web), `bootstrap.sh`·`.env.example`(CEO_PASSWORD, ECOS·FRED 키), `docs/*`
- 실행한 명령과 결과 (Windows, 임시 venv, `pytest -q`): analytics **116 passed, 24 skipped**(두 묶음으로 나눠 실행) / core **72 passed, 20 skipped**. web `npm test` 5 passed, `npm run build` 성공. ruff, analytics alembic 오프라인 SQL, compose config 통과. ECOS는 공개 시험 키(최대 10건)로 기준금리·국고채·환율·물가 실제 응답 확인.
- 미실행/실패와 사유: 통합 테스트 59건·web 이미지 빌드(Docker 미실행), 브라우저 확인(화면 작업 중단), OpenDART·SEC 재무와 FRED 실제 호출(키·연락처 없음).
- 남은 일 / 다음 세션에게: NEXT_TASK 참조. 변경은 미커밋.

### 2026-12-22 — Claude Code (Windows) — 미국 데이터, 시장 대비 평가
- 목표: NEXT_TASK 1순위 일부(미국 일봉·SEC 공시)와 3순위(시장 대비 평가) (구현 기준 약 50% → 51%).
- 변경 파일:
  - analytics: `providers/sec_edgar.py`(신규), `providers/{kis,registry,base}.py`, `storage/adjustments.py`(달러 반올림 단위), `pipelines/daily.py`(기준 ETF 함께 수집), `news_intelligence/service.py`, `instruments/schemas.py`(XASE), `check_providers.py`, 계약, tests
  - core: `evaluation/{rules,service,models,schemas}.py`, 마이그레이션 0008(신규), 계약, tests
  - 최상위: `compose.yaml`·`.env.example`(SEC_USER_AGENT), `docs/*`
- 실행한 명령과 결과 (Windows, 임시 venv, `pytest -q`): analytics **102 passed, 21 skipped** / core **63 passed, 20 skipped**. memory는 코드 변경 없어 재실행하지 않음. ruff, core alembic 오프라인 SQL, compose config 통과. KIS 공개 종목 파일 실제 다운로드 → 17,355종목(중복 ID 없음).
- 미실행/실패와 사유: KIS 미국 일봉(키 없음)·SEC 실제 호출(연락처 미입력) T40, 통합 테스트 56건(Docker 미실행).
- 남은 일 / 다음 세션에게: NEXT_TASK 참조. 변경은 미커밋.

### 2026-12-22 — Claude Code (Windows) — 가격 조정, 통계 보정, 모니터링
- 목표: NEXT_TASK 1~3순위 (구현 기준 약 47% → 50%).
- 변경 파일:
  - analytics: `storage/adjustments.py`·`paper_trading/corporate_actions.py`·`evaluation/significance.py`·`queue_metrics.py`·마이그레이션 0009(신규), `providers/kis.py`(수정주가 종가), `collectors/batch.py`, `events/service.py`, `market_context/builder.py`, `backtest/{service,walk_forward}.py`, `paper_trading/{service,snapshots,strategy_runner}.py`, `evaluation/performance.py`, `observability.py`, `db.py`(연결 3초 제한), 계약, tests
  - core: `evaluation/{rules,service}.py`(판단 평가에 분할 반영), `queue_metrics.py`(신규), `observability.py`, tests
  - 최상위: `compose.monitoring.yaml`·`infra/monitoring/*`(신규), `infra/scripts/bootstrap.sh`·`.env.example`(GRAFANA_ADMIN_PASSWORD), `docs/*`
- 실행한 명령과 결과 (Windows, 임시 venv, `pytest -q`): analytics **96 passed, 21 skipped**(두 묶음으로 나눠 실행) / core **60 passed, 20 skipped**. memory는 코드 변경 없어 재실행하지 않음. ruff, analytics alembic 오프라인 SQL, compose config(기본·local·prod·monitoring) 통과.
- 발견해 고친 문제: DB에 연결되지 않으면 `/metrics`가 끝없이 대기 → 연결 3초(analytics)·조회 5초(core) 제한.
- 미실행/실패와 사유: 통합 테스트 56건, 모니터링 스택 기동과 경고 규칙 문법 검사(Docker 미실행, T39), 실제 분할 검증(키 없음, T38).
- 남은 일 / 다음 세션에게: NEXT_TASK 참조. 변경은 미커밋.

### 2026-12-22 — Claude Code (Windows) — 뉴스·공시, 실제 공급자 어댑터, 전략 추가
- 목표: NEXT_TASK 1순위와 2순위 일부, 사용자가 저녁에 키를 넣으면 바로 쓸 수 있게 준비 (구현 기준 약 43% → 47%).
- 변경 파일:
  - analytics: `providers/{http,kis,opendart,rss}.py`·`normalization/news.py`·`news_intelligence/{rules,models,service}.py`·`api/news.py`·`check_providers.py`·마이그레이션 0008(신규), `providers/{base,registry,fixture}.py`, `events/*`(dedupe_key), `jobs/handlers.py`(ingest_news), `strategy_engine/base.py`(momentum·mean_reversion), `observability.py`(httpx URL 로그 차단), `config.py`, 계약(openapi, market-event v1에 disclosure·news 추가), tests
  - core: `events/{schemas,service}.py`(disclosure·news 업무), 계약, tests
  - 최상위: `compose.yaml`(공급자 환경변수), `.env.example`, `infra/scripts/bootstrap.sh`(줄바꿈 없는 .env 보호), `docs/*`
- 실행한 명령과 결과 (Windows, 임시 venv, `pytest -q`): analytics **85 passed, 20 skipped** / core **59 passed, 20 skipped**. memory는 코드 변경 없어 재실행하지 않음. ruff, alembic 오프라인 SQL, compose config(기본·local·prod) 통과. KIS 종목 마스터는 실제 서버에서 받아 4,340종목 파싱 확인(키 불필요).
- 미실행/실패와 사유: KIS 일봉·OpenDART 실제 호출(키 없음, T35~T37), 통합 테스트 55건과 Docker·E2E(Docker 미실행).
- 남은 일 / 다음 세션에게: NEXT_TASK 참조. 변경은 미커밋.

### 2026-12-22 — Claude Code (Windows) — 정기 실행·평가액 기록, 참고 자료 컨텍스트, 판단 평가, 기억 통합
- 목표: NEXT_TASK 1~4순위 (구현 기준 약 40% → 43%).
- 변경 파일:
  - analytics: `pipelines/daily.py`·`jobs/schedules.py`·`paper_trading/snapshots.py`·`api/job_schedules.py`(신규), `jobs/{service,handlers}.py`, `job_worker.py`(일정 확인), `api/{jobs,schemas,research}.py`, `evaluation/performance.py`(최대 낙폭), `providers/{base,fixture}.py`(source), 마이그레이션 0007, 계약, tests
  - core: `context/reference_context.py`·`evaluation/{models,rules,service,schemas}.py`·`api/evaluations.py`(신규), `clients/memory.py`(문서 검색·관계 조회), `context/builder.py`(참고 자료 구역), `agents/prompts.py`(v2), `tasks/executor.py`, `worker.py`(판단 평가 주기 실행), `config.py`, 마이그레이션 0007, 계약, tests
  - memory: `consolidation/{schemas,service}.py`·`api/consolidation.py`(신규), `knowledge_graph/{schemas,service}.py`·`api/graph.py`(mentions), 계약, tests
  - 최상위: `compose.yaml`(core-worker ANALYTICS_URL), `compose.prod.yaml`(core-worker 합성 자료 차단), `docs/*`
- 실행한 명령과 결과 (Windows, 임시 venv, `pytest -q`): analytics **67 passed, 18 skipped** / core **58 passed, 20 skipped** / memory **36 passed, 15 skipped**. ruff 통과, analytics·core alembic 오프라인 SQL 정상(memory는 마이그레이션 변경 없음), compose config(기본·local·prod) OK.
- 미실행/실패와 사유: 통합 테스트 53건과 Docker·E2E (DB 없음, T1~T34).
- 남은 일 / 다음 세션에게: NEXT_TASK 참조. 변경은 미커밋(사용자 요청 시 커밋).

### 2026-12-22 — Claude Code (Windows) — 다종목·전략 계좌·성과 지표, 회의·정책, 지식 그래프, 장기 작업 큐
- 목표: NEXT_TASK 1~4순위. 이전 세션이 잠금 `IN_PROGRESS` 상태로 끊겨(1~3순위 코드 작성, 문서 미반영) 코드를 검토하고 이어받았다.
- 이어받은 코드에서 고친 문제:
  - 다종목 백테스트: 신호일에 일봉이 없는 종목이 다음 날 전량 매도되던 오류, 늦게 상장된 종목이 벤치마크에서 빠지던 오류 → 신호·체결을 다음 일봉까지 미룸.
  - 전략 계좌: 멱등 키에 방향이 있어 같은 날 재실행 시 반대 주문이 가능하던 문제 → 키에서 방향 제거. 일봉 출처가 섞이면 최신 출처만 사용.
  - 정책: 초안 생성도 CEO만 가능, 동시 생성·활성화 충돌을 409로 처리.
  - 지식 그래프: 별칭 검색·와일드카드 처리, confirmed → inferred 하향 금지, 동시 등록 409.
- 변경 파일:
  - analytics: `evaluation/performance.py`·`jobs/{models,handlers,service}.py`·`job_worker.py`·`api/jobs.py`·`backtest/portfolio.py`·`paper_trading/strategy_runner.py`(신규), `backtest/service.py`, `paper_trading/{models,service}.py`, `api/{schemas,research}.py`, `config.py`, `main.py`, `storage/models.py`, 마이그레이션 0005~0006, 계약, tests
  - core: `meetings/*`, `policies/*`, `api/{meetings,policies}.py`, `decisions/service.py`(한도 검사), 마이그레이션 0006, 계약, tests
  - memory: `knowledge_graph/*`, `api/graph.py`, 마이그레이션 0003, 계약, tests
  - 최상위: `compose*.yaml`(analytics-worker), `infra/scripts/{backup,restore}.sh`(worker 포함), `docs/*`
- 실행한 명령과 결과 (Windows, 임시 venv, `pytest -q`): analytics **59 passed, 17 skipped** / core **50 passed, 19 skipped** / memory **34 passed, 13 skipped**. ruff 통과, 세 앱 alembic 오프라인 SQL 정상, compose config(기본·local·prod) OK, 백업·복원 스크립트 `bash -n` OK.
- 미실행/실패와 사유: 통합 테스트 49건과 Docker·E2E (DB 없음, T1~T31). 임시 디렉터리의 휴대용 PostgreSQL로 통합 테스트를 돌리려 했으나 실행 권한이 거부되어 하지 않았다.
- 남은 일 / 다음 세션에게: NEXT_TASK 참조. 변경은 미커밋(사용자 요청 시 커밋).

### 2026-12-22 — Claude Code (Windows) — 학습 루프 2단계, 문서 수집, 백업·복원, replay
- 목표: NEXT_TASK 1~4순위 구현 (구현 기준 약 32% → 37%).
- 변경 파일:
  - memory: `memories/service.py`·`api/memories.py`(목록 조회), `parsers/extract.py`, `chunking/splitter.py`, `documents/{models,schemas,service}.py`, `api/documents.py`, `storage/models.py`, `migrations/versions/0002_documents.py`, `migrations/env.py`, `reembed.py`(청크 포함), `pyproject.toml`·`uv.lock`(pypdf·trafilatura), tests
  - core: `clients/memory.py`(목록·단건·상태 변경, GET 재시도), `academy/review.py`(신규), `academy/learning.py`(검증 업무·replay mode), `api/learning.py`(후보 목록·승인·거절), `events/{schemas,service}.py`(replay 필드), `tasks/{models,schemas,service,executor}.py`(run_mode·as_of·기억 컨텍스트), `context/{builder,memory_context}.py`, `worker.py`, `config.py`, `migrations/versions/0005_task_replay.py`, tests
  - analytics: `replay/{models,service}.py`(신규), `api/replay.py`(신규), `events/{models,service,publisher}.py`(outbox payload·replay), `contracts/events/market-event-v1.schema.json`(선택 필드 mode·replay_run_id·as_of), `migrations/versions/0004_replay.py`, tests
  - 최상위: `infra/scripts/backup.sh`(재작성), `infra/scripts/restore.sh`(신규), `Makefile`(restore·restore-verify), `docs/*`
- 실행한 명령과 결과 (Windows, 임시 venv): core **47 passed, 16 skipped** / analytics **39 passed, 13 skipped** / memory **32 passed, 11 skipped**, ruff 통과, alembic SQL(core 0005, analytics 0004, memory 0002) 정상, `bash -n` 백업·복원 스크립트 문법 OK, `restore.sh --verify-only`를 가짜 백업으로 실행 → 정상 OK·변조 파일 checksum mismatch로 중단 확인.
- 미실행/실패와 사유: DB·Docker·서비스 간 검증 (T1~T27).
- 남은 일 / 다음 세션에게: NEXT_TASK 참조. 이 세션 변경도 미커밋(사용자 요청 시 커밋).

### 2026-12-22 — Claude Code (Windows) — Git 연동 반영, 사용자 할 일 정리, 내부 인증·학습 루프·워크포워드
- 목표: 사용자 Git 연동(단일 저장소) 반영, 사용자 할 일 문서화, 기능 개발 계속.
- 변경 파일:
  - 문서: `docs/USER_ACTIONS.md`(신규), `AGENTS.md`(Git 커밋 규칙, monorepo), 앱 `AGENTS.md`, `README.md`(Git 절), `docs/{DECISIONS,PROGRESS,PROJECT_STRUCTURE,NEXT_TASK,HANDOFF}.md`
  - 세 앱: `security.py`(신규), `config.py`(api_token·auth_disabled·호출 토큰), `main.py`(인증 미들웨어), `tests/conftest.py`·`tests/test_auth.py`(신규), 단독 compose `AUTH_DISABLED`
  - core: `clients/{memory,analytics}.py`(토큰·호출자 헤더, MemoryClientError.status_code), `academy/{models,learning}.py`(신규), `api/learning.py`(신규), `tasks/{service,executor}.py`, `worker.py`, `storage/models.py`, `migrations/versions/0004_memory_outbox.py`, tests
  - analytics: `outbox_worker.py`(토큰), `backtest/{engine(start_index),walk_forward(신규),models(kind),service}.py`, `api/{schemas,research}.py`, `migrations/versions/0003_backtest_kind.py`, tests
  - 최상위: `infra/scripts/bootstrap.sh`(없는 키만 추가, API 토큰 3개), `.env.example`, `compose.yaml`(토큰 전달)
- 실행한 명령과 결과 (Windows, 임시 venv): core **41 passed, 13 skipped** / analytics **37 passed, 12 skipped** / memory **26 passed, 7 skipped**, ruff 통과, alembic SQL(core 0004, analytics 0003) 정상, compose config OK, bootstrap.sh 임시 디렉터리 실행 시 기존 값 유지·없는 키 6개 생성 확인. Git: 작업 트리 깨끗한 상태에서 시작, LF 저장·비밀 파일 미추적 확인.
- 미실행/실패와 사유: DB·Docker·서비스 간 검증 (T1~T23).
- 남은 일 / 다음 세션에게: NEXT_TASK 참조. 사용자 할 일은 `docs/USER_ACTIONS.md`. 커밋은 사용자 요청 시에만.

### 2026-12-22 — Claude Code (Windows) — 업무 큐·이벤트 흐름·투자 판단, 백테스트·모의투자, ONNX 임베딩
- 목표: 진행률 최대화. 서비스 간 비동기 흐름 완성과 Phase 3 기반.
- 변경 파일:
  - frontier-core: `tasks/{models,schemas,rules,service,executor}.py`, `worker.py`, `events/{models,schemas,service}.py`, `decisions/{models,schemas,service}.py`, `clients/analytics.py`, `api/{tasks,events,decisions}.py`, `context/builder.py`(업무 요청), `config.py`, `main.py`, `storage/models.py`, `migrations/versions/0002_tasks_events.py`·`0003_decisions.py`, `contracts/openapi-v1.json`, tests(unit 2, integration 2, contract 보강), compose(worker)
  - frontier-analytics: `indicators/daily.py`, `events/{detector,models,service,publisher}.py`, `outbox_worker.py`, `market_context/builder.py`, `strategy_engine/base.py`, `backtest/{engine,models,service}.py`, `paper_trading/{models,service}.py`, `api/{events,research}.py`, `api/schemas.py`·`api/instruments.py`·`api/ingestion.py`, `collectors/{models,batch}.py`, `providers/fixture.py`(충격일), `config.py`, `main.py`, `storage/models.py`, `migrations/versions/0002_events_research.py`, `contracts/events/market-event-v1.schema.json`(신규), `contracts/openapi-v1.json`, tests(unit 2, integration 1)
  - frontier-memory: `embeddings/{__init__,onnx,download}.py`, `reembed.py`, `config.py`, `memories/service.py`, `Dockerfile`(모델 디렉터리), `compose.yaml`(모델 볼륨), `pyproject.toml`·`uv.lock`(numpy·onnxruntime·tokenizers), tests
  - 최상위: `compose.yaml`(core-worker, analytics-outbox, memory-models), `compose.local.yaml`, `compose.prod.yaml`, `docs/*`
- 실행한 명령과 결과 (Windows, 임시 venv, DB 없음):
  - `pytest -q`: core **35 passed, 12 skipped** / analytics **31 passed, 11 skipped** / memory **24 passed, 7 skipped**
  - `ruff check`: 세 앱 통과 / `alembic upgrade head --sql`: core 0001~0003, analytics 0001~0002 정상
  - compose config: 통합 local/prod, 앱 단독 3종 OK / 한국어 헤더 누락 없음
  - PyPI 확인: onnxruntime 1.32.0·tokenizers 1.0.0·numpy 2.5.5 모두 Linux aarch64·macOS arm64 휠 있음
  - fixture 2년 일봉에서 종목당 이벤트 9~11건, 품질 오류 0건 (로컬 스크립트)
- 미실행/실패와 사유: DB·Docker·서비스 간·모델 다운로드 검증 → 데몬 미실행/네트워크 모델 미다운로드 (T1~T20).
- 결정: 업무 큐는 procrastinate 대신 자체 SKIP LOCKED 큐, 이벤트 계약 JSON Schema는 analytics 소유, 투자 판단은 paper 전용·독립 검토 필수 (DECISIONS 참조).
- 남은 일 / 다음 세션에게: NEXT_TASK 참조. Mac이면 테스트 대기 목록 먼저.

### 2026-12-22 — Claude Code (Windows) — core 1-E·memory 연동, analytics 수집 틀, 공통 관측성
- 목표: 세 서비스의 틀을 같은 구조로 맞추고 핵심 기능 골격 구현.
- 변경 파일:
  - frontier-core: `config.py`, `db.py`(async), `errors.py`, `observability.py`, `export_openapi.py`, `main.py`, `storage/{base,models}.py`, `employees/{catalog,models,schemas,service}.py`, `providers/{__init__,base,mock}.py`, `agents/prompts.py`, `context/{builder,memory_context}.py`, `clients/memory.py`, `conversations/{models,schemas,service}.py`, `api/{deps,employees,conversations}.py`, `migrations/*`, `contracts/openapi-v1.json`, `tests/{unit,contract,integration}/*`, `tests/test_api.py`, `pyproject.toml`, `uv.lock`, `Dockerfile`, `compose.yaml`, `.env.example`, 패키지 `__init__.py` 설명
  - frontier-analytics: `config.py`, `db.py`, `errors.py`, `observability.py`, `export_openapi.py`, `main.py`, `storage/{base,models,market_data}.py`, `instruments/{models,schemas,service}.py`, `normalization/bars.py`, `data_quality/bars.py`, `providers/{base,fixture,registry}.py`, `collectors/{models,batch}.py`, `api/{schemas,instruments,ingestion}.py`, `migrations/*`, `contracts/openapi-v1.json`, `tests/*`, `pyproject.toml`, `uv.lock`, `Dockerfile`, `compose.yaml`, `.env.example`
  - frontier-memory: `observability.py`(신규), `main.py`, `pyproject.toml`·`uv.lock`(prometheus-client), `contracts/openapi-v1.json` 재생성, `tests/test_api.py`
  - 최상위: `compose.yaml`(core-migrate, analytics-migrate), `compose.prod.yaml`(합성 공급자 off), `docs/*`
- 실행한 명령과 결과 (Windows, 임시 venv, DB 없음):
  - `pytest -q`: core **19 passed, 4 skipped** / analytics **20 passed, 5 skipped** / memory **22 passed, 7 skipped** (skip = 통합 테스트)
  - `ruff check src tests migrations`: 세 앱 모두 통과
  - `alembic upgrade head --sql`: core(직원 시드 INSERT 포함)·analytics 정상
  - `uv lock`: 세 앱 해석 성공
  - `docker compose config --quiet`: 통합 local/prod, 앱 단독 3종(test 프로필 포함) OK
  - 한국어 헤더 누락 검사: 없음
- 미실행/실패와 사유: Docker·DB·서비스 간 검증 → 데몬 미실행 (T1~T13).
- 결정: 일봉은 Postgres 저장(대용량 분봉·틱만 Parquet), 로그는 표준 logging JSON 포맷터(structlog 미도입), 금액 JSON은 문자열, instrument_id 형식 `<MIC>:<코드>` (DECISIONS 참조).
- 남은 일 / 다음 세션에게: NEXT_TASK(1-F 업무 큐). Mac이면 테스트 대기 목록 먼저.

### 2026-12-22 — Claude Code (Windows) — 기술 스택 확정, 한국어 주석·구조 문서, memory 기억 API v1
- 목표: 기술 스택 확정, 파일별 한국어 역할 주석과 구조 문서, 기능 개발 우선 운영 방식 반영, memory Phase 1-A~C 구현.
- 변경 파일:
  - 최상위: `docs/TECH_STACK.md`(신규), `docs/PROJECT_STRUCTURE.md`(신규), `docs/PROGRESS.md`, `NEXT_TASK.md`, `HANDOFF.md`, `DECISIONS.md`, `ROADMAP.md`, `AGENTS.md`(코드·문서 규칙), `README.md`, `compose.yaml`(memory-migrate), `.gitignore`
  - 전 저장소: 모든 소스·설정 파일에 한국어 역할 주석, 앱 AGENTS.md 규칙 추가, `.gitignore`(.ruff_cache)
  - frontier-memory: `config.py`, `db.py`, `export_openapi.py`, `api/memories.py`, `memories/{models,schemas,service}.py`, `indexing/tokenizer.py`, `embeddings/__init__.py`, `retrieval/hybrid.py`, `main.py`, `migrations/{env.py,script.py.mako,versions/0001_memories.py}`, `contracts/openapi-v1.json`, `tests/{unit,integration,contract}/*`, `pyproject.toml`, `uv.lock`, `Dockerfile`, `compose.yaml`, `.env.example`, 앱 문서
- 실행한 명령과 결과 (Windows, 임시 venv):
  - `python -m pytest -q` (frontier-memory) → **21 passed, 7 skipped**(통합 테스트, DB 없음)
  - `ruff check src tests migrations` → All checks passed
  - `alembic upgrade head --sql` → 테이블 2개, 인덱스·확장 SQL 정상 생성
  - `uv lock` (uv 0.7.8) → 34 packages 해석
  - `docker compose ... config --quiet` (통합 local/prod, memory 단독) → OK
  - core·analytics: 주석 추가 후 기존 테스트 영향 없음(코드 변경 없음)
- 미실행/실패와 사유: Docker 기동·통합 테스트·ARM64 빌드 → Docker 데몬 미실행, Mac 검증 예정 (T1~T8).
- 결정: kiwipiepy 보류(ARM64 휠 없음) → bigram, alembic 설정 pyproject 이동 (DECISIONS 참조).
- 남은 일 / 다음 세션에게: NEXT_TASK(1-E core). Mac 세션이면 §3 테스트 대기 목록부터 처리.

### 2026-12-22 — Claude Code (Windows) — 프로젝트 분석 및 인수인계 체계 정비
- 목표: 프로젝트 전체 분석, 작업 계획 수립, 교대 개발용 진행 문서 정비.
- 변경 파일: `docs/{PROGRESS,ROADMAP,NEXT_TASK,HANDOFF,DECISIONS}.md`, `README.md`, `AGENTS.md`, `.gitignore`, `.gitattributes`(4개 저장소), 앱 `PROGRESS.md`/`HANDOFF.md`. 코드 변경 없음.
- 실행한 명령과 결과: 앱별 pytest 각 2 passed, Compose 설정 5종 파싱 OK, `docker info` 실패(데몬 미실행), `.sh` LF 확인.
- 미실행/실패와 사유: Docker 검증 → 데몬 미실행.
