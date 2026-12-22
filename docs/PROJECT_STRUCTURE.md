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
├── infra/                      DB 초기화, 운영 스크립트
├── docs/                       설계·진행·인수인계 문서
└── backups/                    DB 백업 출력 (Git 제외)
```

포트: 로컬 `127.0.0.1:8001`(core) `8002`(analytics) `8003`(memory), 컨테이너 내부는 모두 8000. DB는 외부 미공개.

## 2. 최상위 (frontier-stock)

| 파일 | 역할 |
|---|---|
| `AGENTS.md` | Codex/Claude Code 공통 개발 지침 원본 |
| `CLAUDE.md` | Claude Code용 진입 파일. `@AGENTS.md`를 import만 한다 |
| `README.md` | 시작 방법(Mac/Windows), Git 구성 절차, 교대 개발 안내 |
| `Makefile` | 통합 운영 명령 (bootstrap/up/down/status/logs/backup/prod) |
| `compose.yaml` | 통합 기본 Compose: postgres, core/analytics/memory API, 각 `*-migrate`, `core-worker`(업무 큐), `analytics-outbox`(이벤트 전달), `memory-models` 볼륨 |
| `compose.local.yaml` | 로컬 오버레이: API 포트 공개, src bind mount(API·worker), API `--reload` |
| `compose.prod.yaml` | 서버 오버레이: `APP_ENV=server`, 합성 공급자·합성 이벤트·합성 시장 자료 비활성 |
| `.env.example` | DB 비밀번호 키 예시 (실제 `.env`는 bootstrap이 생성) |
| `.gitattributes` / `.gitignore` | LF 강제 / Git 제외 목록 |
| `infra/database/init/01-init.sh` | 빈 볼륨 최초 기동 시 서비스별 DB·계정 생성, PUBLIC 접속 차단, memory DB에 vector 확장 |
| `infra/scripts/bootstrap.sh` | `.env`가 없으면 무작위 DB 비밀번호 생성 |
| `infra/scripts/backup.sh` | 세 DB를 `backups/<UTC시각>/`에 pg_dump |
| `infra/monitoring/README.md`, `infra/nginx/README.md` | 후속 구현 자리 표시 |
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
| `NEXT_TASK.md` | 다음 작업 하나 |
| `HANDOFF.md` | 직전 세션 요약 |
| `DECISIONS.md` | 설계 결정 기록 |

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

### src/frontier_memory/
| 파일 | 상태 | 역할 |
|---|---|---|
| `config.py` | 구현 | 설정: `DATABASE_URL`, `EMBEDDING_BACKEND`(hash/onnx/none), 모델 경로·다운로드 출처·스레드, 차원 상수 384 |
| `api/memories.py` | 구현 | `POST /candidates`(멱등), `POST /search`, `GET /{id}`, `POST /{id}/verify` |
| `memories/models.py` | 구현 | Memory(원문·메타·임베딩·bigram 색인), MemoryStatusChange(상태 이력) |
| `memories/schemas.py` | 구현 | 요청/응답 스키마, 허용 값(kind/status/mode) |
| `memories/service.py` | 구현 | 후보 등록·멱등, 상태 전이 규칙, 하이브리드 검색(FTS+trigram+벡터 → RRF) |
| `indexing/tokenizer.py` | 구현 | 한글 bigram + 영문/숫자 단어 토큰화 |
| `embeddings/__init__.py` | 구현 | 임베더 인터페이스(embed_query/embed_passages), HashEmbedder, 설정별 임베더 캐시 |
| `embeddings/onnx.py` | 구현(모델 검증 대기) | multilingual-e5-small ONNX: 접두어·토큰화·추론·평균 풀링·정규화, 모델 해시 기반 model_name |
| `embeddings/download.py` | 구현(검증 대기) | 모델 파일 다운로드 + manifest(sha256·출처) |
| `reembed.py` | 구현(검증 대기) | 현재 모델과 다른 임베딩을 일괄 재임베딩 |
| `retrieval/hybrid.py` | 구현 | Reciprocal Rank Fusion |
| `chunking/`, `consolidation/`, `documents/`, `evaluation/`, `knowledge_graph/`, `namespaces/`, `parsers/`, `provenance/`, `ranking/`, `storage/` | 미구현 | 각 `__init__.py`에 예정 역할 기재 |

### tests/
| 파일 | 역할 | 실행 조건 |
|---|---|---|
| `unit/test_hybrid.py` | RRF 순위 결합 | 항상 |
| `unit/test_text_and_embeddings.py` | 토큰화, HashEmbedder, ONNX 평균 풀링·모델 파일 확인 | 항상 |
| `unit/test_schemas_and_rules.py` | 요청 검증, 상태 전이 규칙, 멱등 지문 | 항상 |
| `contract/test_openapi_contract.py` | OpenAPI ↔ 계약 파일 | 항상 |
| `integration/conftest.py`, `test_memories_api.py` | 등록·멱등·전이·검색 필터·as_of·한국어 검색 | `MEMORY_TEST_DATABASE_URL` 필요 |

## 5. frontier-core

### 마이그레이션
| 파일 | 상태 | 역할 |
|---|---|---|
| `migrations/versions/0001_employees_conversations.py` | 구현 | employees·conversations·messages, 직원 5명 시드 |
| `migrations/versions/0002_tasks_events.py` | 구현 | tasks(업무 큐)·schedules(정기 업무, 예시 1건 비활성)·inbound_events(이벤트 수신함) |
| `migrations/versions/0003_decisions.py` | 구현 | decisions(투자 판단, paper 전용 제약) |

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
| `scheduler/` | 자리 | 정기 업무는 tasks/service.py + schedules 테이블이 담당 (시장 일정 연동 예정 자리) |
| `academy/`, `evaluation/`, `meetings/`, `policies/`, `strategies/`, `telegram/` | 미구현 | 각 `__init__.py`에 예정 역할 기재 |

### tests/
| 파일 | 역할 | 실행 조건 |
|---|---|---|
| `unit/test_employees_and_config.py` | 직원 5명·주문 권한 부재·시드 일치·실거래 플래그 거부 | 항상 |
| `unit/test_provider_and_context.py` | 컨텍스트 조합, MockProvider | 항상 |
| `unit/test_memory_client.py` | memory 클라이언트·폴백 | 항상 |
| `unit/test_tasks_and_events.py` | 재시도 대기, 다음 일정 시각, 이벤트→업무 변환, 스키마 검증 | 항상 |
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

### src/frontier_analytics/
| 파일 | 상태 | 역할 |
|---|---|---|
| `config.py` | 구현 | 설정: 합성 공급자 허용, 이벤트 임계값, core URL·outbox, `event_thresholds()` |
| `outbox_worker.py` | 구현 | outbox publisher 프로세스 (`python -m frontier_analytics.outbox_worker`) |
| `storage/base.py`, `storage/models.py`, `storage/market_data.py` | 구현 | Base, 모델 등록, daily_bars 저장·조회 |
| `instruments/models.py`, `schemas.py`, `service.py` | 구현 | 종목 마스터 |
| `normalization/bars.py` | 구현 | 일봉 정규화 계약 DailyBar |
| `data_quality/bars.py` | 구현 | 일봉 품질 검사 |
| `providers/base.py`, `fixture.py`, `registry.py` | 구현 | 공급자 인터페이스, 합성 공급자(약 1% 충격일 포함), 레지스트리 |
| `collectors/models.py`, `batch.py` | 구현 | 수집 실행 기록, 배치 수집(저장 후 이벤트 감지·outbox까지) |
| `indicators/daily.py` | 구현 | 수익률·이동평균·이전 N일 평균 (Decimal) |
| `events/detector.py` | 구현 | 가격 급변(±8%)·거래량 급증(20일 평균 3배) 감지 (순수 함수) |
| `events/models.py` | 구현 | market_events(중복 방지 키), outbox_messages |
| `events/service.py` | 구현 | 이벤트 저장 + outbox 기록(같은 트랜잭션), 계약 형식 변환, 목록 |
| `events/publisher.py` | 구현 | outbox → core 전달 (SKIP LOCKED, 2xx/4xx/5xx 분류, 지수 대기) |
| `market_context/builder.py` | 구현 | 시점 기준 종목 요약(수익률·이동평균·거래량 배수·변동성·최근 이벤트·신선도) |
| `strategy_engine/base.py` | 구현 | 전략 인터페이스, buy_and_hold v1, sma_cross v1 |
| `backtest/engine.py` | 구현 | 일봉 백테스트 (다음날 시가 체결, 수수료·슬리피지·매도세, 정수 수량, 지표) |
| `backtest/models.py`, `service.py` | 구현 | backtest_runs 저장, 전략+벤치마크 실행 |
| `paper_trading/models.py`, `service.py` | 구현 | 가상 계좌·보유·주문, 최근 종가 기준 체결·거절 규칙·멱등·평가 |
| `api/schemas.py` | 구현 | 모든 API 스키마 (금액 문자열) |
| `api/instruments.py` | 구현 | 종목, 일봉, `GET /{id}/context` |
| `api/ingestion.py` | 구현 | 공급자 목록, 종목·일봉 수집, 수집 기록 |
| `api/events.py` | 구현 | `GET /api/v1/events`, `GET /api/v1/outbox/stats` |
| `api/research.py` | 구현 | `POST/GET /api/v1/backtests`, `POST/GET /api/v1/paper/accounts`, `POST /api/v1/paper/orders`, 계좌 주문 목록 |
| `evaluation/`, `expectations/`, `financials/`, `market_regime/`, `news_intelligence/`, `portfolio/`, `replay/`, `risk/`, `screening/`, `valuation/` | 미구현 | 각 `__init__.py`에 예정 역할 기재 |

### tests/
| 파일 | 역할 | 실행 조건 |
|---|---|---|
| `unit/test_normalization_and_quality.py` | 정규화·품질 검사 | 항상 |
| `unit/test_providers_and_instruments.py` | fixture·레지스트리·종목 규칙 | 항상 |
| `unit/test_indicators_events.py` | 지표, 이벤트 감지, outbox 대기, 이벤트 계약 키 일치 | 항상 |
| `unit/test_backtest_engine.py` | 다음날 체결·비용·세금·정수 수량·전략·지표 | 항상 |
| `contract/test_openapi_contract.py` | 계약 스냅샷 | 항상 |
| `integration/test_ingestion_api.py` | 종목·일봉 수집, as_of, 합성 제외, 부분 실패 | `ANALYTICS_TEST_DATABASE_URL` |
| `integration/test_research_api.py` | 이벤트·outbox·publisher, 백테스트, 모의 계좌·주문, Market Context | 〃 |
