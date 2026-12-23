# PROGRESS — 진행 현황 및 세션 인수인계 로그

> Codex와 Claude Code가 **세션 연속성 없이** 교대로, Mac과 Windows를 오가며 작업한다. 이 파일만 읽어도 "지금 어디까지 왔고, 누가 무엇을 하고 있으며, 다음에 무엇을 할지" 알 수 있어야 한다.
> 기록과 코드가 다르면 **코드와 테스트가 우선**이며, 차이를 발견한 세션이 이 파일에 기록한다.
> 운영 방식: **기능 개발 우선, 테스트는 주로 Mac에서 일괄 진행**. 실행하지 못한 테스트는 §3 테스트 대기 목록에 등록한다.

---

## 0. 작업 잠금 (세션 시작 시 가장 먼저 확인)

| 항목 | 값 |
|---|---|
| 상태 | `IN_PROGRESS` |
| 작업자 | Claude Code |
| 머신 | Mac |
| 시작 시각 (KST) | 2026-12-24 05:20 |
| 작업 범위 (저장소/파일) | 운영 공시 수집·연구 재실행, `frontier-memory` 문서 검색 개선(미커밋), `docs/` |

규칙
- 작업 시작 시 상태를 `IN_PROGRESS`로 바꾸고 작업자(`Claude Code` / `Codex`), 머신(`Mac` / `Windows`), 시각, 범위를 적는다. 종료 시 `IDLE`로 되돌린다.
- 이미 `IN_PROGRESS`인데 오래됐다면(세션이 중간에 끊긴 경우) 세션 로그와 `git status`/`git diff`로 남은 변경을 파악한 뒤 이어받고, 이어받은 사실을 로그에 남긴다.
- 같은 저장소/파일을 두 도구가 동시에 수정하지 않는다.

---

## 1. 현재 스냅샷 (매 세션 종료 시 갱신)

- **현재 단계**: Phase 2 국내·미국 공시·재무 적재, Phase 3 CSV 일봉 적재와 AI 포함 재생 비교(가격·거래량·공시 이벤트), Phase 5 Mac 개발·운영 분리를 마쳤다. 실제 시세 검증과 실제 AI가 남아 있다. 서버 이전은 계획에서 뺐다.
- **마지막 갱신**: 2026-12-24, Claude Code (Mac)
- **한 줄 요약**: 국내 전 종목 일봉 수집, 조건별 모의 매매 연구, 기억 후보 등록을 구현했다. 실제 일봉 5,523,371건(2020-01-02~2026-12-22)을 운영 DB에 받았다. 가격 조건만으로 첫 연구를 마쳤고, 전 종목 공시 수집과 공시를 포함한 연구가 남았다. 운영은 `frontier-stock-prod`, 개발은 `frontier-stock-dev`다.
- **다음 작업**: `docs/NEXT_TASK.md`의 최우선 항목(전 종목 자료와 기억 쌓기).
- **이어받을 때**: `docs/HANDOFF.md` 먼저 읽기
- **Docker가 있으면 할 일**: §3에 남은 항목
- **사용자 할 일**: `docs/USER_ACTIONS.md`

### 전체 진행률 (대략적 추정, 매 세션 갱신)

**전체: 구현 기준 약 71% / 검증 기준 약 62%** (2026-12-24)

- 단계 비중은 작업량 추정치다(실측 아님). 구현 = 코드 작성 완료(검증 대기 포함), 검증 = Docker/DB에서 실제 확인 완료.
- 진행률 = Σ(단계 비중 × 단계 내 완료율). 단계 내 완료율은 ROADMAP 작업 단위 기준으로 어림한다.

| 단계 | 비중 | 구현 | 검증 | 비고 |
|---|---|---|---|---|
| 0 통합 환경·기반 | 5% | 95% | 94% | Git·내부 인증 완료, Mac에서 빈 볼륨 첫 기동·DB 격리와 앱 ARM64 빌드 확인 |
| 1 MEMORY·CORE 기본 | 15% | 98% | 85% | 1-A~G, 문서·지식 그래프·기억 통합·ONNX 자동 선택. 한국어 문서 평가·재임베딩·ARM64 추론 확인 |
| 2 ANALYTICS 수집 | 15% | 94% | 78% | 국내 전 종목 실제 일봉(2020년 이후) 수집·점검, 전 종목 공시 수집 중, 실제 SEC·OpenDART 38종목 재무. 거래소 가격 대조·KIS 시세·경제지표·배당 자동 수집·장중 시세 남음 |
| 3 전략 연구·PAPER/REPLAY | 15% | 99% | 91% | 실제 전 종목 일봉으로 조건별 모의 매매 연구 1회(가격 조건만). 백테스트·워크포워드·공시 전략, 규칙 전략 비교, AI 포함 재생 비교와 CSV 일봉 적재 확인. 실제 시세·배당·손실 한도(U6) 남음 |
| 4 AI 연동·학습·Telegram | 15% | 56% | 46% | AI 답변의 판단 제안 변환·사후 평가·복기·교훈 재확인(mock AI로 확인), 학습 루프, 기억(시점별 상태)·문서·관계·시장 자료 컨텍스트, 회의, 정책. 실제 공급자·Telegram 남음 |
| 5 통합 운영·이전 | 10% | 35% | 30% | DB 백업·복원, 새 서버용 빈 DB 복원 예행연습, Restic 로컬 보관, 토큰 교체. 원격 백업·실서버 이전 남음 |
| 6 WEB·모니터링 | 10% | 37% | 30% | 지표·경고 규칙·Grafana 대시보드, CEO 조회 화면(가짜 데이터로 브라우저 확인). 통합 실행 화면·알림 전송 남음 |
| 7 EXECUTION mock/shadow | 10% | 71% | 68% | 위험 검증(거래량·총손실·호가 단위 포함)·부분 체결과 당일 만료·중복 차단·장애 복구·계좌 대조와 core 판단 연동을 시뮬레이션 증권사로 확인. 증권사 모의 API, 실제 계좌 읽기(SHADOW) 남음 |
| 8 제한적 LIVE | 5% | 0% | 0% | 사용자 승인 전 착수 불가 |

| 서비스 | 대략 진행 | 상태 |
|---|---|---|
| frontier-stock (운영) | 64% | 통합 Compose, 새 서버용 덤프 복원, Restic, 신규 DB 준비 검사·토큰 교체 |
| frontier-memory | 71% | 기억·문서·지식 그래프·기억 통합, ONNX 한국어 검색 및 실제 OpenDART 참고 문서 첨부 |
| frontier-core | 74% | 직원·업무·이벤트·판단·학습·정책·시장 자료와 가치평가 첨부·CEO 로그인. Telegram·실제 AI 미구현 |
| frontier-analytics | 92% | 국내·미국 데이터 수집, CSV 일봉, 가격 조정·가치평가, 백테스트, 공시 전략과 규칙 전략 자체 모의 비교 |
| frontier-web | 45% | CEO 조회 화면 6개. 가짜 데이터로 넓은 화면·휴대폰 폭·로그인·로그아웃 확인 |
| frontier-execution | 65% | 모의 전용. 주문 의도·위험 정책·시뮬레이션 증권사·대조·긴급 정지·감사 기록, core 판단 연동과 결과 이벤트 |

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
| analytics: OpenDART 과거 날짜 구간과 공시 반응 전략 | Mac Docker DB에서 합성 시세 매매와 실제 OpenDART 두 종목의 원공시·정정·공개일 확인. 실제 일봉 매매 T48 대기 |
| analytics: 한국투자증권 일봉·종목 마스터, OpenDART 공시, RSS 어댑터와 연결 점검 명령 | OpenDART 실제 읽기 점검 통과. KIS 종목 마스터 실제 파일 확인, 일봉은 키 대기 |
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
| core·analytics: worker 강제 종료 복구·임대 소유권 | 격리 Compose에서 SIGKILL 후 재실행·최종 실패 확인, 회귀 테스트 추가 |
| analytics: 거래소 달력(XKRX·XNYS) — 일정 휴장일 제외, 누락 거래일 경고 | Docker 테스트 DB 통합 테스트 확인. 실제 KIS 일봉으로는 T37에서 확인 |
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
- [x] 뉴스·공시 수집, 중복 제거 — 2026-12-23 실제 공시 중요 업무 3건 및 중복 수집 0건 확인(T36)
- [x] 정기 수집 작업 (analytics 일정 → 작업 큐) — 통합 확인 2026-12-22

### Phase 3 — 전략 연구 및 PAPER/REPLAY
- [x] 시점 기준 Market Context — 통합 확인 2026-12-22
- [x] 단일 종목 일봉 백테스트 + 벤치마크 — 통합 확인 2026-12-22
- [x] 모의 계좌·주문 — 통합 확인 2026-12-22
- [x] 워크포워드·미사용 구간 검증 — 통합 확인 2026-12-22
- [x] replay: 과거 이벤트 재생 → core 가상 시각 업무 — 통합 확인 2026-12-22
- [x] 다종목 백테스트·전략별 다계좌 비교·성과 지표 — 통합 확인 2026-12-22
- [x] 공시 반응 전략과 OpenDART 과거 날짜 구간 수집 — 2026-12-23 합성 시세 모의매매와 실제 공시 수집 확인. 실제 일봉 매매는 T48
- [x] 모의 계좌의 시장 ETF 비교 — Mac Docker analytics 테스트 DB 확인 2026-12-22
- [x] 시점 기준 유통 주식 수와 가치평가, 현금배당 — Mac Docker 통합 테스트 확인 2026-12-22
- [x] 장기 작업 큐 (`POST /api/v1/jobs` 202 + worker) — 강제 종료 복구 확인 2026-12-23

### Phase 4 — AI 연동 및 학습
- [x] 투자 판단 흐름 (제안 → 독립 검토 → paper 실행) — 통합 확인 2026-12-22
- [x] 업무 결과 → 기억 후보 (core memory_outbox) — 통합 확인 2026-12-22
- [x] 후보 검증 업무·승인/거절 — general 후보 승인까지 통합 확인 2026-12-23
- [x] 제한된 직원 회의, CEO 승인 정책(버전·risk.paper 한도) — 통합 확인 2026-12-22
- [ ] 실제 AI 공급자 (사용자 승인 U4), Telegram (U5)

---

## 3. 테스트 대기 목록 (통과한 항목은 삭제됨. Docker가 있는 PC에서 실행 → 결과를 세션 로그에 기록하고 항목 삭제)

공통 준비 (Mac, 최상위 디렉터리): Docker Desktop 실행, uv 설치(`brew install uv` / `winget install astral-sh.uv`). Windows도 Docker가 켜져 있으면 실행할 수 있다(명령은 Git Bash 기준).
통합 테스트 DB는 각 앱 단독 compose의 `test` 프로필(`docker compose --profile test up -d --wait test-db`, 끝나면 `stop test-db`).

| ID | 대상 | 실행 명령 | 기대 결과 |
|---|---|---|---|
| T34 | 판단 평가 | 7일 이상 지난 판단이 있는 DB에서 `POST :8001/api/v1/evaluations/run` → `GET /summary?include_synthetic=true` | 평가 기록 생성, worker 로그에 1시간마다 실행. 합성 데이터는 기본 집계에서 제외 |
| T35 | KIS 키 점검 (OpenDART는 실제 연결 확인) | `.env`에 KIS 키 입력 후 `frontier-analytics`에서 `PYTHONPATH=src uv run --locked python -m frontier_analytics.check_providers --env-file ../.env --provider kis` | kis `[정상]`, 키 값은 출력되지 않음. 삼성전자 최근 일봉을 증권사 화면과 대조 |
| T37 | 실제 일봉 이력 | `ingest_daily_bars`(provider=kis)로 1년치 수집 → `GET /ingestion/runs/{id}` | `issues`에 `missing_sessions` 경고 없음(130일 단위 분할 확인). 있으면 거래정지·임시 휴장인지 대조. 거래정지일은 rows_rejected로 기록 |
| T38 | 실제 액면분할 | KIS로 분할 이력이 있는 종목을 분할일 전후로 수집(예: 삼성전자 2018-05-04 전후, `ingest_daily_bars` 2018-04-01~2018-06-30) → `GET /instruments/{id}/context?as_of=2018-05-31T00:00:00Z` | price_adjustments에 2018-05-04, ratio 0.02. 그날 price_jump 이벤트 없음 |
| T40 | KIS 미국 실제 일봉 (SEC 공시 시각은 확인함) | 키로 T35 연결 점검 → 미국 전략 계좌 등록 후 일일 작업 | Apple·SPY 저장, 마지막 거래일이 미국 시장과 일치 |
| T41 | 실제 OpenDART 재무와 시세 결합 | 삼성전자·SK하이닉스의 재무와 주식 수 값은 확인했다. KIS 일봉을 수집한 뒤 Market Context 조회 | 복수 종류 회사는 보통주 시가총액만 반환하고 보통주 단일 회사는 전체 시가총액을 반환 |
| T42 | 실제 경제지표 (합성 데이터와 업무 첨부는 확인함) | `ingest_macro`(ecos, fred) → `GET /macro` → CEO 업무로 "XKRX:005930 분석" 등록 | 값이 한국은행·FRED 화면과 일치. 업무 결과 `result_meta`에 market_status·macro_status ok |
| T43 | CEO 화면 통합 실행 (가짜 데이터로 6개 화면·휴대폰 폭·로그인·로그아웃은 확인함) | 통합 실행 http://127.0.0.1:8080 에서 `CEO_PASSWORD`로 로그인. 어두운 모드도 확인 | 화면 깨짐·콘솔 오류 없음. 로그인 상태에서 POST 요청은 403 |
| T44 | 실제 배당 자료 | 배당락일·지급일·주당 현금액이 모두 공식 확인된 종목을 선택해 `PUT /api/v1/instruments/{id}/dividends/{ex_date}` → 테스트 백테스트·모의 계좌 실행 | 공시와 지급액·시점이 일치하고, 배당락 전 보유분에 한 번 지급 |
| T45 | 운영 Restic 목적지 | U8 이후 `make backup-archive BACKUP=<검증된 백업>` → 대상 저장소에서 새 디렉터리에 `restic restore --verify` → `make restore-verify` | 세 덤프·역할 파일이 원본과 일치 |
| T46 | 지연 임베딩을 실제 모델로 | ONNX 모델이 있는 통합 환경에서 172쪽 안팎 PDF를 `defer_embedding=true`로 등록 → 채워지는 동안 검색 요청 시간 측정 | 등록은 본문 추출 시간만 걸림, `pending_chunks`가 0이 됨, 검색이 눈에 띄게 느려지지 않음 |
| T47 | 다음 장 시가 체결 전체 흐름 | 통합 환경에서 장 마감 뒤 판단 승인·실행(`submitted`) → 다음 거래일 `daily_pipeline` 실행 → 1시간 안에 `GET /api/v1/decisions/{id}` 확인 | 다음 거래일 시가에 슬리피지를 더한 값으로 체결되고 판단이 `executed`가 됨 |
| T48 | 실제 공시·일봉 연결 전략 | 엑셀세라퓨틱스·지슨의 원공시·정정·공개일 수집은 확인했다. KIS 일봉 또는 사용 권한을 확인한 원주가 CSV를 확보한 뒤 `strategy=capital_raise_pause` 백테스트와 같은 기간 재생 모의 계좌를 검증한다 | 정정은 대기 기간을 연장하지 않음. 수집 범위와 누락 구간 경고 확인, 동일 일봉에서 백테스트·모의 계좌의 신호 일치 |

---

## 4. 알려진 위험 / 미해결 이슈

| # | 내용 | 대응 |
|---|---|---|
| R1 | Windows `core.autocrlf=true`로 `.sh`가 CRLF가 되면 init 스크립트 실패 | `.gitattributes` LF 강제 |
| R2 | init 스크립트는 빈 볼륨 최초 기동 시에만 실행 | 재초기화는 사용자 승인 후 (`down -v` 무단 금지) |
| R4 | alembic.ini를 OS 기본 인코딩으로 읽음 (Windows cp949) | 설정은 `pyproject.toml [tool.alembic]` |
| R5 | kiwipiepy에 Linux ARM64 휠 없음 | 한글 bigram |
| R6 | 모델 파일이 준비되기 전에는 `auto`가 hash를 사용하므로 의미 검색 품질이 낮음 | 준비한 뒤 ONNX 재임베딩·재시작 절차는 memory README 참조 |
| R7 | memory 과거 재현 검색에 나중 기억이 섞임 | 해결(2026-12-23): `point_in_time=true`면 그 시점의 상태로 찾는다. core의 재현 업무가 사용 |
| R8 | CEO 화면은 조회 전용 쿠키를 쓴다. CEO 비밀번호·core 서비스 토큰을 바꾸면 기존 로그인은 무효 | 서비스 토큰 교체·복구 검증 완료. 화면 쓰기 기능 도입 전 추가 인증 설계 |
| R23 | 검증 업무 결과(AI 텍스트)는 자동으로 승인/거절되지 않는다 — 최종 결정은 API 호출(CEO 또는 risk-manager 이름으로) | 실제 AI 도입 후 구조화 출력으로 자동 권고 반영 검토 |
| R25 | 백업 중에도 API 쓰기는 가능 (worker만 정지) → 서비스 간 완전한 일관 스냅샷은 아님 | 서버 이전 시 API도 정지하는 절차 추가 |
| R26 | `/replay/runs`의 이벤트는 한꺼번에 outbox에 들어가므로 core 업무가 대량 생성될 수 있음 (직원별 대기 상한 50에서 거절) | 재생 비교(`/replay-comparisons`)는 하나씩 처리해 해당 없음(2026-12-23). `/replay/runs`는 소량 구간만 실행 |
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
| R32 | 정기 일정은 `calendar`를 지정해야 휴장일을 건너뛴다(core `daily-market-review`는 XKRX 지정됨). 임시 휴장처럼 exchange_calendars에 아직 없는 휴일이나 core가 analytics에 연결하지 못한 때에는 그대로 실행된다 | 라이브러리를 주기적으로 갱신. 달력에 없는 휴장일은 `missing_sessions` 경고로 드러남 |
| R33 | 참고 자료 구역 분리는 지시 주입 위험을 줄일 뿐 막지 못함 | AI 직원에게 주문 권한을 주지 않는 원칙 유지 |
| R34 | OpenDART 공식 약관·활용 안내를 확인했고 공개 제목·링크·주요 재무 값만 로컬 검색용으로 저장한다. 공급자별 재배포·실전 매매 이용과 KIS 호출 한도는 미확인 | 도입 범위를 넓히기 전에 이용 조건 확인. [OpenDART 이용약관](https://opendart.fss.or.kr/intro/terms.do) |
| R35 | 가격 조정은 KIS 수정주가 종가로 역산한 값이라 반올림 오차 이내의 작은 조정은 놓칠 수 있음. 공급자가 나중에 정정한 조정을 지우지는 않음 | T38로 실제 분할 검증 |
| R36 | KIS 토큰을 프로세스별로 보관(API·worker 각각 발급)해 재시작을 반복하면 발급 제한에 걸릴 수 있음 | 작업 재시도로 회복. 잦으면 공유 보관 방식 검토 |
| R37 | 뉴스의 종목 연결은 제목 속 이름 일치라 세 글자 미만 종목명은 놓치고, 일반 단어와 같은 이름은 잘못 연결될 수 있음 | 실제 기사로 정확도 측정 후 별칭·제외어 추가 |
| R38 | 등록된 현금배당은 백테스트·모의 계좌의 지급 현금에 반영한다. 미수배당·세금·시장 ETF 벤치마크 배당과 같은 날 복수 지급은 미반영 | T44 실자료 확인 후 자동 수집 및 벤치마크 총수익 범위 정의 |
| R39 | 경고가 Grafana 화면에만 표시되고 전송되지 않음 | Telegram(U5) 연동 후 알림 전송 |
| R40 | SEC 제출 목록 UTC 시각과 공시 페이지 미국 동부 시각은 일치했다. 실제 공개 시각은 접수 후 약 3분으로 추정 | 관측 시각보다 늦게 기록하지 않는다. 기존에 저장한 공시는 재작성하지 않는다 |
| R41 | KIS의 "아멕스" ETF를 모두 ARCX로 표기해 실제 상장 거래소와 다를 수 있음(시세 조회에는 영향 없음). 미국 일봉의 원주가·수정주가 구분과 응답 건수는 공식 예제만 보고 구현 | T40 |
| R42 | 결산기가 12월이 아닌 국내 회사와 일부 계정·주식 수의 자료가 비어 있을 수 있다. SEC 다중 티커의 회사 주식 수는 종목별로 배분하지 않는다. TTM 필수 기간과 양의 분모가 빠지면 비율은 null | OpenDART 실검증 T41 |
| R43 | 경제지표 발표 시각을 주지 않는 ECOS는 일별 다음 날, 월별은 다음 달 11일부터 알 수 있었던 것으로 근사. 과거분은 개정 전 값이 아닐 수 있음 | 과거 재현 해석 시 유의 |
| R44 | analytics 작업이 결과를 커밋한 뒤 완료 기록 전에 죽으면 재실행으로 백테스트 결과가 한 건 더 남을 수 있음 | 작업의 `result.id`가 가리키는 행을 기준으로 삼는다. 필요하면 결과에 작업 ID를 연결 |
| R45 | 문서 등록의 기본 동작은 요청 안에서 임베딩까지 끝낸다. `defer_embedding=true`면 바로 응답하지만 임베딩이 끝날 때까지 해당 청크는 키워드로만 검색된다. 실제 ONNX 모델로 대기 청크를 채우는 동안의 검색 지연은 재지 않았다 | 큰 문서는 `defer_embedding=true` 사용, 진행은 `pending_chunks`로 확인 |
| R46 | PDF의 표는 숫자와 항목 이름이 떨어져 추출돼 수치 질의에는 부정확할 수 있음 | 수치는 analytics의 구조화 자료를 사용 |
| R47 | execution의 손실 한도는 당일 실현손익(비용 포함)만 센다. 보유 종목의 평가손실, 유동성, 호가 단위, 조기 폐장은 검증하지 않는다. 시세는 최근 일봉 종가라 장중 급변을 모른다 | 장중 시세와 한도 값(U6)이 정해지면 확장. 실전 전환 전 필수 |
| R48 | execution의 `actor`·`approved_by`는 호출자가 적은 값이라 서비스 토큰이 있으면 정책 등록·긴급 정지 해제가 가능 | 실전 전환 전 CEO 인증 연동 필요 |
| R49 | 긴급 정지는 새 주문과 미전송 주문을 막는다. 이미 증권사에 있는 미체결 주문은 자동 취소하지 않는다 | 주문별 취소 API 사용 |
| R30 | 정책 활성화의 `ceo`는 요청 본문 이름으로만 확인 (서비스 토큰 보유자면 가능) | R8과 함께 CEO 인증 설계 |
| R15 | fixture 휴일은 주말만 (합성 데이터라 거래소 달력을 적용하지 않음) | 필요할 때 반영 |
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

### 2026-12-24 — Claude Code (Mac) — 국내 전 종목 실제 일봉 적재
- **한 일**: 운영에서 `ingest_market_bars` 완료(작업 상태 succeeded, 1,712거래일, 5,523,371건, 거절 0건, 약 44분). 실제 자료에서 어긋난 액면분할 비율 계산을 고쳐 배포했다. DBeaver 전용 계정과 스크립트를 삭제했다.
- **검증**: analytics 203(별도 시험 DB), 운영 스크립트 12개 테스트와 ruff 통과.
- **시세 점검(운영 DB 읽기 전용)**: 종목 수가 직전 10거래일 평균보다 3% 넘게 줄어든 날 0일, 0 이하 가격·고가/저가 모순·거래량 0건 모두 0. 권리락·분할을 반영한 뒤 주식의 31% 초과 변동은 443건이며 441건은 마지막 거래 20일 안(정리매매로 추정), 2건은 1년 넘게 멈췄다가 재개된 종목이다.
- **첫 모의 매매 연구(가격 조건만)**: 연구 `6faf2ab4-740f-4e4f-92e3-bee52ab460a9`, 2,831종목, 확인 기간 2024-02-29 이후. 확인 20, 불확실 23, 반박 1, 효과 없음 28, 표본 부족 72. 확인된 20개는 모두 "이후 같은 날 살 수 있었던 종목 평균보다 덜 올랐다"는 피할 조건이고, 사서 이익을 낸 조건은 없다. 조건(급등·급락·거래량 급증·변동성 상위·최근 5일 하위)과 종목 묶음이 겹치므로 독립된 발견 20개가 아니다. 기억 후보로는 아직 등록하지 않았다.
- **진행 중**: 전 종목 공시를 2020-01부터 월별로 운영에 수집(`publish_events=false`). 끝난 구간은 `ingestion_runs`(dataset=news)로 확인한다.
- **미검증**: 거래소 자료와의 가격 직접 대조, 공시 조건을 포함한 연구.
- **커밋하지 않은 작업**: 문서 검색 개선(`frontier-memory`의 `retrieval/query.py`, `evaluation/search_quality.py`, `documents/service.py`). 테스트를 추가해 memory 65 통과·1 건너뜀(별도 시험 DB). 고치기 전 top-3는 연습용 54%, 확인용 33%이고 고친 뒤 점수를 재지 못해 작업 폴더에만 있다.

### 2026-12-23 — Claude Code (Mac) — 국내 전 종목 수집, 모의 매매 연구, 기억 후보 연결
- **한 일**: 금융위원회 공공데이터 공급자와 이어받기 수집(`ingest_market_bars`), 전 종목 조건별 모의 매매 연구(`pattern_study`, 표 `pattern_studies`, analytics 0019), 재확인된 규칙의 공용 기억 후보 등록(core).
- **검증**: analytics 203, core 140 테스트와 ruff 통과. 심어 둔 효과는 찾고 무작위 시장 10개에서는 잘못 확인한 시장이 2개 이하임을 테스트로 고정했다. 1,450일×2,600종목 가짜 일봉(377만 건, DB 1.1GB)에서 연구 12초, 최대 메모리 0.8GB.
- **미검증**: 실제 인증키로 받은 응답과 실제 시세 결과(키 대기). API 주소와 응답 항목은 공식 명세로, 주소의 존재는 잘못된 키 응답(코드 30)으로 확인했다.

### 2026-12-23 — Claude Code (Mac) — 개발·운영 분리, 공시 이벤트, 상시 운영 도구
- **한 일**: 재생 비교 `event_types`에 `disclosure` 추가. `mac_service.py`(잠자기 방지·점검·알림·백업)와 `deploy.sh`(커밋된 코드만 배포) 추가. Compose를 `frontier-stock-prod`/`frontier-stock-dev`로 분리. 서버 이전 전용 옵션·안내와 `infra/nginx` 삭제.
- **검증**: core 139, analytics 194, 운영 스크립트 12개 테스트와 ruff 통과. `replay_e2e.py` 통과(기본 이벤트; 공시 이벤트는 통합 테스트로만 확인). 개발 DB에서 백업→복원 왕복 행 수 일치. 미커밋 상태의 `deploy.sh` 중단 확인. 운영 전환 전후 세 DB의 모든 테이블 행 수 동일(공시 7,776, 재무 453, 업무 71, 문서 2,792). `mac_service.py check` 1회 실행으로 점검·백업·백업 검증 확인.
- **미실행**: LaunchAgent 등록(`make mac-install`)과 재부팅 후 자동 시작, `worker_recovery.py`·`execution_e2e.py`(큐·worker 코드 변경 없음), 실제 시세·AI.
- **남겨 둔 것**: 예전 볼륨 `frontier-stock_pgdata`·`frontier-stock_memory-models`(전환 전 원본), 전환 직전 백업 `backups/20261223T140525Z`.

### 2026-12-23 — Claude Code (Mac) — AI 포함 재생 비교 (지수·정량·AI·정량+AI)
- 이어받음: Codex가 21:58에 "인수인계 정리 및 커밋·푸시"로 잠금을 건 뒤 중단했다. 코드 작업은 끝나 있었고 커밋은 없었다. 시작 시 core 131, analytics 189 통과(기록의 184와 다름, 189가 맞음).
- 한 일(core): `POST/GET /api/v1/replay-comparisons`, `/{id}/cancel`. worker가 단계별로 진행한다. 판단 계좌 연결에 재생 실행 범위를 넣어 다른 재생과 섞이지 않는다. 마이그레이션 0013.
- 한 일(analytics): `POST /api/v1/replay/decision-comparisons`(계좌·이벤트 준비), `GET /paper/accounts/{id}/signals/{종목}`(규칙 신호), 종목 context의 `data_source`. DB 변경 없음.
- 검증: core 138, analytics 193 통과, ruff 통과. `replay_e2e.py`(40초, 이벤트 8건, 도중 core-worker 강제 종료 후 완료), `worker_recovery.py`(52초), `execution_e2e.py`(66초), 운영 스크립트 단위 테스트 8개 통과. 지수 계좌는 합성 공급자에 ETF가 없어 통합 테스트로만 확인했다.
- Mac 로컬 스택에 core 0013을 적용했다. 적용 전후 업무 71건, 공시 7,776건, 재무 453건이 같다.
- 하지 않은 일: 실제 시세·실제 AI로 비교, 커밋·푸시.

### 2026-12-23 — Codex (Mac) — 38종목 자료 확대·자체 모의 비교·CSV 시세
- 데이터: 국내 30종목의 OpenDART 공시 5,528건·재무 360건과 미국 8종목의 SEC 공시 2,248건·재무 93건을 저장했다. 국내 12개는 2026년 완료된 날짜의 공시를 채웠고 18개는 12월 공시 및 3년 범위 주요계정을 추가했다. Memory `shared`는 DART 814건과 SEC 1,978건 합계 2,792건이다. 하나금융지주·JP모건 재무에 대한 한국어 ONNX 검색과 출처 링크를 확인했다.
- 자체 모의: `POST /api/v1/replay/strategy-comparisons`로 같은 자본과 기간에서 규칙 전략을 비교한다. 작업 중단 뒤 계좌를 재사용하며, 같은 시세 출처를 신호·체결·기업행동·평가에 적용한다. CSV 가져오기는 확인한 원주가와 분할 보정 종가를 연구용 출처에 적재한다. 테스트 가격과 시험 계좌는 운영 DB에 적재하지 않았다.
- 수집 개발: OpenDART 대량 주요계정 수집은 `include_share_counts=false`로 회사별 주식 수 호출을 생략한다. `publish_events=false` 저장 전용 옵션과 공시 페이지 조회를 추가했다. 이번 SEC 첫 수집은 기존 기본값으로 분석 이벤트 159건을 발생시켰고 해당 업무는 MockProvider 흐름을 사용한다.
- 검증: Analytics 실제 PostgreSQL에서 `pytest -q` 189개 통과(기존 Starlette 경고 1건). `ruff check .`, OpenAPI v1 내보내기, 운영 스크립트 단위 테스트 8개, `git diff --check` 통과. `python3 infra/tests/replay_e2e.py` 통과(31초, 세 규칙 전략 비교 포함), `python3 infra/tests/worker_recovery.py` 통과(50초). 처음 전체 시험에서 내부 `commit` 옵션에 맞지 않는 테스트 대역을 확인해 기존 일반 전략 동작을 단정하는 테스트로 갱신했다.
- 백업: `backups/20261223T120321Z`를 새 임시 Compose에 실제 복원했고 세 DB의 행 수와 세 API의 `/ready`를 확인했다. 실제 시장 가격을 이용한 매매 성과 검증과 서버 이전은 남았다. 다음 작업은 `docs/NEXT_TASK.md`를 따른다.

### 2026-12-23 — Codex (Mac) — 실자료 적재·자체 모의·DBeaver·덤프 복원
- 범위: KIS 키 없이 사용자가 요청한 OpenDART 검증, 자체 모의투자, 검색용 Memory 적재와 서버 이전용 덤프를 먼저 진행했다. 검증 종목은 삼성전자·SK하이닉스·현대자동차·기아·NAVER·LG에너지솔루션과 유상증자 원공시·정정을 비교할 엑셀세라퓨틱스·지슨이다.
- 실제 자료: `ingest_news`로 2026-09-01~12-23의 공시 378건, `ingest_financials` 2년 범위로 재무 64건(유통 주식 수 41건)을 저장했다. 최근 구간 첫 실행에서 공시 업무 3건, 재실행에서 신규 행·업무 0건. 엑셀세라퓨틱스·지슨의 원공시와 정정이 같은 사건이며 과거 공시는 접수 다음 날 0시부터 공개됨을 확인했다. 삼성전자 2025년 사업보고서와 SK하이닉스 2026년 3분기 재무·유통 주식 수를 각각 OpenDART 공식 단일회사·주식총수 API와 대조했다.
- 메모리: `python3 infra/scripts/seed_dart_memory.py <종목ID...>`로 `shared` 문서 152건(재무 64건과 분류된 공시 88건)을 등록했다. 재실행에서 신규 0건. `multilingual-e5-small` ONNX로 한국어 검색과 과거 `as_of`의 미래 관측 문서 제외를 확인했다. 기업 분석 직원 업무가 문서 3건을 참조했다. 시험용 AI 응답은 dev 경로를 따르며 실전 교훈으로 승격하지 않았다.
- DBeaver: `compose.local.yaml`의 `127.0.0.1:55430`, `setup_dbeaver.sh`의 읽기 계정으로 세 DB 조회와 쓰기 권한 거부를 검사했다. 사용자 요청에 따라 `frontier_memory`와 `frontier_analytics` 서비스 계정으로 실제 접속을 확인했다. 비밀값은 `.env`에 보관한다.
- 이전: `backup.sh --quiescent`, `restore.sh --fresh`와 README 절차 추가. `backups/20261223T113853Z`를 새 임시 서버 Compose에 복원해 세 DB의 체크섬·전 테이블 행 수(공시 378·재무 64·문서 152 포함), `/ready` 200 세 건 및 자료 조회를 확인했다. 같은 대상에 `--fresh`를 다시 실행하면 테이블 유무 확인에서 중단했다. 실제 서버 이전은 아직이다.
- 회귀: `python3 infra/tests/replay_e2e.py` 통과(28초, 합성 시세·가짜 AI로 체결·272일 계좌 비교·복기·교훈 재확인). `python3 infra/tests/execution_e2e.py` 통과(64초, 일반 백업·복원과 행 수 오류 보고 포함). Analytics 테스트 DB로 `.venv/bin/python -m pytest -q` 184개 통과(기존 Starlette 경고 1건), 앱·적재 스크립트 ruff와 운영 단위 테스트 7개, `bash -n`, `git diff --check` 통과.
- 조치: 처음 기동에 쓴 캐시 이미지에 최신 마이그레이션이 빠져 수집이 대기했다. 최신 이미지로 빌드하고 기존 볼륨에 마이그레이션한 뒤 대기 업무가 완료됐다. 실제 공시에 있던 자회사·종속회사 증자는 모회사 주식의 증자 매매 신호에서 제외하도록 수정했다.
- 다음: OpenDART 추가 적재 및 재생 실행 묶음. 정기 일정은 활성화하지 않았고 KIS 일봉과 결합하는 가치평가·모의매매(T41·T48)는 키 발급 이후로 남았다.

### 2026-12-23 — Codex (Mac) — OpenDART 실제 연결 점검
- 사용자 설정: OpenDART 키 입력 완료. KIS는 사용자가 알린 계좌 개설 제한으로 키 발급 대기다.
- 검증: `frontier-analytics`에서 `PYTHONPATH=src .venv/bin/python -m frontier_analytics.check_providers --env-file ../.env --provider opendart` 실행. 샌드박스에서 `ConnectError`로 실패했고 공식 API 통신을 허용해 재실행하자 정상 종료했다. 유가증권·코스닥 공시 1,360건과 삼성전자 재무 보고서 4건(최근 결산 2026-09-30)을 받았으며, 2건에 유통 주식 수가 포함됐다.
- 범위: 읽기 점검과 문서 갱신. DB 저장·원문 대조·공시 업무 생성은 T36·T41·T48의 공시 단계에 남았다. KIS 실제 일봉·시세 기반 모의 계좌 검증은 키 발급 후 진행한다. 이번 세션은 운영 환경 업데이트나 정기 일정 활성화를 요청받지 않았다.

### 2026-12-23 — Codex (Mac) — 공시 반응 전략과 날짜 구간 수집
- 목표: 공시 공개 시점까지의 유상증자 원결정으로 백테스트와 모의 계좌에서 같은 신호를 내고, OpenDART 공시를 과거 날짜 구간으로 채운다.
- 변경: analytics `news_intelligence/{rules,service,strategy_data}.py`, `providers/opendart.py`, 전략·백테스트·모의 계좌·일일 작업·잡 처리기·OpenAPI v1, 단위·통합 회귀 테스트. 기본 5일은 연구 가정이고, 수집을 확인할 수 없는 구간은 경고한다. 세부 규칙은 DECISIONS 참조.
- 시작 상태: 작업 트리가 깨끗했고 Mac `HEAD`, 원격 `main`이 모두 `d299b00`이었다. 인수인계의 이전 Windows 커밋 미푸시 표기는 오래되어 바로잡았다. 샌드박스에서 `git pull --ff-only`는 `.git/FETCH_HEAD` 쓰기가 막혔고, 읽기 전용 `git ls-remote origin refs/heads/main`으로 일치 여부를 확인했다.
- 검증: `frontier-analytics`에서 `docker compose --profile test up -d --wait test-db` 후 전용 URL(`postgresql://test:test@127.0.0.1:55434/test`)을 `ANALYTICS_TEST_DATABASE_URL`로 설정했다. `uv run --locked pytest -q`는 수정 전 175개, 수정 후 **184개 통과**. `ruff check .`, `PYTHONPATH=src .venv/bin/python -m frontier_analytics.export_openapi`, `.venv/bin/alembic upgrade head --sql`, `git diff --check` 통과. pytest의 기존 Starlette `BlockingPortal` 폐기 예고 1건이 남았다. 테스트 뒤 전용 DB를 중지했다.
- 통합 검증: 최상위에서 `python3 infra/tests/replay_e2e.py` **통과(29초)**, `python3 infra/tests/worker_recovery.py` **통과(50초)**. 각각 별도 Compose에서 임시 DB와 시험 자료를 사용했다. 공시 전략의 신호·첫 체결 일치, 정정·미래 공시·자료 누락·페이지 실패는 analytics PostgreSQL 통합 시험으로 확인했다.
- 중간 실패와 조치: 샌드박스의 uv 캐시·PyPI·Docker 접근 제한은 승인된 실행으로 해소했다. 회귀 테스트에서 복합 증자의 특수문자, 수집 API의 기존 HTTP 200, 기존 일봉 전략의 테스트 대역이 제공하는 필드를 확인해 분류·검증 기대값·전략 입력을 바로잡았다.
- 미실행: KIS·OpenDART 실자료(T35~T38, T40~T41, T48) 및 경제지표(T42)는 키 입력 대기다. 운영 스택이나 정기 일정은 건드리지 않았다. 사용자 요청에 따라 코드·문서만 마쳤고 커밋·푸시는 요청받지 않았다.
- 다음: `docs/NEXT_TASK.md`의 재생 실행 묶음. 공급자 키가 준비되면 T35부터 확인한다.

### 2026-12-23 — Claude Code (Windows) — AI 답변의 판단 변환, 복기, 교훈 재확인
- 목표: 사용자 승인 순서(AI 답변 자동 변환 → 결과 공개와 복기 → 교훈 재확인)를 mock AI로 구현.
- 변경: core `tasks/structured.py`, `decisions/{ai,routes,knowledge}.py`, `academy/{retrospective,lesson_checks}.py`(신규), 실행기·worker·mock 공급자·집계·API, 마이그레이션 0012, `compose.yaml`·`.env.example`(`AI_MODEL_CUTOFFS`, `RETROSPECTIVE_HORIZON_DAYS`), `infra/tests/replay_e2e.py`.
- 결과: core 131 passed, analytics 175 passed, web 5 passed·빌드 성공, ruff 통과. `replay_e2e.py`(34초)·`execution_e2e.py`·`worker_recovery.py` 통과. 0012 내림·올림 확인.
- E2E에서 찾아 고친 결함: `RETROSPECTIVE_HORIZON_DAYS`를 환경변수로 주면 core가 시작하지 못했다. 회귀 시험을 추가했다.
- 확인하지 못한 것: 실제 AI의 답변 품질과 형식 준수율(U4). E2E에서 교훈 재확인은 사례 3건까지만 돌렸고, 20건 판정은 통합 시험에서 기준 건수를 줄여 확인했다.
- 이후 사용자와 방향을 정했다: 실제 수집과 규칙 매매를 먼저 하고 AI 결제는 미룬다. USER_ACTIONS·NEXT_TASK·HANDOFF를 이 기준으로 고쳤다(문서만 변경, 시험 재실행 없음).
- 남은 일: NEXT_TASK 1순위(공시 반응 규칙 전략). 사용자 요청으로 앱별로 나눠 커밋했다(푸시는 하지 않음).

### 2026-12-23 — Claude Code (Windows) — 과거 재생 판단의 모의 체결, 비교에 AI 사용량 추가
- 한 일(analytics): `replay_start`로 만드는 과거 재생 전용 모의 계좌. 가상 시계(`replay_clock`)가 앞으로만 움직이며 평일 20시(한국 시간)마다 대기 주문 체결 → 전략 실행 → 평가액 기록을 한다. `POST /api/v1/paper/accounts/{id}/advance`로 옮기고(한 번에 400일까지), 주문이 오면 그 시각까지 자동으로 옮긴다. 이미 지나간 장의 주문은 409로 거절한다. 일반 계좌와 목록·비교·정기 작업에서 분리된다. 마이그레이션 0018.
- 한 일(core): replay 업무(`task_id`)에서 낸 판단은 가상 시각(`as_of`)의 시장 자료로 만들고, 가상 시각 + AI 업무 처리 시간으로 주문한다. 사후 평가는 가상 시각부터 세고, 집계는 `replay=true`로 따로 본다. execution 계좌에는 낼 수 없다. 마이그레이션 0011.
- 한 일(core): `GET /api/v1/market/paper-comparison` — analytics 비교 결과에 계좌별 `ai_usage`(판단 수, 업무 수, 토큰)를 붙인다. 화면의 재생 판단에는 "과거 재생"과 가상 시각을 표시한다.
- 테스트(Windows, 테스트 DB 연결): core 117 passed(통합 40은 DB 두 개로 나눠 실행), analytics 175 passed, web 5 passed와 빌드 성공, ruff 통과. 0011·0018 올리기·내리기 확인(0018은 재생 계좌가 있으면 내리기를 거부함).
- 컨테이너 확인: 새 `infra/tests/replay_e2e.py`(32초)로 재생 이벤트 8건 → 업무 → 판단·검토 → 주문 → 체결(그날 시가 + 슬리피지) → 비교 → 사후 평가를 확인했다. `execution_e2e.py`(104초), `worker_recovery.py`(75초)도 다시 통과.
- 측정: 전략 계좌의 시계를 약 1년 옮기는 데 9.7초(종목 1개, 이 PC). core의 호출 제한 시간(5초)보다 길 수 있으므로 긴 구간은 먼저 `advance`로 나눠 옮긴다.
- 한계: 재생 판단도 사람이나 API가 제안·승인해야 한다(AI 응답을 자동으로 판단으로 바꾸지 않는다). 나중에 등록한 과거 배당은 재생에 반영되지 않는다. AI 모델이 이미 아는 과거 사실을 쓰는 문제는 막지 못한다. 토큰은 금액으로 바꾸지 않았고, 판단으로 이어지지 않은 업무·대화·회의의 토큰은 빠진다.

### 2026-12-23 — Claude Code (Windows) — 판단 지연 반영(다음 장 시가 체결), 비교 그룹 평가
- 한 일(analytics): 모의 주문에 `fill_timing=next_open`을 추가했다. `pending`으로 접수하고, 접수 뒤 처음 열린 장의 일봉이 수집되면 그 시가로 체결한다. 매도를 먼저 처리하고, 시가가 올라 현금이 모자라면 살 수 있는 만큼만 산다. 주문과 시가 사이에 분할이 있거나 14일 안에 일봉이 없으면 거절한다. 전략 계좌도 이 방식을 쓴다. 수동 API 주문의 기본값은 기존 `last_close`다.
- 한 일(analytics): `GET /api/v1/paper/comparison` — 계좌의 `comparison_group`(quant, ai, quant_ai, ai_memory, ai_team)과 시장 지수를 모든 계좌에 기록이 있는 날짜로만 비교한다(수익률, 최대 하락률, 시장 초과, 거래 비용, 주문 당시 가격보다 불리하게 체결된 비율). 마이그레이션 0017.
- 한 일(core): 모의 주문이 대기 중이면 판단을 `submitted`로 두고 worker가 1시간마다(판단 평가 주기와 같음) 같은 키로 결과를 확인한다. 조회 장애는 주문 실패로 기록하지 않는다. AI 업무 시작부터 주문까지 걸린 시간(`order_delay_seconds`)을 남긴다.
- 고친 것(analytics): 성과 계산에서 분할과 체결의 순서를 처리 시각이 아니라 거래일로 정한다(정기 작업에서 순서가 뒤바뀔 수 있었다). 전략 실행의 평가액도 실행 기준 시각의 가격만 쓴다.
- 테스트(Windows, 테스트 DB 연결): core 116 passed(통합 39는 DB 두 개로 나눠 실행), analytics 173 passed, web 5 passed와 빌드 성공, ruff 통과. 0017은 대기 주문이 있는 상태에서 올리기·내리기 확인. `worker_recovery.py`는 테스트 여러 개와 동시에 돌렸을 때 "core 업무 종료" 시간 초과로 한 번 실패했고, 단독 재실행은 통과했다(75초). Docker가 부하로 멈칫한 것으로 추정한다(확정하지 않음).
- 확인하지 않은 것: 실제 일봉으로 하루를 넘기는 전체 흐름(접수 → 다음 날 수집 → 체결 → 판단 반영)은 컨테이너에서 확인하지 않았다(T47). execution은 이번에 바꾸지 않아 다시 돌리지 않았다.
- 한계: 개장이 늦춰지는 날(수능일 등)은 구분하지 않는다. replay 업무의 판단을 과거 시점 모의 주문으로 연결하는 기능은 없다. AI 호출 비용은 비교에 들어 있지 않다. execution의 시뮬레이션 증권사는 여전히 최근 가격으로 바로 체결한다.

### 2026-12-23 — Claude Code (Windows) — 부분 체결 시뮬레이션, 국내 주식 호가 단위
- 한 일(execution): 시뮬레이션 증권사가 계좌·종목별로 하루 평균 거래량의 10%(`SIM_MAX_VOLUME_RATIO`)까지만 체결한다. 나머지는 대기하다가 거래소 현지 날짜가 바뀌면 만료되고 주문은 `cancelled`(체결 수량 유지)로 끝난다. 마이그레이션 0004.
- 한 일(execution): 국내 주식 지정가가 호가 단위에 맞지 않으면 `invalid_tick`으로 거절한다. ETF·미국 종목과 종류를 모르는 종목에는 적용하지 않는다.
- 한 일(analytics): 모의 계좌도 기준 일봉 거래량의 10%까지만 체결하고 나머지는 취소한다(`partially_filled`, `filled_quantity`, 마이그레이션 0016). 배당·분할·성과 계산은 체결 수량을 쓴다. 백테스트는 못 채운 수량을 다음 날 이어서 체결하고 `volume_limited_orders`를 기록한다. `costs.max_volume_ratio=null`이면 제한하지 않는다. Market Context에 `asset_type` 추가.
- 한 일(core·web): 일부만 체결된 모의 계좌 주문을 실패가 아니라 실행된 판단으로 기록하고 체결 수량을 남긴다. 화면은 체결/주문 수량을 표시한다.
- 테스트(Windows, 테스트 DB 연결): core 115 passed, analytics 168 passed, execution 71 passed, web 5 passed와 빌드 성공, ruff 통과. 0016은 기존 데이터가 있는 상태에서 올리기·내리기 확인. `execution_e2e.py`(124초, 호가 단위 포함), `worker_recovery.py`(76초) 통과.
- 확인하지 않은 것: 부분 체결은 통합 테스트로만 확인했고 컨테이너 E2E에는 없다. 10% 가정의 타당성, ETF·ETN 호가 단위, 호가 단위 표의 현행 여부(정부 법령 안내 페이지 기준이며 거래소 규정 원문은 확인하지 못함).
- 주의: 백테스트 기본값이 바뀌어, 거래가 적은 종목은 이전에 저장한 결과와 수치가 다를 수 있다(저장된 `costs`에 `max_volume_ratio`가 없으면 이전 방식).

### 2026-12-23 — Claude Code (Windows) — 시장 상태·스크리닝, 시점별 기억, 선택 위험 한도
- 방침: 사용자 지시로 모니터링·화면 작업은 보류하고 기능 개발을 먼저 한다.
- 한 일(memory): 기억 검색에 `point_in_time` 추가. `as_of` 당시 등록돼 있던 기억을 그때의 상태로 찾는다(R7 해결). 기본값은 기존과 같다.
- 한 일(analytics): `GET /api/v1/market-regime`(국내·미국 시장 ETF 기준 상승/하락/횡보/고변동성), `GET /api/v1/screener`(유동성·품질 제외 건수 포함), 단일 백테스트 지표 `by_regime`, Market Context 지표 `avg_volume_20`.
- 한 일(core): 재현 업무의 기억 검색에 `point_in_time` 사용. CIO·시장 분석가 업무에 시장 상태를, "스크리닝"이라고 적힌 업무에 종목 후보를 붙인다.
- 한 일(execution): 위험 정책의 선택 한도 `max_volume_ratio`(매수 수량/20일 평균 거래량), `max_total_loss`(평가손실 포함 총손실). 비우면 적용하지 않으며 값은 넣지 않았다. 마이그레이션 0003.
- 테스트(Windows, 테스트 DB 연결): core 114 passed, analytics 165 passed, memory 56 passed·1 skipped(실제 ONNX 모델), execution 55 passed, ruff 통과. `execution_e2e.py`(114초)와 `worker_recovery.py`(77초) 통과(동시 실행).
- 성능: 스크리닝 2,500종목×250일에서 약 2초(이 PC). core는 이 호출만 30초까지 기다린다.
- 확인하지 않은 것: 실제 시세로 계산한 시장 상태·스크리닝(KIS 키 필요), 규칙 기준값의 타당성, ARM 서버 속도.

### 2026-12-23 — Claude Code (Windows) — core 판단과 모의 주문 연결, 화면·경고 확인 (T39, T43 일부, T47)
- 한 일(core): 판단 `mode=execution`과 `execution_account_id`, 상태 `submitted`·`shadowed`(마이그레이션 0010). 승인할 때 유효한 위험 정책 버전을 고정해 주문에 싣는다. `POST /api/v1/events`가 execution 이벤트도 받는다. 계좌가 차단되면 리스크 관리자 업무를 만든다. paper 흐름은 그대로다.
- 한 일(execution): 주문이 끝나거나 계좌가 차단되면 이벤트를 만들고 `execution-outbox`가 core에 전달한다(마이그레이션 0002, 계약 `execution-event-v1`).
- 한 일(web): 새 상태 표시. 휴대폰 폭에서 마지막 메뉴가 잘리던 문제와 막힌 링크가 링크처럼 보이던 문제를 고쳤다. 가짜 서버 포트를 `MOCK_PORT`로 바꿀 수 있다.
- 한 일(모의 주문 화면): execution `GET /api/v1/accounts`, core `GET /api/v1/market/execution`(서비스가 꺼져 있으면 `available=false`), web "모의 주문" 화면(계좌·보유·차단 사유·주문·긴급 정지, 조회 전용).
- 테스트: core 111 passed, execution 53 passed, web 5 passed와 빌드 성공, 수정한 Python 앱 ruff 통과. `execution_e2e.py` 통과(99초, core 연동과 core가 멈춘 동안의 결과 이벤트 재전달 포함), infra 단위 테스트 7 passed, `worker_recovery.py` 통과(76초).
- 격리 환경 확인: execution 토큰 교체(core·execution 재시작, 이전 토큰 거부), execution 지표 수집, QueueStalled 경고 발생과 해소. 첫 실행은 확인 스크립트가 경고 라벨을 잘못 읽어 실패했고, 스크립트를 고쳐 다시 실행해 통과했다(경고 규칙은 바꾸지 않음).
- 확인하지 않은 것: 어두운 모드 화면과 모의 주문 화면의 모습(캡처 시간 초과. 모의 주문 화면은 표시 내용·가로 넘침·콘솔 오류만 넓은 폭에서 확인), 실제 core에 연결한 화면.

### 2026-12-23 — Claude Code (Windows) — frontier-execution(모의 전용), 문서 임베딩 지연 등록
- 한 일(execution): 새 서비스와 DB(마이그레이션 0001). 주문 의도 접수, 위험 규칙, 시뮬레이션 증권사, 전송 worker, 계좌 대조·차단, 긴급 정지, 수정 불가 감사 기록. Compose `execution` 프로필로만 켜지므로 기존 스택은 그대로다. bootstrap·토큰 교체·백업·복원·모니터링에 반영했다.
- 한 일(memory): `POST /documents?defer_embedding=true`(202)와 앱 안의 임베딩 보조 스레드, 단건 조회 `pending_chunks`, 마이그레이션 0004. 기본 동작은 그대로다.
- 한 일(운영): 백업·복원의 행 수 집계를 DB당 조회 1번으로 바꿨다. 재시작은 컨테이너가 있는 서비스만 대상으로 한다(하나라도 없으면 전부 안 켜지던 문제).
- 발견해 고친 것: 계좌 대조가 계좌를 잠근 채 증권사 잔고를 조회해, 증권사가 느리면 주문 접수도 멈췄다. 조회를 잠금 밖으로 옮기고 회귀 테스트를 추가했다.
- 테스트: execution 51 passed, memory 55 passed·1 skipped(실제 모델 평가), 운영 스크립트 7 passed, 수정한 두 앱 ruff 통과. `infra/tests/execution_e2e.py` 통과(82초, 강제 종료 복구와 백업·복원 포함). `infra/tests/worker_recovery.py` 통과(77초). 모니터링 설정은 vmagent·vmalert의 dry-run으로 문법만 확인.
- 실행하지 않은 것: core·analytics는 코드 변경이 없어 전체 테스트를 다시 돌리지 않음. 토큰 교체의 실제 실행, Restic 보관, execution ARM64 빌드, 실제 ONNX 모델로 하는 임베딩 채우기.
- 다음: core 판단을 execution 주문 의도로 연결(NEXT_TASK 1순위).

### 2026-12-23 — Claude Code (Windows) — core 휴장일 처리, 실제 PDF·기억 승인 검증 (T25, T27)
- 변경: analytics `GET /api/v1/market-calendar/{calendar}/{day}`(`api/market_calendar.py`), core 일정의 `calendar`(마이그레이션 `0009`, `PATCH /schedules/{id}`)와 실행 시각의 거래일 확인, 두 앱 OpenAPI v1. memory `embeddings/onnx.py`는 묶음 추론을 하나씩으로 변경.
- 테스트(전용 DB): core **99 passed**, analytics **159 passed**, memory **54 passed**(실제 ONNX 모델 포함), 세 앱 ruff 통과. `worker_recovery.py` 재실행 통과(75초).
- 격리 Compose E2E(임시 스크립트, tmpfs DB): 한글날 회차는 업무 0건, 거래일 회차는 1건, analytics를 끄면 경고를 남기고 업무 생성. general 후보는 검증 업무 1건 생성 → risk-manager 승인 200 → verified·상태 이력·검색 반영.
- 실제 PDF: 한국은행 2026년 11월 생산자물가 보도자료(22쪽, 47청크)와 2026년 12월 금융안정보고서(172쪽, 491청크)를 등록했다. "부동산 PF 부실 위험", "자영업자 대출 연체율", "가계부채 증가" 질의에서 관련 부분이 상위 3건에 나왔다. 5개 질의를 눈으로 본 결과이며 품질 평가는 아니다. 실제 스캔 PDF의 거절은 확인하지 않았다. PDF는 저장소에 넣지 않았다.
- 성능: 금융안정보고서 청크 80개에서 묶음 16은 12.8~14.3초, 하나씩은 8.4~8.6초(2스레드, 각 2회), 벡터 코사인 1.0. 전체 172쪽 재측정은 하지 않았다.

### 2026-12-23 — Claude Code (Windows) — 거래소 달력 도입
- 목표: 휴장일에도 정기 작업이 실행되는 문제(R32)를 줄이고, 실제 일봉 수집의 거래일 누락을 자동으로 찾는다.
- 변경 파일(analytics): `instruments/calendar.py`(신규), `jobs/schedules.py`, `api/{schemas,job_schedules}.py`, `collectors/batch.py`, 마이그레이션 `0015`, OpenAPI v1(`calendar` 선택 항목 추가, 기존 요청 호환), `exchange-calendars==4.13.4`, 테스트.
- 결과: 테스트 DB 연결 analytics **158 passed**, core 계약 테스트 4 passed, ruff 통과, `alembic upgrade 0014:0015 --sql` 정상. `python infra/tests/worker_recovery.py`를 새 이미지로 재실행해 통과(74초).
- 측정(amd64 컨테이너, 1회): 이미지 385MB → 718MB(pandas·numpy). worker RSS는 달력을 처음 쓸 때 73 → 125MiB, 첫 호출 1.7초. API는 실제로 쓸 때만 불러온다. ARM64 휠은 uv.lock에서 확인했고 ARM64 이미지는 빌드하지 않았다.
- 휴장일 목록은 라이브러리 값이며 거래소 공지와 대조하지 않았다. 정기 일정은 여전히 하나도 켜져 있지 않다.

### 2026-12-23 — Claude Code (Windows) — worker 강제 종료 복구 검증 (T18, T29)
- 이어받음: 잠금이 Codex `IN_PROGRESS`로 남아 있었다. 커밋 `a2b7b05`에 임대 소유권 코드(core `tasks/service.py`·`worker.py`, analytics `jobs/service.py`)는 있었고 전용 테스트·강제 종료 검증·기록이 없었다. 코드를 검토해 그대로 두고 나머지를 채웠다.
- 변경 파일: core `tests/integration/test_tasks_api.py`(3건), analytics `tests/integration/test_jobs_api.py`(1건), `infra/tests/{worker_recovery.py,compose.recovery.yaml}`(신규), 문서. 앱 코드 변경 없음.
- 결과(전용 테스트 DB 연결): core **96 passed**, analytics **145 passed**, ruff 통과, `python -m unittest discover -s infra/tests` 7건 통과.
- `python infra/tests/worker_recovery.py` 통과(75초, 이미지 빌드 제외). worker가 테이블 잠금을 기다리는 동안 `docker compose kill`로 종료했다. core: 임대(35초) 만료 뒤 재실행 성공·시도 2회·학습 후보 1건, 시도 1회짜리는 failed. analytics: 임대를 20초로 줄여 실행, walk_forward는 재실행 성공·결과 1건, replay는 재실행 없이 failed·발행 0건.
- 확인하지 않은 것: 결과를 DB에 저장한 직후 작업 완료를 기록하기 전에 죽는 경우(R44). memory·frontier-web은 변경이 없어 테스트하지 않았다.
- 환경: 이 PC에는 외부 공급자 키가 없다(내부용 값만 있음). Docker Desktop을 켜자 기존 통합 스택이 자동으로 올라왔다. 이 스택의 analytics DB는 마이그레이션 `0011`인데 bind mount된 코드는 그보다 새 스키마(현재 `0015`)를 기대한다. 데이터를 건드리지 않으려고 그대로 두었으며, 쓰기 전에 README의 Windows `up -d --build` 명령으로 올려야 한다.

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
