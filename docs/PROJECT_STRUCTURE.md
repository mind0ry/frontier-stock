# 프로젝트 구조 및 파일별 역할

> 파일을 추가·삭제·이동하거나 역할이 바뀌면 **같은 작업에서 이 문서를 갱신**한다 (AGENTS.md 규칙).
> 모든 소스·설정 파일 맨 위에는 한국어 역할 주석이 있다. 예외: JSON(`contracts/*.json`)·`uv.lock` 같은 자동 생성 파일, 주석을 지원하지 않는 형식.
> 상태 표기: **구현** = 동작 코드 있음 / **골격** = 최소 엔드포인트만 / **미구현** = 역할 설명만 있는 빈 패키지.

## 1. 전체 배치

```text
frontier-stock/                 최상위 운영 저장소 (통합 Compose, 인프라, 공통 문서)
├── frontier-core/              AI 직원·업무·판단 서비스 (독립 Git 예정)        — 직원·대화·업무 큐·이벤트 수신·투자 판단 구현
├── frontier-analytics/         금융 데이터·정량 분석·모의투자 서비스 (독립 Git 예정) — 수집·이벤트·outbox·백테스트·모의투자 구현
├── frontier-memory/            RAG·기억 저장/검색 서비스 (독립 Git 예정)         — 기억 API·임베딩(ONNX 코드) 구현
├── frontier-execution/         주문 검증·모의 체결 서비스                    — 시뮬레이션 증권사만 지원
├── infra/                      DB 초기화, 운영 스크립트
├── docs/                       설계·진행·인수인계 문서
└── backups/                    DB 백업 출력 (Git 제외)
```

포트(모두 `127.0.0.1`): 운영 8001(core) 8002(analytics) 8003(memory) 8004(execution, 선택 프로필) 8080(web) 55430(DB), 개발은 18001~18004, 18080, 55431. 컨테이너 내부 API는 모두 8000.

## 2. 최상위 (frontier-stock)

| 파일 | 역할 |
|---|---|
| `AGENTS.md` | Codex/Claude Code 공통 개발 지침 원본 |
| `CLAUDE.md` | Claude Code용 진입 파일. `@AGENTS.md`를 import만 한다 |
| `README.md` | 시작 방법(Mac/Windows), Git 구성 절차, 교대 개발 안내 |
| `Makefile` | 통합 운영 명령 (기동·백업·복원·서비스 토큰 교체) |
| `compose.yaml` | 통합 기본 Compose: postgres, core/analytics/memory API, 각 `*-migrate`, `core-worker`(업무 큐), `analytics-outbox`(이벤트 전달), `analytics-worker`(장기 작업), `memory-models` 볼륨. `execution` 프로필: `execution-db-init`, `execution-migrate`, `execution`, `execution-worker`, `execution-outbox`(결과 이벤트 전달) |
| `compose.monitoring.yaml` | 모니터링 오버레이(선택): VictoriaMetrics, vmalert, node-exporter, Grafana |
| `infra/monitoring/` | 수집 대상(`scrape.yaml`), 경고 규칙(`alerts.yaml`), Grafana 자동 설정·대시보드, 사용법(README) |
| `compose.local.yaml` | 개발 오버레이: 프로젝트 `frontier-stock-dev`, 별도 DB 볼륨·이미지·포트, src bind mount, API `--reload` |
| `compose.prod.yaml` | 운영 오버레이: 프로젝트 `frontier-stock-prod`, 이미지 코드만 실행, 루프백 포트, 로그 크기 제한, 합성 자료 비활성 |
| `.env.example` | DB 비밀번호 키 예시 (실제 `.env`는 bootstrap이 생성) |
| `.gitattributes` / `.gitignore` | LF 강제 / Git 제외 목록 |
| `infra/database/Dockerfile` | pgvector 이미지에 DB 초기화 파일을 담아 통합 Compose에서 빌드 |
| `infra/database/init/01-init.sh` | 빈 볼륨 최초 기동 시 서비스별 DB·계정 생성, PUBLIC 접속 차단, memory DB에 vector 확장 |
| `infra/database/execution-init.sh` | execution DB·계정을 준비하는 1회성 작업. 기존 볼륨에도 여러 번 실행 가능 |
| `infra/scripts/bootstrap.sh` | `.env`가 없으면 무작위 DB 비밀번호 생성 |
| `infra/scripts/backup.sh` | 운영 worker 일시 정지 후 역할·서비스별 DB 덤프와 스키마·행 수·체크섬 manifest 생성 |
| `infra/scripts/deploy.sh` | 커밋된 코드만 빌드 → DB 백업 → 운영 교체와 준비 상태 확인 |
| `infra/scripts/mac_service.py` | Mac 상시 운영: 잠자기 방지, Docker 시작, 5분 점검·알림, 하루 한 번 백업·검증·정리(LaunchAgent) |
| `infra/scripts/archive_backup.sh` | 체크섬과 파일 구성을 확인한 DB 백업을 기존 Restic 저장소에 보관 |
| `infra/scripts/restore.sh` | 백업 체크섬 검증과 운영 DB별 복원·행 수 대조 |
| `infra/scripts/rotate_service_token.py` | Compose 내부 API 토큰 교체, 관련 컨테이너 인증 검증 및 실패 시 복구 |
| `infra/scripts/check_telegram.py` | 최상위 `.env`로 Telegram 봇과 개인 대화 `/start` 발신자 ID 조회 |
| `infra/scripts/replay_market_pick.py` | 전 종목 규칙·기준·하락장 쉬기 계좌를 과거 기간으로 재생해 비교 (재생 계좌만 생성) |
| `infra/scripts/ingest_all_financials.py` | 국내 상장 보통주 전체의 재무 주요계정을 200종목씩 나눠 수집 (이어받기 가능) |
| `infra/scripts/seed_dart_memory.py` | Analytics API에 저장된 OpenDART·SEC EDGAR 공시 제목·재무 주요계정을 페이지별로 읽어 Memory API에 출처 있는 공용 참고 문서로 적재 |
| `infra/tests/replay_e2e.py` | 자체 모의매매의 가상 시계·체결·비교와 가짜 AI 복기·교훈 재확인 흐름을 격리 프로젝트에서 검증 |
| `infra/tests/test_operational_scripts.py` | 토큰 교체 범위·복구·충돌 방지 및 Telegram 준비 점검의 단위 테스트 |
| `infra/tests/test_mac_service.py` | 상시 운영 도구의 알림 조건과 백업 정리 범위 |
| `infra/tests/execution_e2e.py` | 모의 주문 전체 흐름, 전송 중 강제 종료, core가 멈춘 동안의 결과 이벤트 재전달, execution DB 백업·복원을 격리 프로젝트에서 확인 (Docker 필요) |
| `infra/tests/worker_recovery.py` | core·analytics worker를 처리 중 강제 종료하고 임대 만료 후 재실행·최종 상태를 확인하는 도구 (Docker 필요) |
| `infra/tests/compose.recovery.yaml` | 위 도구 전용 오버레이: 이미지·포트 분리, tmpfs DB, 짧은 임대 |
| `infra/monitoring/README.md` | 모니터링 실행 안내 |
| `backups/.gitkeep` | 백업 디렉터리 유지용 |

### docs/
| 파일 | 역할 |
|---|---|
| `MASTER_PROMPT.md` | 프로젝트 목적·요구사항·단계 정의 원본 (사용자 승인 없이 수정 금지) |
| `ARCHITECTURE.md` | 저장소별 상세 구조·서비스 경계·API 계약 초안 |
| `TECH_STACK.md` | 확정된 기술 스택과 선택 이유 |
| `PROJECT_STRUCTURE.md` | 이 문서. 전체 파일별 역할 |
| `ROADMAP.md` | 단계별 작업 분해 |
| `PROGRESS.md` | 작업 잠금, 현재 상태, 체크리스트, **테스트 대기 목록**, 세션 로그 |
| `PROGRESS_ARCHIVE.md` | 2026-12-23 이전 세션 로그 보관 (평소에는 읽지 않음) |
| `NEXT_TASK.md` | 다음 작업 하나 |
| `HANDOFF.md` | 다음 작업자가 가장 먼저 읽는 현재 상태·시작 순서·테스트 방법·주의 사항 |
| `DECISIONS.md` | 설계 결정 기록 |
| `USER_ACTIONS.md` | 사용자(CEO)가 해야 할 일 (계정·키·승인), 에이전트는 기다리는 동안 다른 작업 진행 |
| `261224_중간점검.md` | 2026-12-24 전체 소스 점검: 목표와의 차이, 수익을 위한 방향, 리팩토링 후보, 권하는 순서 |

## 3. 앱 공통 파일 (core / analytics / memory 동일 구조)

| 파일 | 역할 |
|---|---|
| `AGENTS.md` / `CLAUDE.md` | 앱별 개발 지침 (공통 절차 + 앱 책임) / import 진입 파일 |
| `README.md` | 앱 소개, 단독 실행·테스트 방법 |
| `PROGRESS.md`, `NEXT_TASK.md`, `HANDOFF.md`, `DECISIONS.md` | 앱 단위 진행·인수인계·결정 기록 |
| `Dockerfile` | 컨테이너 이미지 (비root, 내부 포트 8000) |
| `compose.yaml` | 단독 개발용: 앱 + 개발 DB + `migrate` 1회성 작업 + `test` 프로필 `test-db`(tmpfs, 포트 memory 55432 / core 55433 / analytics 55434). 통합 환경과 동시 실행 금지 |
| `pyproject.toml` | 의존성, pytest·ruff·alembic(`[tool.alembic]`) 설정 |
| `uv.lock` | 의존성 잠금 (자동 생성). `uv lock`으로 갱신 |
| `.env.example` | 단독 실행 환경변수 예시 |
| `.gitattributes`, `.gitignore`, `.dockerignore` | 줄바꿈·Git 제외·빌드 컨텍스트 제외 |
| `contracts/openapi-v1.json` | API 계약 스냅샷. `python -m <패키지>.export_openapi`로 생성, 계약 테스트가 비교 |
| `migrations/env.py`, `script.py.mako`, `versions/` | Alembic 실행 환경, 새 마이그레이션 템플릿, 버전별 마이그레이션 |
| `tests/test_api.py` | 기본 테스트: `/health`, 실거래 비활성, 요청 ID 전파, `/metrics` |
| `src/<패키지>/main.py` | FastAPI 진입점: 관측성 설치, `/health` `/ready` `/api/v1/status`, 라우터 등록 |
| `src/<패키지>/config.py` | 환경변수 설정 (pydantic-settings). `LIVE_TRADING_ENABLED=true`는 core·analytics에서 거부 |
| `src/<패키지>/db.py` | SQLAlchemy 엔진·세션 (core는 비동기, analytics·memory는 동기) |
| `src/<패키지>/security.py` | 내부 토큰 인증 미들웨어 (`/api/` Bearer, 미설정 시 503, AUTH_DISABLED는 개발 전용) — 세 서비스 동일 구조 |
| `tests/conftest.py`, `tests/test_auth.py` | 테스트 기본 인증 끔 / 인증 동작 검사 |
| `src/<패키지>/observability.py` | JSON 구조화 로그, 요청 ID 전파, Prometheus `/metrics`, 접근 로그 (세 서비스 동일 구조, 소스 공유 없음) |
| `src/<패키지>/export_openapi.py` | OpenAPI → `contracts/openapi-v1.json` |
| `src/<패키지>/errors.py` (core·analytics) | 도메인 예외 → HTTP 오류 `{"detail": {"code","message"}}` 변환 |
| `tests/unit/`, `tests/contract/` | DB 없이 항상 실행 |
| `tests/integration/` | 실제 PostgreSQL 필요 (`<APP>_TEST_DATABASE_URL`), 없으면 skip |

## 4. frontier-memory

### 마이그레이션
| 파일 | 상태 | 역할 |
|---|---|---|
| `migrations/versions/0001_memories.py` | 구현 | memories·memory_status_changes 테이블, FTS(GIN)·trigram(GIN)·HNSW 인덱스, pg_trgm 확장 |
| `migrations/versions/0002_documents.py` | 구현 | documents·document_chunks (내용 해시 고유, 청크 FTS·trigram·HNSW) |
| `migrations/versions/0003_knowledge_graph.py` | 구현 | kg_nodes·kg_edges |
| `migrations/versions/0004_unembedded_chunks.py` | 구현 | 임베딩 대기 청크 부분 인덱스 |

### src/frontier_memory/
| 파일 | 상태 | 역할 |
|---|---|---|
| `config.py` | 구현 | 설정: `DATABASE_URL`, `EMBEDDING_BACKEND`(hash/onnx/none), 모델 경로·다운로드 출처·스레드, 차원 상수 384 |
| `api/memories.py` | 구현 | `POST /candidates`(멱등), `GET `(목록: namespace·status·mode·kind), `POST /search`, `GET /{id}`, `POST /{id}/verify` |
| `api/documents.py` | 구현 | `POST /api/v1/documents`, `GET` 목록·단건(청크 포함 옵션), `POST /api/v1/documents/search` |
| `documents/models.py`, `schemas.py`, `service.py` | 구현 | 문서·청크 모델, 요청(text/base64), 등록(추출→해시 중복→청크→색인·임베딩)·청크 하이브리드 검색 |
| `documents/backfill.py` | 구현 | 임베딩을 미룬 청크를 채우는 보조 스레드 |
| `parsers/extract.py` | 구현 | 텍스트·마크다운·HTML(trafilatura→표준 파서)·PDF(pypdf) 본문 추출, 정규화, 크기 제한 |
| `chunking/splitter.py` | 구현 | 문단 우선·문장·고정 길이 분할, 겹침, 원문 오프셋 |
| `storage/models.py` | 구현 | 전체 모델 등록 (Alembic용) |
| `memories/models.py` | 구현 | Memory(원문·메타·임베딩·bigram 색인), MemoryStatusChange(상태 이력) |
| `memories/schemas.py` | 구현 | 요청/응답 스키마, 허용 값(kind/status/mode) |
| `memories/service.py` | 구현 | 후보 등록·멱등, 상태 전이 규칙, 하이브리드 검색(FTS+trigram+벡터 → RRF) |
| `indexing/tokenizer.py` | 구현 | 한글 bigram + 영문/숫자 단어 토큰화 |
| `embeddings/__init__.py` | 구현 | 임베더 인터페이스, 모델 준비 여부에 따른 자동 선택과 프로세스별 초기화 캐시 |
| `embeddings/onnx.py` | 구현(모델 검증 대기) | multilingual-e5-small ONNX: 접두어·토큰화·추론·평균 풀링·정규화, 모델 해시 기반 model_name |
| `embeddings/download.py` | 구현(검증 대기) | 모델 파일 다운로드 + manifest(sha256·출처) |
| `reembed.py` | 구현(검증 대기) | 현재 모델과 다른 임베딩(기억·문서 청크)을 일괄 재임베딩 |
| `retrieval/hybrid.py` | 구현 | Reciprocal Rank Fusion |
| `knowledge_graph/models.py`, `schemas.py`, `service.py` | 구현 | 개체·관계 모델, 허용 값·근거 규칙, upsert·별칭 검색·이웃 탐색(깊이 2) |
| `api/graph.py` | 구현 | `/api/v1/graph`: 노드 등록·검색·단건, 관계 등록, 언급된 개체 조회(`/mentions`), 이웃 탐색 |
| `consolidation/schemas.py`, `service.py`, `api/consolidation.py` | 구현 | 비슷한 기억 묶음 제안(`GET /similar`), 명시적 병합(`POST /merge`) |
| `evaluation/` | 미구현 | 검색 품질 평가 자리 (Mac에서 작업 중) |

### tests/
| 파일 | 역할 | 실행 조건 |
|---|---|---|
| `unit/test_hybrid.py` | RRF 순위 결합 | 항상 |
| `unit/test_documents_parsing.py` | 추출·정규화·청크 분할·요청 검증 | 항상 |
| `unit/test_text_and_embeddings.py` | 토큰화, HashEmbedder, ONNX 평균 풀링·모델 파일 확인 | 항상 |
| `unit/test_schemas_and_rules.py` | 요청 검증, 상태 전이 규칙, 멱등 지문 | 항상 |
| `contract/test_openapi_contract.py` | OpenAPI ↔ 계약 파일 | 항상 |
| `integration/conftest.py`, `test_memories_api.py` | 등록·멱등·전이·검색 필터·as_of·한국어 검색·목록 | `MEMORY_TEST_DATABASE_URL` 필요 |
| `integration/test_documents_api.py` | 문서 등록·중복·HTML·청크 검색·as_of·거부 | 〃 |
| `integration/test_korean_search_quality.py` | 한국어 문서 24건의 검색 품질과 ONNX 재임베딩·시점 제한 | `MEMORY_TEST_DATABASE_URL`, `MEMORY_TEST_MODEL_DIR` |
| `unit/test_knowledge_graph.py`, `integration/test_graph_api.py` | 그래프 규칙·탐색 / 등록·검색·이웃·충돌 | 항상 / `MEMORY_TEST_DATABASE_URL` |
| `unit/test_consolidation.py`, `integration/test_consolidation_api.py` | 유사 묶음 계산 / 제안·병합·언급 개체 조회 | 항상 / `MEMORY_TEST_DATABASE_URL` |

## 5. frontier-core

### 마이그레이션
| 파일 | 상태 | 역할 |
|---|---|---|
| `migrations/versions/0001_employees_conversations.py` | 구현 | employees·conversations·messages, 직원 5명 시드 |
| `migrations/versions/0002_tasks_events.py` | 구현 | tasks(업무 큐)·schedules(정기 업무, 예시 1건 비활성)·inbound_events(이벤트 수신함) |
| `migrations/versions/0003_decisions.py` | 구현 | decisions(투자 판단, paper 전용 제약) |
| `migrations/versions/0004_memory_outbox.py` | 구현 | memory_outbox(업무 결과 → 기억 후보 전달 대기열) |
| `migrations/versions/0005_task_replay.py` | 구현 | tasks.run_mode(normal·replay)·as_of |
| `migrations/versions/0006_meetings_policies.py` | 구현 | meetings·meeting_messages·policies |
| `migrations/versions/0007_decision_evaluations.py` | 구현 | decision_evaluations |
| `migrations/versions/0008_market_return.py` | 구현 | decision_evaluations에 시장 기준 ETF 수익률 추가 |
| `migrations/versions/0009_schedule_calendar.py` | 구현 | 정기 업무의 거래소 달력 |
| `src/frontier_core/telegram/` | 구현(검증 대기) | CEO용 봇: `bot.py`(실행·명령·알림 주기), `desk.py`(질문·업무 지시·회의 요청·출금 예정 금액, 주문·승인 없음), `withdraw.py`(출금 예정·입출금 기록 대화: 금액 해석, 되묻기), `reader.py`(core GET 조회), `alerts.py`(새 알림 판정), `messages.py`(문구). 테스트 `tests/unit/test_telegram.py` |
| `src/frontier_core/session.py`, `api/session.py`, `api/market.py` | 구현 | CEO 로그인 쿠키, 로그인 API, 화면용 조회 대행(analytics, execution) |
| `src/frontier_core/context/market_context.py` | 구현 | 참고 자료로 붙일 시세·재무·경제지표·뉴스 문장 |
| `src/frontier_core/api/control.py`, `control/` | 구현 | 화면의 제어 API: 알림 설정, 일정 켜고 끄기, 작업 실행, 계좌 만들기, 출금 예정·입출금, 제어 기록. 테스트 `integration/test_control_api.py` |
| `migrations/versions/0015_control.py` | 구현 | 설정 보관(`app_settings`)과 제어 기록(`control_log`) |
| `src/frontier_core/context/gather.py` | 구현 | 업무·대화·회의가 함께 쓰는 자료 모으기(기억, 시세, 뉴스, 모의계좌, 시장 상태, 문서) |
| `src/frontier_core/context/account_context.py` | 구현 | 모의계좌를 묻는 말에 붙일 평가액·보유·주문 문장 |
| `migrations/versions/0014_meeting_background.py` | 구현 | 회의의 업무 연결, 참고 자료, 대기·진행 상태 |

### src/frontier_core/
| 파일 | 상태 | 역할 |
|---|---|---|
| `config.py` | 구현 | 설정: AI 공급자(mock), 연동 URL, worker·일정, 합성 이벤트·합성 시장 자료 허용 |
| `worker.py` | 구현 | 업무 worker 프로세스: 일정 확인 → 업무 임대 → 실행 반복, SIGTERM 시 정상 종료 |
| `storage/base.py`, `storage/models.py` | 구현 | DeclarativeBase / 전체 모델 등록 |
| `employees/catalog.py`, `models.py`, `schemas.py`, `service.py` | 구현 | 직원 5명 정의(주문 권한 없음), 테이블, 조회·권한 검사 |
| `providers/base.py`, `mock.py`, `__init__.py` | 구현 | AIProvider 인터페이스, MockProvider, 공급자 선택 |
| `agents/prompts.py` | 구현 | 역할별 시스템 프롬프트, 회사 규칙, PROMPT_VERSION |
| `context/builder.py` | 구현 | 대화용·업무용 AIRequest 조합 (프롬프트 + 기억 + 최근 대화/업무 지시) |
| `context/memory_context.py` | 구현 | memory 검색 컨텍스트, 장애 시 폴백 |
| `clients/memory.py` | 구현 | memory HTTP 클라이언트 (검색·후보 등록, 재시도) |
| `clients/analytics.py` | 구현 | analytics HTTP 클라이언트 (Market Context, 모의 주문 + Idempotency-Key) |
| `conversations/models.py`, `schemas.py`, `service.py` | 구현 | 대화·메시지(원문 불변·순번·멱등), AI 응답 생성 |
| `tasks/models.py` | 구현 | tasks(상태·우선순위·임대·재시도·비용 한도·깊이·중복 키), schedules |
| `tasks/schemas.py` | 구현 | 업무·일정 요청/응답 |
| `tasks/rules.py` | 구현 | 재시도 대기, 다음 일정 시각(KST·요일), 안전 한도(깊이 3, 직원별 대기 50) |
| `tasks/service.py` | 구현 | 생성(멱등·중복·깊이·상한), 취소, SKIP LOCKED 임대, 완료·재시도·실패·토큰 한도, 일정 실행 |
| `tasks/executor.py` | 구현 | 업무 1건을 담당 직원 역할로 AI 호출(타임아웃)·결과 저장 |
| `events/models.py`, `schemas.py`, `service.py` | 구현 | 이벤트 수신함(event_id 중복 제거), market-event v1 수신 모델, 이벤트→시장 분석가 업무 규칙 |
| `decisions/models.py`, `schemas.py`, `service.py` | 구현 | 투자 판단: 제안(권한·스냅샷) → 독립 리스크 검토 → 모의 주문 실행 |
| `api/deps.py` | 구현 | 공통 의존성 |
| `api/employees.py`, `api/conversations.py` | 구현 | 직원·대화 API |
| `api/tasks.py` | 구현 | `POST/GET /api/v1/tasks`, `GET /{id}`, `POST /{id}/cancel`, `GET /schedules`, `PATCH /schedules/{id}` |
| `api/events.py` | 구현 | `POST /api/v1/events` (새 이벤트 202, 중복 200) |
| `api/decisions.py` | 구현 | `POST/GET /api/v1/decisions`, `GET /{id}`, `POST /{id}/review`, `POST /{id}/execute` |
| `academy/models.py`, `academy/learning.py` | 구현 | 학습 루프: memory_outbox, 업무 결과 → 기억 후보(mode dev/replay/general)·전달, dev 아닌 후보 검증 업무 생성 |
| `academy/review.py` | 구현 | 검증 업무 형식, 승인·거절 주체 확인(ceo·memory:verify), dev 승격 금지, memory 상태 변경 |
| `academy/pattern_memory.py` | 구현 | 모의 매매 연구에서 재확인된 규칙을 공용 기억 후보로 등록 |
| `api/learning.py` | 구현 | `GET /api/v1/learning/outbox/stats`, `GET /api/v1/learning/candidates`, `POST /api/v1/learning/candidates/{id}/approve|reject` |
| `meetings/models.py`, `schemas.py`, `service.py` | 구현 | 제한된 직원 회의: 공통 자료, 라운드별 발언과 저장, 토큰 예산, CIO 요약, 업무 큐 실행 |
| `policies/models.py`, `schemas.py`, `service.py` | 구현 | CEO 승인 정책: 버전·활성화, `risk.paper` 값 검증·주문 한도 검사 |
| `api/meetings.py`, `api/policies.py` | 구현 | 회의 실행·조회 / 정책 초안·활성화·활성 정책 조회 |
| `evaluation/models.py`, `rules.py`, `service.py`, `schemas.py` | 구현 | 투자 판단 사후 평가: 가격 확인·적중 계산, 평가 실행, 직원·검토자별 집계 |
| `api/evaluations.py` | 구현 | `POST /api/v1/evaluations/run`, `GET /api/v1/evaluations`, `GET /summary` |
| `context/reference_context.py` | 구현 | 업무 참고 자료: 문서 청크·지식 그래프 관계 조회, 장애 시 폴백 |
| `queue_metrics.py` | 구현 | 업무 큐·memory outbox 상태 지표 |

### tests/
| 파일 | 역할 | 실행 조건 |
|---|---|---|
| `unit/test_employees_and_config.py` | 직원 5명·주문 권한 부재·시드 일치·실거래 플래그 거부 | 항상 |
| `unit/test_provider_and_context.py` | 컨텍스트 조합, MockProvider | 항상 |
| `unit/test_memory_client.py` | memory 클라이언트·폴백 | 항상 |
| `unit/test_tasks_and_events.py` | 재시도 대기, 다음 일정 시각, 이벤트→업무 변환, 스키마 검증 | 항상 |
| `unit/test_learning.py` | 업무 결과 → 후보 변환(mode), memory 계약 필드 충족 | 항상 |
| `unit/test_learning_review.py` | 검증 업무 형식, memory 클라이언트 목록·단건·상태 변경, 오류 매핑 | 항상 |
| `integration/test_learning_api.py` | 후보 목록·승인 권한·dev 승격 금지·거절·검증 업무 생성 (memory 가짜) | `CORE_TEST_DATABASE_URL` |
| `unit/test_meetings_policies.py`, `integration/test_meetings_policies_api.py` | 회의 제한·정책 검증·한도 / 회의 실행·정책 활성화·판단 차단 | 항상 / `CORE_TEST_DATABASE_URL` |
| `unit/test_evaluation.py`, `integration/test_evaluations_api.py` | 평가 규칙·집계 / 평가 실행·중복 방지 | 항상 / `CORE_TEST_DATABASE_URL` |
| `unit/test_reference_context.py` | 참고 자료 조회·장애·구역 분리 | 항상 |
| `unit/test_decisions_and_analytics_client.py` | 판단 규칙(주문 행동 필수값·paper 전용), analytics 클라이언트 요청 형식 | 항상 |
| `contract/test_openapi_contract.py` | core 스냅샷, memory·analytics 계약의 클라이언트 사용 필드, 이벤트 계약 ↔ 수신 모델 | 항상 (타 서비스 계약은 상위 작업 공간일 때) |
| `integration/conftest.py` | 테스트 DB 마이그레이션·초기화 | `CORE_TEST_DATABASE_URL` |
| `integration/test_conversations_api.py` | 직원 시드, 메시지 교환·멱등 | 〃 |
| `integration/test_tasks_api.py` | 업무 멱등·중복·깊이·취소, worker 실행·토큰 한도, 이벤트→업무, 일정 활성화 | 〃 |
| `integration/test_decisions_api.py` | 판단 권한·독립 검토·실행·멱등 (analytics는 가짜) | 〃 |

## 6. frontier-analytics

### 계약·마이그레이션
| 파일 | 상태 | 역할 |
|---|---|---|
| `contracts/events/market-event-v1.schema.json` | 구현 | analytics → core 시장 이벤트 JSON Schema (core 계약 테스트가 참조) |
| `migrations/versions/0001_instruments_bars.py` | 구현 | instruments·daily_bars·ingestion_runs |
| `migrations/versions/0002_events_research.py` | 구현 | market_events·outbox_messages·backtest_runs·paper_accounts/positions/orders, ingestion_runs.events_detected |
| `migrations/versions/0003_backtest_kind.py` | 구현 | backtest_runs.kind (single·walk_forward) |
| `migrations/versions/0004_replay.py` | 구현 | replay_runs, outbox_messages.replay_run_id·payload |
| `migrations/versions/0005_portfolio_strategy_accounts.py` | 구현 | backtest_runs.kind에 portfolio, paper_accounts 전략 컬럼 |
| `migrations/versions/0006_jobs.py` | 구현 | analytics_jobs (장기 작업 큐) |
| `migrations/versions/0007_schedules_equity.py` | 구현 | job_schedules·paper_equity_snapshots |
| `migrations/versions/0008_news.py` | 구현 | news_items·news_item_instruments, market_events.dedupe_key |
| `migrations/versions/0009_price_adjustments.py` | 구현 | price_adjustments·paper_corporate_actions |
| `migrations/versions/0010_financials.py`, `0011_macro.py` | 구현 | financial_reports / macro_observations |
| `migrations/versions/0012_equity_market_benchmark.py` | 구현 | 평가액 스냅샷에 시장 ETF 거래일·출처·원종가 추가 |
| `migrations/versions/0013_financial_shares.py` | 구현 | 재무 보고서 유통 주식 수·관측 시각·회사 범위 추가 |
| `migrations/versions/0014_cash_dividends.py` | 구현 | 현금배당 공시와 모의 계좌 지급 이력 |
| `migrations/versions/0015_schedule_calendar.py` | 구현 | 정기 일정의 거래소 달력 |

### src/frontier_analytics/
| 파일 | 상태 | 역할 |
|---|---|---|
| `config.py` | 구현 | 설정: 합성 공급자 허용, 이벤트 임계값, core URL·outbox, `event_thresholds()` |
| `outbox_worker.py` | 구현 | outbox publisher 프로세스 (`python -m frontier_analytics.outbox_worker`) |
| `storage/base.py`, `storage/models.py`, `storage/market_data.py` | 구현 | Base, 모델 등록, daily_bars 저장·조회 |
| `instruments/models.py`, `schemas.py`, `service.py` | 구현 | 종목 마스터 |
| `instruments/mentions.py` | 구현 | 문장에 나온 종목 찾기(별칭, 흔한 낱말 제외). `POST /api/v1/instruments/mentions` |
| `instruments/calendar.py`, `api/market_calendar.py` | 구현 | 거래일 판단, 일봉이 빠진 거래일 계산 (exchange_calendars) / `GET /api/v1/market-calendar/{calendar}/{day}` |
| `normalization/bars.py` | 구현 | 일봉 정규화 계약 DailyBar |
| `data_quality/bars.py` | 구현 | 일봉 품질 검사 |
| `providers/base.py`, `fixture.py`, `registry.py` | 구현 | 공급자 인터페이스, 합성 공급자(일봉·뉴스), 레지스트리(키 설정 여부·데이터 종류 확인) |
| `providers/http.py`, `kis.py`, `opendart.py`, `rss.py` | 구현(키 검증 대기) | HTTP 공통(간격·재시도·비밀값 차단), 한국투자증권 일봉·종목, OpenDART 공시 목록, RSS 뉴스 |
| `providers/sec_edgar.py` | 구현(검증 대기) | 관심 미국 종목의 SEC 제출 목록 |
| `providers/opendart_financials.py`, `sec_financials.py` | 구현(검증 대기) | OpenDART·SEC 재무 응답 해석 |
| `providers/ecos.py`, `fred.py` | 구현(FRED 검증 대기) | 한국은행·미국 경제지표 |
| `providers/data_go_kr.py`, `collectors/market.py` | 구현(실제 키 검증 대기) | 금융위원회 전 종목 일봉 수신, 하루 단위 이어받기, 분할·상장폐지 처리 |
| `pattern_research/{engine,service,models}.py`, `api/pattern_studies.py`, `migrations/versions/0019_pattern_studies.py` | 구현(실제 자료 검증 대기) | 전 종목 조건별 모의 매매 연구와 결과 조회 |
| `fundamentals/models.py`, `service.py` | 구현 | 재무 보고서 저장, 시점 기준 조회·비율 |
| `macro/models.py`, `service.py`, `api/macro.py` | 구현 | 경제지표 정의·저장·요약, 조회 API |
| `check_providers.py` | 구현 | 실제 공급자 연결 점검 명령 (DB 미사용, 키 미출력) |
| `normalization/news.py` | 구현 | 뉴스·공시 정규화 계약, URL 정규화 |
| `news_intelligence/rules.py`, `models.py`, `service.py`, `api/news.py` | 구현 | 공시 세부 분류, 종목 연결·사건 묶음·이벤트, 과거 날짜 구간 수집과 수집 범위 기록, `GET /api/v1/news` |
| `news_intelligence/strategy_data.py` | 구현 | 전략용 유상증자 원결정의 공개 시각 조회, 종목별 OpenDART 수집 범위와 누락 경고 계산 |
| `storage/adjustments.py` | 구현 | 액면분할 등 조정 비율 추출·저장·적용 |
| `paper_trading/corporate_actions.py` | 구현 | 모의 계좌 보유 수량·평균단가 조정 기록 |
| `paper_trading/dividends.py` | 구현 | 배당락 전 모의 보유량 복원과 현금 지급·멱등 이력 |
| `fundamentals/dividends.py` | 구현 | 현금배당 배당락일·지급일·주당 금액 및 공개·관측 시각 저장·조회 |
| `fundamentals/valuation.py` | 구현 | 분할 보정 유통 주식 수, 시가총액, TTM PER·PBR 계산 |
| `backtest/dividends.py` | 구현 | 백테스트 달력의 배당 자격 및 지급일 현금 반영 |
| `evaluation/significance.py` | 구현 | 확률적 샤프·디플레이티드 샤프 |
| `queue_metrics.py` | 구현 | 작업 큐·outbox·수집 상태 지표 |
| `collectors/models.py`, `batch.py` | 구현 | 수집 실행 기록, 배치 수집(저장 후 이벤트 감지·outbox까지) |
| `import_prices.py` | 구현 | 출처를 확인한 과거 일봉 CSV 검증·멱등 적재·분할 조정, 별도 연구용 데이터 출처 반환 |
| `indicators/daily.py` | 구현 | 수익률·이동평균·이전 N일 평균 (Decimal) |
| `events/detector.py` | 구현 | 가격 급변(±8%)·거래량 급증(20일 평균 3배) 감지 (순수 함수) |
| `events/models.py` | 구현 | market_events(중복 방지 키), outbox_messages |
| `events/service.py` | 구현 | 이벤트 저장 + outbox 기록(같은 트랜잭션), 계약 형식 변환, 목록 |
| `events/publisher.py` | 구현 | outbox → core 전달 (SKIP LOCKED, 2xx/4xx/5xx 분류, 지수 대기) |
| `market_context/builder.py` | 구현 | 시점 기준 종목 요약(수익률·이동평균·거래량 배수·변동성·최근 이벤트·신선도) |
| `strategy_engine/base.py` | 구현 | 전략 인터페이스, buy_and_hold·sma_cross·momentum·mean_reversion·capital_raise_pause v1, 공개 시각 기준 전략 입력 |
| `backtest/engine.py` | 구현 | 일봉 백테스트 (다음날 시가 체결, 수수료·슬리피지·매도세, 정수 수량, 지표, 워밍업 start_index) |
| `backtest/walk_forward.py` | 구현 | 워크포워드 검증 (파라미터 그리드, 학습→검증 창 이동, trials·성과 저하) |
| `backtest/portfolio.py` | 구현 | 다종목 백테스트 (동일 비중, 리밸런싱 주기, 일봉이 빠진 종목은 다음 일봉까지 미룸) |
| `backtest/models.py`, `service.py` | 구현 | backtest_runs 저장, 전략+벤치마크 실행 |
| `paper_trading/models.py`, `service.py` | 구현 | 가상 계좌·보유·주문, 최근 종가 기준 체결·거절 규칙·멱등·평가 |
| `paper_trading/strategy_runner.py` | 구현 | 전략 계좌 실행: 신호 → 목표 비중 → 가상 주문 (기준일·종목당 1회) |
| `backtest/ticks.py` | 구현 | 국내 주식 호가 단위와 체결 손실 가정 (연구와 모의 체결이 함께 씀) |
| `storage/listed_shares.py`, `migrations/versions/0025_listed_shares.py` | 구현 | 종목별 상장주식수 (바뀐 날만 저장) |
| `storage/minute_bars.py`, `collectors/minutes.py`, `migrations/versions/0026_minute_bars.py` | 구현(KIS 검증 대기) | 1분봉 저장(한 번 저장하면 바꾸지 않음)과 수집 |
| `pattern_research/valuation.py` | 구현 | 연구용 시가총액·PBR·PER 신호 (그때 공개된 보고서만 사용) |
| `data_quality/market_check.py` | 구현 | 최근 거래일 시세가 틀리게 들어왔는지 점검 (`GET /api/v1/data-quality`) |
| `data_quality/freshness.py` | 구현 | 출처별 마지막 일봉 날짜와 빠진 거래일 수 (`GET /api/v1/data-status`). 테스트 `integration/test_data_status.py` |
| `paper_trading/market_pick.py` | 구현 | 전 종목 규칙 계좌: 거래대금 상위에서 피할 조건을 빼고 고름, 월 1회 교체, 선정 기록 저장 |
| `migrations/versions/0020_strategy_state.py` | 구현 | 모의 계좌의 전략 실행 기록(고른 종목·피한 이유) |
| `migrations/versions/0021_schedule_repeat.py` | 구현 | 정기 일정의 하루 안 반복(몇 분마다, 몇 시까지) |
| `migrations/versions/0022_reserved_cash.py` | 구현 | 모의 계좌의 출금 예정 금액과 메모 |
| `migrations/versions/0023_paper_selections.py` | 구현 | 전 종목 규칙 계좌의 선정 이력 |
| `paper_trading/pick_backtest.py` | 구현 | 전 종목 규칙의 규칙 조합을 과거 자료로 한 번에 비교 (작업 `pick_backtest`, 어림 계산). 테스트 `unit/test_pick_backtest.py` |
| `paper_trading/day_trade.py`, `paper_trading/day_runner.py` | 구현(KIS 실제 1분봉 검증 대기) | 단타 규칙과 위험 한도의 하루 계산(DB 없음) / 관심 종목 선정, 모의 계좌 기록, 지난 날 검증 (작업 `ingest_minute_bars`, `day_trade_backtest`) |
| `paper_trading/allocation.py` | 구현 | 한 계좌를 시장 ETF·전 종목 규칙·단타·현금 비율로 나누는 전략 `mix`의 설정, 몫별 금액·손익 |
| `pattern_research/issues.py`, `migrations/versions/0027_issue_playbooks.py` | 구현(실자료 검증 대기) | 이슈별 대응표: 과거 연구(방법·유형·장세·사례)와 모의매매 학습 (작업 `issue_playbook`) |
| `paper_trading/issue_trade.py` | 구현(실자료 검증 대기) | 대응표대로 이슈 종목을 사고파는 이슈 몫, 당일형을 단타로 넘김 |
| `paper_trading/day_lesson.py` | 구현(1분봉 검증 대기) | 단타 규칙 11벌을 날마다 함께 돌려 다음 날 쓸 규칙과 금액 배수를 정하는 학습 |
| `paper_trading/selections.py` | 구현 | 선정 이력 저장, 고른 종목과 피한 종목의 이후 수익률 비교 |
| `migrations/versions/0024_paper_cash_flows.py` | 구현 | 입출금 기록, 순출금액과 수익률 보정 배수 |
| `paper_trading/reserve.py` | 구현 | 출금 예정 금액: 매수에서 제외, 모자란 현금을 비중대로 파는 가상 주문, 입출금 기록. 테스트 `integration/test_withdrawals.py` |
| `paper_trading/replay_comparison.py` | 구현 | 같은 출처·가상 기간·초기 자본을 사용하는 규칙 전략 모의 계좌를 작업별로 만들고 공통 평가일 비교 |
| `paper_trading/decision_comparison.py` | 구현 | AI 포함 재생 비교의 네 계좌 생성과 일봉에서 재생 이벤트 추출(저장·발행 안 함) |
| `api/schemas/` | 구현 | API 스키마(금액 문자열). `common`·`market`·`research`·`paper`·`jobs`로 나뉘고 `__init__.py`가 모두 다시 내보낸다 |
| `api/instruments.py` | 구현 | 종목, 일봉, `GET /{id}/context` |
| `api/ingestion.py` | 구현 | 공급자 목록, 종목·일봉 수집, 수집 기록 |
| `api/events.py` | 구현 | `GET /api/v1/events`, `GET /api/v1/outbox/stats` |
| `replay/models.py`, `replay/service.py` | 구현 | replay 실행 기록, 과거 이벤트를 시점 순으로 재발행(uuid5 event_id, mode=replay, as_of) |
| `api/replay.py` | 구현 | 이벤트 재생 `/replay/runs`, 규칙 전략 비동기 비교 `/replay/strategy-comparisons`, AI 포함 비교 준비 `/replay/decision-comparisons` |
| `api/research.py` | 구현 | `POST/GET /api/v1/backtests`, `POST /api/v1/backtests/walk-forward`·`/portfolio`, `POST/GET /api/v1/paper/accounts`, `POST /api/v1/paper/accounts/{id}/run-strategy`, `POST /api/v1/paper/orders`, 계좌 주문 목록 |
| `evaluation/performance.py` | 구현 | 성과 지표: 승률·기대수익·손익비·실현손익, 초과수익·추적오차·정보비율 |
| `jobs/models.py`, `handlers.py`, `service.py` | 구현 | 장기 작업 큐: 테이블, 종류별 입력·실행 함수, 등록·임대·재시도·취소 |
| `job_worker.py` | 구현 | 장기 작업 worker 프로세스 (`python -m frontier_analytics.job_worker`, 임대 자동 연장) |
| `api/jobs.py` | 구현 | `POST/GET /api/v1/jobs`, `GET /{id}`, `POST /{id}/cancel` |
| `jobs/schedules.py`, `api/job_schedules.py` | 구현 | 정기 작업 일정: 다음 회차 계산·작업 등록 / `GET /api/v1/job-schedules`, `PUT /{id}` |
| `pipelines/daily.py` | 구현 | 일일 파이프라인: 수집 → 전략 계좌 실행 → 평가액 기록 |
| `paper_trading/snapshots.py` | 구현 | 모의 계좌 일일 평가액·거래일 일치 ETF 종가 저장, 동일 비중·시장 벤치마크 비교 (`GET /paper/accounts/{id}/equity`) |
| `market_regime/`, `screening/` | 구현 | 시장 상태 판정, 투자 후보 거르기 |

### tests/
| 파일 | 역할 | 실행 조건 |
|---|---|---|
| `unit/test_normalization_and_quality.py` | 정규화·품질 검사 | 항상 |
| `unit/test_providers_and_instruments.py` | fixture·레지스트리·종목 규칙 | 항상 |
| `unit/test_indicators_events.py` | 지표, 이벤트 감지, outbox 대기, 이벤트 계약 키 일치 | 항상 |
| `unit/test_replay.py` | 재생 본문(결정적 event_id·mode·as_of), 계약 필드 일치 | 항상 |
| `unit/test_walk_forward.py` | 그리드 확장·상한, 워밍업, 창 분할·요약 | 항상 |
| `unit/test_backtest_engine.py` | 다음날 체결·비용·세금·정수 수량·전략·지표 | 항상 |
| `unit/test_portfolio.py`, `unit/test_performance.py` | 다종목 배분·빠진 일봉·벤치마크 / 성과 지표 정의 | 항상 |
| `integration/test_half_year.py` | 가짜 시장에서 반년 동안 매일 운영하며 입출금을 섞고 돈이 맞는지 검사 (기능끼리 맞물릴 때의 오류) | `ANALYTICS_TEST_DATABASE_URL` |
| `unit/test_day_trade.py`, `unit/test_kis_minutes.py`, `integration/test_day_trade_account.py` | 단타 규칙(진입, 손절·목표가·마감 정리, 손실 한도, 위험한 설정 거절)과 단타 계좌(여러 번 돌려도 한 번만 기록, 뒤늦은 분봉, 한 달 한도, 검증), KIS 1분봉 조회(쪽 넘기기, 이어 받기) |
| `integration/test_mix_account.py` | 나눈 계좌: 비율대로 담기, 서로의 종목을 건드리지 않기, 비율 변경, 출금 예정 |
| `unit/test_issues.py`, `integration/test_issue_trade.py` | 이슈 연구·학습(심어 둔 답 찾기, 우연 거르기, 미래 차단)과 이슈 매매 |
| `unit/test_day_lesson.py` | 단타 학습: 뚜렷할 때만 바꿈, 잃으면 줄이고 멈춤, 한도는 그대로 |
| `integration/test_market_pick.py` | 전 종목 규칙 계좌의 선정·월 1회 교체·거래정지·작은 계좌·일괄 저장·재생 | `ANALYTICS_TEST_DATABASE_URL` |
| `unit/test_mentions.py` | 문장 속 종목 찾기 | 항상 |
| `unit/test_strategy_runner.py` | 전략 계좌 재실행 중복 방지, 일봉 출처 | 항상 |
| `unit/test_daily_pipeline.py`, `integration/test_schedules_api.py` | 파이프라인 순서·제외 규칙·회차 계산·벤치마크 / 일정 → 작업 → 평가액 | 항상 / `ANALYTICS_TEST_DATABASE_URL` |
| `unit/test_real_providers.py` | KIS·OpenDART·RSS 응답 대역, 키 노출 방지 | 항상 |
| `unit/test_adjustments.py`, `integration/test_adjustments_api.py` | 조정 비율·적용·수량 조정 / 분할 전체 흐름 | 항상 / `ANALYTICS_TEST_DATABASE_URL` |
| `unit/test_financials.py`, `integration/test_financials_api.py` | 재무 해석·비율 / 정정 보고서 시점 | 항상 / `ANALYTICS_TEST_DATABASE_URL` |
| `unit/test_macro.py`, `integration/test_macro_api.py` | 경제지표 해석·개정 / 수집·시점 | 항상 / `ANALYTICS_TEST_DATABASE_URL` |
| `unit/test_calendar.py` | 거래일·휴장일 건너뛰기·누락 거래일 | 항상 |
| `unit/test_significance_and_metrics.py` | 통계 보정, 대기열 지표와 DB 장애 | 항상 |
| `unit/test_news_and_strategies.py`, `integration/test_news_api.py` | 뉴스 규칙·전략 / 수집·사건·이벤트, 백테스트와 재생 계좌의 공시 신호·체결 비교 | 항상 / `ANALYTICS_TEST_DATABASE_URL` |
| `unit/test_jobs.py`, `integration/test_jobs_api.py` | 작업 입력 검증·worker 분류·임대 연장 / 등록·실행·재시도·임대 인계 | 항상 / `ANALYTICS_TEST_DATABASE_URL` |
| `integration/test_import_prices.py` | 원주가 CSV 출처 분리·공개 시각 검사·분할 조정·재실행·모의 체결 | `ANALYTICS_TEST_DATABASE_URL` |
| `contract/test_openapi_contract.py` | 계약 스냅샷 | 항상 |
| `integration/test_ingestion_api.py` | 종목·일봉 수집, as_of, 합성 제외, 부분 실패 | `ANALYTICS_TEST_DATABASE_URL` |
| `integration/test_cash_dividends_api.py` | 배당 등록·시점 조회, 모의 계좌 지급·멱등, 단일·다종목 배당 반영 | 〃 |
| `integration/test_market_benchmark_api.py` | 한·미 시장 ETF 거래일·출처·시점 일치, 분할, 기존 평가액 API 호환 | 〃 |
| `integration/test_research_api.py` | 이벤트·outbox·publisher, 백테스트, 모의 계좌·주문, Market Context | 〃 |

## 7. frontier-web

| 파일 | 역할 |
|---|---|
| `src/main.tsx`, `App.tsx` | 진입점, 로그인과 메뉴 |
| `src/overview.tsx` | 개요: 모니터용 상황판(상태 줄, 계좌가 있는 시장의 수익률 그래프) |
| `src/accounts.tsx` | 모의투자·실계좌 화면(국내·미국 두 칸) |
| `src/pages.tsx`, `ui.tsx`, `styles.css` | 판단·업무·뉴스 화면, 공통 조각, 어두운·밝은 모드 스타일 |
| `src/insights.tsx` | 계좌 비교, 회의록, 학습(기억 후보·교훈), 수집(시세 날짜·점검, 자동 일정, 지금 실행, 최근 작업) 화면 |
| `src/control.tsx` | 설정 화면: 알림, 모의 계좌 만들기, 출금과 입금, 바꾼 기록. 자동 일정·지금 실행 조각은 수집 화면이 쓴다 |
| `src/daytrade.tsx` | 단타 계좌의 "오늘의 단타" 카드와 "단타 규칙 검증" 카드 |
| `src/allocation.tsx` | 투자방식별 비율 표와 비율 입력(안정·균형·적극) |
| `src/issues.tsx` | "이슈별 대응"과 이슈별 연구 내용, 지금 이슈로 든 종목과 판 결과 |
| `src/research.tsx` | 조건 연구 화면: 사서 이익인 조건, 피할 조건, 재확인 실패 |
| `src/ProfitChart.tsx` | 누적 수익 선, 일별·월별 손익 막대, 표, 목록용 작은 선 |
| `public/theme.js` | 첫 화면을 그리기 전에 저장된 화면 모드 적용 |
| `src/api.ts`, `format.ts`, `chart.ts` | core 호출·타입, 표시 형식, 그래프 계산 |
| `mock/server.mjs` | 화면 개발용 가짜 core |
| `Dockerfile`, `Caddyfile` | 정적 빌드와 웹 서버(`/api`는 core로 전달) |
| `tests/format.test.ts` | 형식·그래프 계산 테스트 |

core 테스트 추가: `tests/test_web_session.py`(로그인·조회 전용), `tests/unit/test_market_lines.py`(시장 자료 문장), `tests/unit/test_gather.py`(자료 모으기, 모의계좌 문장).

## 8. frontier-execution

| 파일 (`src/frontier_execution/`) | 역할 |
|---|---|
| `config.py`, `db.py`, `errors.py`, `security.py`, `observability.py` | 설정(실거래 차단), 세션, 오류 형식, 내부 인증, 로그·지표. 다른 앱과 같은 구조의 복사본 |
| `main.py`, `api/routes.py`, `api/schemas.py`, `export_openapi.py` | 앱 진입점, API와 스키마, 계약 내보내기 |
| `risk/rules.py` | 위험 검증 규칙(순수 함수), 거래소별 통화·정규장 시간 |
| `orders/service.py` | 계좌·정책·긴급 정지, 주문 의도 접수(멱등·계좌 잠금·검증)·취소 요청 |
| `orders/executor.py` | 전송 직전 확인, 전송, 증권사 기록과 대조해 체결 반영 |
| `orders/ledger.py`, `orders/reconcile.py` | 체결 1회 반영(현금·보유·실현손익) / 계좌 대조와 차단·해제 |
| `brokers/base.py`, `brokers/sim.py` | 증권사 인터페이스 / 시뮬레이션 증권사 |
| `clients/analytics.py` | 최근 종가·거래일 조회. 실패는 None |
| `worker.py` | 전송·대조 worker, DB 잠금으로 하나만 활동 |
| `events.py`, `outbox_worker.py` | core로 보낼 이벤트 대기열·전달 / 전달 프로세스. 계약은 `contracts/events/execution-event-v1.schema.json` |
| `audit.py`, `queue_metrics.py`, `storage/models.py` | 감사 기록, 지표, 전체 테이블 |

`migrations/versions/0001_orders.py`는 전체 테이블과 감사 기록 수정 금지 트리거를, `0002_event_outbox.py`는 이벤트 대기열과 평균 체결가를 만든다. 테스트: `unit/test_rules.py`, `unit/test_analytics_client.py`, `test_auth.py`, `contract/test_openapi_contract.py`(항상), `integration/test_orders.py`(`EXECUTION_TEST_DATABASE_URL`).

core의 execution 연동: `clients/execution.py`(HTTP 클라이언트), `decisions/orders.py`(정책 고정·전송·결과 반영), `events/execution.py`(이벤트 처리), `migrations/versions/0010_execution_decisions.py`, `tests/integration/test_execution_decisions_api.py`.

analytics의 시장 전체 분석: `market_regime/rules.py`(시장 상태 규칙), `market_regime/service.py`(시장 ETF 조회), `screening/service.py`(종목 스크리닝), `api/market.py`(두 기능의 API), `tests/unit/test_market_regime.py`, `tests/integration/test_market_api.py`. execution의 선택 한도: `migrations/versions/0003_optional_limits.py`. core의 시점별 기억 검색 테스트: `tests/unit/test_memory_point_in_time.py`.

부분 체결: analytics `migrations/versions/0016_paper_partial_fills.py`, execution `migrations/versions/0004_sim_order_day.py`.

판단 지연·비교 그룹: analytics `migrations/versions/0017_paper_fill_timing.py`, `src/frontier_analytics/paper_trading/comparison.py`(비교 그룹 평가), `tests/integration/test_paper_timing_api.py`.

과거 재생 모의 체결: analytics `migrations/versions/0018_replay_accounts.py`, `src/frontier_analytics/paper_trading/replay.py`(가상 시계·재생 주문), core `migrations/versions/0011_decision_as_of.py`, `src/frontier_core/evaluation/usage.py`(계좌별 AI 사용량), `infra/tests/replay_e2e.py`(컨테이너 전체 흐름).

AI 판단과 복기·교훈(core): `src/frontier_core/tasks/structured.py`(정해진 형식 답변의 공통 틀), `decisions/ai.py`(답변 → 판단 제안, 수량 계산), `decisions/routes.py`(판단 계좌 연결, 이벤트 분석 → 판단 업무), `decisions/knowledge.py`(모델 학습 종료일 구분), `academy/retrospective.py`(결과 공개와 복기), `academy/lesson_checks.py`(다른 기간에서 교훈 재확인), `migrations/versions/0012_ai_decisions_lessons.py`, `tests/unit/test_ai_answers.py`, `tests/integration/test_ai_decisions_api.py`.

AI 포함 재생 비교: core `src/frontier_core/replay/`(models 실행 기록, schemas 요청·응답, service 단계별 진행), `api/replay.py`(`/replay-comparisons`), `migrations/versions/0013_replay_comparisons.py`, `tests/integration/test_replay_comparison.py`; analytics `tests/integration/test_decision_comparison.py`; 전체 흐름은 `infra/tests/replay_e2e.py`.
