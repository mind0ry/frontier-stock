# PROGRESS — 진행 현황 및 세션 인수인계 로그

> Codex와 Claude Code가 **세션 연속성 없이** 교대로, Mac과 Windows를 오가며 작업한다. 이 파일만 읽어도 "지금 어디까지 왔고, 누가 무엇을 하고 있으며, 다음에 무엇을 할지" 알 수 있어야 한다.
> 기록과 코드가 다르면 **코드와 테스트가 우선**이며, 차이를 발견한 세션이 이 파일에 기록한다.
> 운영 방식: **기능 개발 우선, 테스트는 주로 Mac에서 일괄 진행**. 실행하지 못한 테스트는 §3 테스트 대기 목록에 등록한다.

---

## 0. 작업 잠금 (세션 시작 시 가장 먼저 확인)

| 항목 | 값 |
|---|---|
| 상태 | `IDLE` |
| 작업자 | - |
| 머신 | - |
| 시작 시각 (KST) | - |
| 작업 범위 (저장소/파일) | - |

규칙
- 작업 시작 시 상태를 `IN_PROGRESS`로 바꾸고 작업자(`Claude Code` / `Codex`), 머신(`Mac` / `Windows`), 시각, 범위를 적는다. 종료 시 `IDLE`로 되돌린다.
- 이미 `IN_PROGRESS`인데 오래됐다면(세션이 중간에 끊긴 경우) 세션 로그와 `git status`/`git diff`로 남은 변경을 파악한 뒤 이어받고, 이어받은 사실을 로그에 남긴다.
- 같은 저장소/파일을 두 도구가 동시에 수정하지 않는다.

---

## 1. 현재 스냅샷 (매 세션 종료 시 갱신)

- **현재 단계**: Phase 1 거의 완료, Phase 2·3 기반 구현, Phase 4 일부 (Docker 검증은 전부 Mac 테스트 대기)
- **마지막 갱신**: 2026-12-22, Claude Code (Windows)
- **한 줄 요약**: 서비스 간 흐름이 코드로 연결됐다 — analytics 수집 → 이벤트 감지 → outbox → core 이벤트 수신 → 업무 생성 → worker가 직원(MockProvider)으로 실행 / CEO·직원 투자 판단 → 독립 리스크 검토 → analytics 모의 주문. 백테스트·모의 계좌·시점 기준 Market Context·memory ONNX 임베딩 코드까지 **구현됨(검증 대기)**.
- **다음 작업**: `docs/NEXT_TASK.md`
- **Mac에서 할 일**: §3 테스트 대기 목록 (T1~T20)

### 전체 진행률 (대략적 추정, 매 세션 갱신)

**전체: 구현 기준 약 29% / 검증 기준 약 2%** (2026-12-22)

- 단계 비중은 작업량 추정치다(실측 아님). 구현 = 코드 작성 완료(검증 대기 포함), 검증 = Docker/DB에서 실제 확인 완료.
- 진행률 = Σ(단계 비중 × 단계 내 완료율). 단계 내 완료율은 ROADMAP 작업 단위 기준으로 어림한다.

| 단계 | 비중 | 구현 | 검증 | 비고 |
|---|---|---|---|---|
| 0 통합 환경·기반 | 5% | 85% | 20% | Docker 기동 검증·Git·내부 인증 남음 |
| 1 MEMORY·CORE 기본 | 15% | 85% | 0% | 1-A~G 코드 완료(1-D 모델 실검증, 1-G E2E 남음) |
| 2 ANALYTICS 수집 | 15% | 35% | 0% | 파이프라인·이벤트·outbox 완료. 실제 공급자·뉴스/공시 남음 |
| 3 전략 연구·PAPER/REPLAY | 15% | 35% | 0% | 단일 종목 백테스트·모의 계좌·Market Context. replay·워크포워드·다계좌 비교 남음 |
| 4 AI 연동·학습·Telegram | 15% | 10% | 0% | AIProvider·투자 판단 흐름. 실제 공급자·학습 루프·Telegram 남음 |
| 5 통합 운영·이전 | 10% | 0% | 0% | |
| 6 WEB·모니터링 | 10% | 3% | 0% | /metrics만 |
| 7 EXECUTION mock/shadow | 10% | 0% | 0% | core 판단은 paper 전용 |
| 8 제한적 LIVE | 5% | 0% | 0% | 사용자 승인 전 착수 불가 |

| 서비스 | 대략 진행 | 상태 |
|---|---|---|
| frontier-stock (운영) | 35% | 통합 Compose 9개 서비스(API 3, migrate 3, worker 2, postgres). 백업/복원 자동화·모니터링 스택 미구현 |
| frontier-memory | 40% | 기억 API, ONNX 임베딩 코드·다운로드·재임베딩. 문서 파싱·그래프 미구현 |
| frontier-core | 40% | 직원·대화·업무 큐·worker·일정·이벤트 수신·투자 판단. 회의·평가·학습·Telegram·실제 AI 미구현 |
| frontier-analytics | 35% | 수집·품질·이벤트·outbox·Market Context·백테스트·모의투자. 실제 공급자·replay·뉴스 미구현 |

### 기능 상태
| 기능 | 상태 |
|---|---|
| 통합 Compose(9 서비스) / DB 초기화 / 백업 스크립트 / migrate 작업 | 구현됨(검증 대기) |
| 공통: JSON 로그, 요청 ID, `/metrics` | 구현됨(단위 테스트 통과) |
| memory: 기억 후보·조회·상태 전이·하이브리드 검색(as_of) | 구현됨(검증 대기) |
| memory: multilingual-e5-small ONNX 임베딩·다운로드·재임베딩 | 구현됨(모델 실검증 대기, 기본값은 hash) |
| core: 직원 5명, 대화(MockProvider), memory 컨텍스트 | 구현됨(검증 대기) |
| core: 업무 큐(SKIP LOCKED 임대·재시도·취소·깊이·토큰 한도), worker, 정기 일정 | 구현됨(검증 대기) |
| core: 이벤트 수신(중복 제거) → 시장 분석가 업무 | 구현됨(검증 대기) |
| core: 투자 판단 제안 → 독립 리스크 검토 → 모의 주문 실행 | 구현됨(검증 대기) |
| analytics: 종목·일봉 수집·품질·as_of 조회, 공급자 레지스트리, 합성 공급자 | 구현됨(검증 대기) |
| analytics: 이벤트 감지(가격 급변·거래량 급증) → outbox → core 전달 | 구현됨(검증 대기) |
| analytics: 시점 기준 Market Context | 구현됨(검증 대기) |
| analytics: 단일 종목 백테스트(sma_cross v1, buy_and_hold 벤치마크, 비용 반영) | 구현됨(검증 대기) |
| analytics: 모의 계좌·주문(최근 종가 체결, 거절 규칙, 멱등) | 구현됨(검증 대기) |
| 실제 데이터 공급자·실제 AI 공급자·Telegram | 미착수 (사용자 확인·승인 필요) |
| replay(가상 시계)·워크포워드·다계좌 비교·학습 루프·회의 | 미착수 |

### 개발 환경 현황
| 도구 | Windows PC (2026-12-22) | Mac |
|---|---|---|
| Docker | 설치됨, **데몬 미실행** | 미확인 |
| Python | 3.12.10 | 미확인 |
| uv | 미설치 (임시로 venv 안 `uv==0.7.8` 사용) | 미확인 |
| make | 미설치 → README의 Windows 명령 사용 | 기본 제공 |
| git | `core.autocrlf=true` → `.gitattributes`로 LF 강제 | |
| Git 저장소 | **미초기화** (4개 모두). 맥↔윈도우 동기화를 위해 원격 필요 | |

---

## 2. 단계별 체크리스트 (상세 계획은 `docs/ROADMAP.md`)

### Phase 0 — 통합 환경 및 기반
- [x] 저장소 골격, Compose, DB init, 지침·인수인계 문서, LF 강제, 한국어 주석, 구조 문서, 기술 스택
- [x] 세 앱 공통 기반: config·db·Alembic·migrate·uv 잠금·JSON 로그·요청 ID·`/metrics`·계약 파일
- [ ] Docker 실제 기동·DB 격리·영속성·백업 → T1~T5
- [ ] Git 초기화 + 원격 + submodule (사용자 원격 URL 필요)
- [ ] 서비스 간 내부 인증 (R8)

### Phase 1 — MEMORY 및 CORE 기본
- [x] 1-A~C memory 계약·저장소·하이브리드 검색 — 검증 대기 T6, T8
- [x] 1-D 임베딩 코드(ONNX e5-small, 다운로드, 재임베딩) — 모델 실검증 대기 T14
- [x] 1-E core 직원·대화·MockProvider — 검증 대기 T9
- [x] 1-F core 업무 큐·worker·일정 (자체 SKIP LOCKED 큐) — 검증 대기 T9, T15
- [~] 1-G core→memory 연동 코드 완료, E2E 대기 T11

### Phase 2 — ANALYTICS 데이터 수집
- [x] 파이프라인 기반 (종목·정규화·품질·레지스트리·합성 공급자·배치 수집)
- [x] 이벤트 감지 → outbox → core `POST /api/v1/events` → 업무 — 검증 대기 T16
- [ ] 실제 공급자 (국내 1, 미국 1) — 사용자 확인 필요
- [ ] 뉴스·공시 수집, 중복 제거
- [ ] 정기 수집 작업 (analytics 쪽 스케줄)

### Phase 3 — 전략 연구 및 PAPER/REPLAY
- [x] 시점 기준 Market Context — 검증 대기 T12
- [x] 단일 종목 일봉 백테스트 + 벤치마크 — 검증 대기 T12
- [x] 모의 계좌·주문 — 검증 대기 T12, T17
- [ ] replay(가상 시계로 이벤트·판단 재현), 워크포워드·미사용 구간 검증, 다종목·다계좌 비교

### Phase 4 — AI 연동 및 학습
- [x] 투자 판단 흐름 (제안 → 독립 검토 → paper 실행) — 검증 대기 T9, T17
- [ ] 실제 AI 공급자 (사용자 승인), 업무 결과 → 기억 후보 → 검증 승격, Telegram

---

## 3. 테스트 대기 목록 (Mac에서 실행 → 결과를 세션 로그에 기록하고 항목 삭제)

공통 준비 (Mac, 최상위 디렉터리): Docker Desktop 실행, `brew install uv`.
통합 테스트 DB는 각 앱 단독 compose의 `test` 프로필(`docker compose --profile test up -d --wait test-db`, 끝나면 `stop test-db`).

| ID | 대상 | 실행 명령 | 기대 결과 |
|---|---|---|---|
| T1 | 통합 기동 | `make up && make status` | postgres·core·core-worker·analytics·analytics-outbox·memory 실행, `*-migrate` 3개 exit 0 |
| T2 | API 응답 | `for p in 8001 8002 8003; do curl -s localhost:$p/health; curl -s localhost:$p/ready; curl -s localhost:$p/metrics \| head -3; done` | 모두 ok / ready, 지표 출력 |
| T3 | DB 격리 | `docker compose exec postgres psql -U frontier_core -d frontier_memory -c 'select 1'` (3×2 조합, 비밀번호 출력 금지) | 타 서비스 DB 접속 거부. `frontier_memory`에 `vector`, `pg_trgm` |
| T4 | 영속성·백업 | 기억·대화·종목·업무 1건씩 생성 → `make down` → `make up` → 조회 / `make backup` | 데이터 유지, dump 3개 |
| T5 | 마이그레이션 로그 | `docker compose logs memory-migrate core-migrate analytics-migrate` | memory 0001, core 0001~0003, analytics 0001~0002 오류 없음 |
| T6 | memory 테스트 전체 | `cd frontier-memory && docker compose --profile test up -d --wait test-db && MEMORY_TEST_DATABASE_URL=postgresql://test:test@localhost:55432/test uv run pytest` | 31 passed |
| T7 | 이미지 ARM64 빌드 | 각 앱에서 `docker build .` | uv sync 성공 (onnxruntime·tokenizers·numpy ARM64 휠 포함) |
| T8 | 한국어 검색 품질 | 실제 한국어 문장 20~50건 등록 후 검색 (hash와 onnx 각각) | 관찰 기록, 임계값 보정 판단 |
| T9 | core 테스트 전체 | `cd frontier-core && docker compose --profile test up -d --wait test-db && CORE_TEST_DATABASE_URL=postgresql://test:test@localhost:55433/test uv run pytest` | 47 passed |
| T10 | core 비동기 드라이버 | T9 중 이벤트 루프 관련 오류 확인 | 문제 없음 (문제 시 conftest·test_tasks_api `_run` 참고) |
| T11 | core→memory E2E | memory에 `shared` 기억 등록·verify → core 대화 전송 → `usage.memory_status=ok` / memory 중지 후 → `unavailable`, 응답 정상 | 기대대로 |
| T12 | analytics 테스트 전체 | `cd frontier-analytics && docker compose --profile test up -d --wait test-db && ANALYTICS_TEST_DATABASE_URL=postgresql://test:test@localhost:55434/test uv run pytest` | 42 passed |
| T13 | analytics 수집 수동 | 통합 기동 후 fixture 종목·1년 일봉 수집 → 일봉·이벤트·context 조회 | 약 260개 일봉, run succeeded, 응답 시간 기록 |
| T14 | memory ONNX 임베딩 | `docker compose exec memory python -m frontier_memory.embeddings.download` → `EMBEDDING_BACKEND=onnx`로 재기동 → `docker compose exec memory python -m frontier_memory.reembed` → 의미 유사 문장 검색 | 다운로드·로딩 성공(파일 경로 `onnx/model.onnx`가 출처에 없으면 base URL·파일명 수정), 384차원, 메모리 사용량·지연 기록 |
| T15 | core worker 실동작 | 통합 기동 후 `POST :8001/api/v1/tasks` → 수 초 후 `GET` | status succeeded, `[모의 응답]` 결과. `docker compose logs core-worker`에 claimed/finished |
| T16 | 이벤트 E2E | fixture 2년 일봉 수집 → `GET :8002/api/v1/outbox/stats` pending→sent → `GET :8001/api/v1/tasks?employee_id=market-analyst` | 이벤트 수만큼 업무 생성·실행, core 중지 중엔 retry 후 재전달 |
| T17 | 투자 판단 E2E | analytics에 `allow_synthetic=true` 모의 계좌 생성 → core `POST /decisions`(BUY) → risk-manager review → execute | executed, analytics 계좌에 보유 수량 반영 |
| T18 | worker 장애 복구 | 업무 실행 중 `docker compose kill core-worker` → 재기동 | 임대 만료 후 재실행, 최대 시도 초과 시 failed |
| T19 | 백테스트 성능 | fixture 5년 일봉으로 sma_cross 백테스트 | 응답 시간 기록 (수 초 이내 기대) |
| T20 | 운영 오버레이 | `make prod` 후 합성 공급자 수집 시도 | 409 (합성 공급자 비활성) |

---

## 4. 알려진 위험 / 미해결 이슈

| # | 내용 | 대응 |
|---|---|---|
| R1 | Windows `core.autocrlf=true`로 `.sh`가 CRLF가 되면 init 스크립트 실패 | `.gitattributes` LF 강제 |
| R2 | init 스크립트는 빈 볼륨 최초 기동 시에만 실행 | 재초기화는 사용자 승인 후 (`down -v` 무단 금지) |
| R4 | alembic.ini를 OS 기본 인코딩으로 읽음 (Windows cp949) | 설정은 `pyproject.toml [tool.alembic]` |
| R5 | kiwipiepy에 Linux ARM64 휠 없음 | 한글 bigram |
| R6 | HashEmbedder는 의미 품질 없음 | ONNX 모델 검증(T14) 후 기본값 전환 검토 |
| R7 | memory `as_of` 검색의 status는 현재 값 | 시점 상태 조회는 후속 |
| R8 | 서비스 간·CEO 인증 없음 (127.0.0.1 바인딩에만 의존) | 다음 작업 후보 1순위 |
| R9 | Windows 콘솔 한글 깨짐 | `PYTHONIOENCODING=utf-8` |
| R10 | 로컬 오버레이는 src만 bind mount → 마이그레이션 변경 시 재빌드 | `make up`(--build) |
| R11 | core 비동기 엔진이 이벤트 루프에 묶임 | 통합 테스트에서 엔진 캐시 초기화 |
| R12 | 일봉 재수집 값 변경 시 덮어쓰기(이력 없음) | 필요 시 bar_revisions |
| R13 | fixture = 실제 종목명 + 가짜 가격 | source 구분, 조회·context·모의 체결 기본 제외, 운영 비활성 |
| R14 | analytics 수집·백테스트는 API 요청 안에서 동기 실행 | 장기 작업은 비동기 작업으로 전환 (analytics에도 큐 필요) |
| R15 | fixture 휴일은 주말만 | 실제 공급자·거래소 달력 도입 시 반영 |
| R16 | memory 장애 시 core 대화가 재시도로 최대 ~1초 지연 | 측정 후 조정 |
| R17 | 모의 체결은 "최근 일봉 종가 + 슬리피지" (실시간 시세 아님, 장중 가격 변동 미반영) | 실시간 공급자 도입 시 개선. 결과 해석 시 주의 |
| R18 | 모의 주문 멱등 키 경합(동시 같은 키) 시 IntegrityError 가능 | 빈도 낮음, 필요 시 재조회 처리 추가 |
| R19 | 판단 실행이 거절되면 같은 멱등 키 때문에 재실행해도 같은 거절 | 새 판단을 만들어야 함 (의도된 동작, 문서화) |
| R20 | 이벤트 임계값(±8%, 3배)·백테스트 비용(수수료 1.5bp, 슬리피지 5bp, 매도세 18bp)은 초기 가정 | 실제 데이터·증권사 조건 확인 후 조정 |
| R21 | ONNX 모델 출처 경로(Xenova 변환본)·파일명 미확인 | T14에서 확인, 다르면 설정 수정 |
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
