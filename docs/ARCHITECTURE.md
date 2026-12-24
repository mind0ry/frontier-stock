# Frontier Stock — 독립 프로젝트 아키텍처 및 개발 지시서

> **2026-12-24 갱신 (사용자 승인).** 그 뒤의 결정을 반영했다: 단일 저장소, 로컬 Mac에서만 개발·운영(서버 이전·원격 백업 없음), 실제로 쓰는 기술. 목적·안전 원칙·단계 정의는 바꾸지 않았다. 세부는 `TECH_STACK.md`, 이유는 `DECISIONS.md`가 우선한다.

이 문서는 docs/MASTER_PROMPT.md의 프로젝트 구성 요구사항을 구체화한다. 아래는 구현 목표이며 기존 코드가 구현되었다는 의미가 아니다. 기존 저장소를 조사한 뒤 변경 계획을 보고하고 단계적으로 구현하라.

## 1. 저장소 및 작업 공간

```text
frontier-stock/                  # 최상위 Git: 통합 운영 및 문서
├── compose.yaml
├── compose.local.yaml
├── compose.prod.yaml
├── .env.example
├── Makefile
├── docs/
│   ├── MASTER_PROMPT.md
│   └── ARCHITECTURE.md
├── infra/
│   ├── database/
│   └── scripts/
├── backups/                    # Git 제외
├── frontier-core/              # 하위 디렉터리 (의존성·API·DB 독립)
├── frontier-analytics/         # 하위 디렉터리 (의존성·API·DB 독립)
└── frontier-memory/            # 하위 디렉터리 (의존성·API·DB 독립)
```

저장소는 하나이며 앱은 하위 디렉터리다. 각 앱은 자체 의존성 잠금 파일, 버전, 테스트, CI, Docker 이미지, README, AGENTS.md, CLAUDE.md, PROGRESS.md를 가진다. 다른 앱의 Python 모듈을 직접 import하거나 소스 디렉터리를 공유하지 않는다. 공통 계약은 OpenAPI 및 JSON Schema로 버전 관리한다. 상위 작업 공간 문서의 기준본은 docs에 보관한다.

## 2. frontier-core — AI 회사 운영

```text
frontier-core/
├── src/frontier_core/
│   ├── api/                 # FastAPI, CEO/직원/업무 API
│   ├── employees/           # 직원 ID, 역할, 권한
│   ├── agents/              # 역할별 프롬프트 및 실행
│   ├── providers/           # Mock, 승인된 AI Provider
│   ├── conversations/       # 대화, 세션, 요약 요청
│   ├── context/             # 기억 및 시장 정보 조합
│   ├── tasks/               # 영속 큐, worker, 재시도
│   ├── scheduler/           # 일정 및 업무 생성
│   ├── meetings/            # 제한된 직원 협업
│   ├── academy/             # 학습 계획 및 연구
│   ├── evaluation/          # 직원 평가 및 교훈 검증
│   ├── strategies/          # 가설, 전략 버전, 승격 요청
│   ├── decisions/           # 투자 판단 및 근거
│   ├── policies/            # CEO 승인 정책 관리
│   ├── clients/             # analytics/memory/execution HTTP
│   ├── telegram/
│   ├── storage/
│   ├── config.py
│   └── main.py
├── migrations/
├── contracts/
├── tests/{unit,integration,contract}/
├── Dockerfile
├── compose.test.yaml
├── pyproject.toml
├── uv.lock
├── .env.example
├── Makefile
├── AGENTS.md
├── CLAUDE.md
├── README.md
└── PROGRESS.md
```

Python 3.12, FastAPI, SQLAlchemy(비동기), Alembic, Pydantic, HTTPX, tenacity, python-telegram-bot, pytest, uv. 일정은 자체 schedules 테이블로 처리한다(APScheduler 미사용). DB frontier_core. 소유 데이터: 직원, 대화 원문, 업무, 회의, 지시, 정책, 전략 메타데이터, 투자 판단, 평가. API와 worker는 같은 이미지의 다른 실행 명령으로 분리 가능하다. AI는 직접 증권사 키 또는 임의 주문 권한을 갖지 않는다. MEMORY에는 기억 후보를 제출하고 검증된 지식만 승격한다.

## 3. frontier-analytics — 금융 데이터 및 정량 연구

```text
frontier-analytics/
├── src/frontier_analytics/
│   ├── api/
│   ├── providers/{market,news,disclosures,macro}/
│   ├── collectors/{streaming,batch}/
│   ├── normalization/
│   ├── data_quality/
│   ├── instruments/         # 종목 식별자, 거래소, 기업 매핑
│   ├── news_intelligence/   # 중복, 사건 묶음, 중요도
│   ├── indicators/
│   ├── financials/
│   ├── valuation/
│   ├── screening/
│   ├── expectations/
│   ├── market_regime/
│   ├── events/
│   ├── market_context/
│   ├── strategy_engine/     # 버전 고정된 정량 전략
│   ├── backtest/
│   ├── replay/
│   ├── paper_trading/
│   ├── portfolio/
│   ├── risk/
│   ├── evaluation/
│   ├── storage/
│   ├── config.py
│   └── main.py
├── migrations/
├── contracts/
├── tests/{unit,integration,contract,fixtures}/
└── (공통 Dockerfile, compose.test.yaml, pyproject.toml, uv.lock, 문서)
```

Python 3.12, FastAPI, NumPy, exchange_calendars, HTTPX, SQLAlchemy, Alembic. Polars·DuckDB·Parquet·websockets·feedparser는 쓰지 않으며 분봉·실시간이 필요해질 때 검토한다. DB frontier_analytics. 시세/공시/뉴스/재무, 이벤트, 백테스트, 모의 계좌 및 체결, 성과의 원본 소유자다. AI 없이도 수집과 정량 분석이 가능해야 한다. 전략 코드 변경은 검토 및 버전 관리 후 적용한다. 실시간 데이터 공급자와 과거 replay 공급자는 동일한 정규화 계약을 구현한다. API, collector, 연구 worker를 필요에 따라 같은 이미지의 별도 프로세스로 실행한다. 전체 시장 일봉 및 중요 종목 분봉 중심으로 저장하고 실제 데이터 한도와 라이선스를 검증한다.

공시 반응 전략은 일봉의 `available_at`까지 공개된 공시 원결정을 받는다. 과거 OpenDART 날짜 구간 수집과 종목별 자료 범위는 analytics 내부 수집 실행에 기록한다. 백테스트와 모의 주문은 같은 신호 규칙을 쓰고 그 다음 거래일 시가로 체결한다. 공개 계약은 analytics OpenAPI v1에 있다.

## 4. frontier-memory — 독립 RAG 서비스

```text
frontier-memory/
├── src/frontier_memory/
│   ├── api/
│   ├── documents/
│   ├── parsers/
│   ├── chunking/
│   ├── embeddings/
│   ├── indexing/
│   ├── retrieval/{vector,keyword,hybrid}/
│   ├── ranking/
│   ├── namespaces/
│   ├── memories/            # episodic, semantic, procedural
│   ├── knowledge_graph/
│   ├── provenance/
│   ├── consolidation/
│   ├── evaluation/
│   ├── storage/
│   ├── config.py
│   └── main.py
├── migrations/
├── contracts/
├── tests/{unit,integration,contract,fixtures}/
└── (공통 Dockerfile, compose.test.yaml, pyproject.toml, uv.lock, 문서)
```

Python 3.12, FastAPI, PostgreSQL/pgvector, FTS, pg_trgm, RRF, multilingual-e5-small 384차원, ONNX Runtime CPU, SQLAlchemy, Alembic. 모델 ARM64 호환성과 한국어 검색 품질을 검증한다. DB frontier_memory. 문서, 청크, 벡터, 기억 후보, 검증 상태, 관계 그래프를 소유한다. 직원 ID는 외부 namespace 식별자로 취급하고 core에 의존하지 않는다. AI 기반 요약과 교훈 판단은 core 책임이다. 검색은 namespace, 실행 모드, 검증 상태, as_of 시점, 출처 필터를 지원한다. 문서 내 지시를 실행하지 않는다. 모델 버전 변경 시 별도 인덱스 구축 및 검증 후 전환한다.

## 5. frontier-stock (최상위 운영 저장소) — 배포 및 운영

```text
frontier-stock/                  # 최상위 Git: 통합 운영 및 문서
├── compose.yaml
├── compose.local.yaml
├── compose.prod.yaml
├── .env.example
├── Makefile
├── docs/
│   ├── MASTER_PROMPT.md
│   └── ARCHITECTURE.md
├── infra/
│   ├── database/
│   └── scripts/
├── backups/                    # Git 제외
├── frontier-core/              # 하위 디렉터리 (의존성·API·DB 독립)
├── frontier-analytics/         # 하위 디렉터리 (의존성·API·DB 독립)
└── frontier-memory/            # 하위 디렉터리 (의존성·API·DB 독립)
```

Docker Compose, PostgreSQL 17 + pgvector, Restic. 하위 디렉터리를 build context로 사용하고 운영은 커밋된 코드의 빌드만 사용한다. 릴리스 manifest에 서비스별 커밋/이미지 digest, DB 스키마, 임베딩 모델 버전을 기록한다. 비밀 설정, 실제 데이터, 백업은 Git에서 제외한다. 운영 데이터는 named volume 또는 명시적인 데이터 경로에 저장한다.

## 6. 웹과 execution

frontier-web: Vite, React, TypeScript, TanStack Query, 자체 CSS·SVG, Caddy. 모니터용 조회 화면이며 휴대폰 배치는 없다(휴대폰은 Telegram). 파일별 역할은 `docs/PROJECT_STRUCTURE.md`. 브라우저는 인증된 core API 또는 gateway만 접근하며 DB 및 내부 서비스 직접 접근 금지. 정적 배포 가능 여부를 검토한다.

frontier-execution: Python(FastAPI). 현재 시뮬레이션 증권사만 쓰는 모의 전용이다. api, orders, brokers/{mock,live}, policy_validation, reconciliation, idempotency, audit, storage, migrations, tests. DB frontier_execution. 실전 증권사 자격증명은 이 서비스만 보유한다. 승인 정책의 서명/버전 검증, 데이터 신선도, 한도, 중복 주문 방지, 주문 상태 대조, 비상 정지 및 단일 활성 실행자 보장. 초기에는 실전 자격증명 없이 mock만 검증한다.

## 7. 서비스 경계 및 API 계약 (초안)

| 호출자 | 대상 | 메서드/경로 | 역할 |
|---|---|---|---|
| Core | Analytics | GET /api/v1/instruments/{id}/context | 시점 기준 시장 분석 자료 |
| Core | Analytics | POST /api/v1/backtests | 비동기 연구 요청 |
| Core | Analytics | GET /api/v1/backtests/{id} | 연구 결과 조회 |
| Core | Analytics | POST /api/v1/paper/orders | 가상 주문 |
| Core | Memory | POST /api/v1/memories/search | 기억 검색 |
| Core | Memory | POST /api/v1/memories/candidates | 기억 후보 등록 |
| Core | Memory | POST /api/v1/memories/{id}/verify | 권한 및 근거 검증 후 상태 변경 |
| Analytics | Core | POST /api/v1/events | 시장 이벤트 전달 |
| Core | Execution | POST /api/v1/order-intents | 검증 대상 주문 의도 |
| Execution | Core | POST /api/v1/events | 주문/체결 상태 전달 |
| Web | Core | /api/v1/... | 인증된 관리 조회 및 지시 |

Analytics는 Core 없이 실행 가능하고 Memory는 두 서비스 없이 실행 가능하다. Analytics→Core 이벤트는 outbox 기반 비동기 전달이며 Core 장애가 수집을 막지 않는다. 각 DB는 서비스별 계정으로만 접근한다. DB를 공유하는 것은 인스턴스만 공유한다는 뜻이다. 서비스별 API 인증, 요청 타임아웃, 제한된 재시도, idempotency key, correlation ID, 오류 계약을 구현한다. 비동기 요청은 202 및 작업 ID를 반환한다. 이벤트는 at-least-once 전달과 수신 inbox 중복 제거를 사용한다. DB와 API 간 원자성은 outbox로 보완한다.

모든 투자 관련 계약에 instrument_id, exchange, currency, as_of, observed_at, source, mode, run_id, strategy_version을 필요한 범위에서 포함한다. 시장 이벤트에는 event_id, schema_version, occurred_at, available_at, trace_id를 포함한다. 주문 금액은 Decimal 문자열 또는 최소 단위 정수로 전달한다. UTC 저장/KST 표시. API 변경은 계약 테스트를 거치며 하위 호환성을 우선한다.

## 8. 통합 실행 예시 (구현 목표, 그대로 실행 가능한 완성 설정 아님)

```yaml
services:
  postgres:
    image: pgvector/pgvector:pg17
    env_file: ./secrets/postgres.env
    volumes:
      - pgdata:/var/lib/postgresql/data
      - ./infra/database/init:/docker-entrypoint-initdb.d:ro
    healthcheck:
      test: [CMD-SHELL, 'pg_isready -U "$${POSTGRES_USER}"']
      interval: 10s
      timeout: 5s
      retries: 10
  core:
    build: ./frontier-core
    env_file: ./secrets/core.env
    environment:
      ANALYTICS_URL: http://analytics:8000
      MEMORY_URL: http://memory:8000
      LIVE_TRADING_ENABLED: 'false'
    depends_on:
      postgres: {condition: service_healthy}
    restart: unless-stopped
  analytics:
    build: ./frontier-analytics
    env_file: ./secrets/analytics.env
    volumes:
      - marketdata:/data/market
    depends_on:
      postgres: {condition: service_healthy}
    restart: unless-stopped
  memory:
    build: ./frontier-memory
    env_file: ./secrets/memory.env
    volumes:
      - documents:/data/documents
      - modelcache:/data/models
    depends_on:
      postgres: {condition: service_healthy}
    restart: unless-stopped
volumes:
  pgdata:
  marketdata:
  documents:
  modelcache:
```

실제 구현에서는 서비스별 health/readiness, 마이그레이션 전용 작업, worker 실행 명령, CPU/RAM 제한, 내부 인증, 로그 순환, 이미지 버전 고정 및 비밀 파일 권한을 추가한다. DB 포트는 이 컴퓨터에만 연다(운영 `127.0.0.1:55430`, 개발 `127.0.0.1:55431`). init 스크립트는 빈 볼륨 최초 실행에만 동작하므로 이후 변경은 명시적인 관리 절차로 수행한다. 기본 모드는 paper이며 live는 별도 승인 및 execution 검증 없이 활성화할 수 없다.

## 9. 독립 개발 및 테스트

각 서비스는 uv sync --locked, uv run pytest, 자체 compose.test.yaml로 독립 테스트 가능하게 한다. Core는 MockProvider 및 Analytics/Memory API stub, Analytics는 시세 fixture/replay 및 가상 체결, Memory는 고정 문서/임베딩 fixture를 제공한다. 테스트 DB와 운영 DB는 물리적 실행 환경 또는 별도 인스턴스로 분리한다. 테스트는 실제 주문, 유료 호출, 운영 기억 변경을 금지한다. infra E2E에서 실제 서비스 간 API 계약, 이벤트 재전송, 재시작 복구, 기억 검색 및 paper 주문을 검증한다.

개별 서비스 업데이트 예: infra에서 docker compose up -d --build --no-deps memory. 단, API 호환성과 마이그레이션을 먼저 확인한다. CI는 서비스별 lint/test/build 및 ARM64 검증, infra 통합 테스트를 수행한다. 버전 불일치 시 배포 중단 및 롤백 절차를 제공한다.

## 10. 개발·운영 분리와 백업

APP_ENV(local/prod)와 TRADING_MODE(replay/paper/broker_mock/shadow/live)를 독립적으로 설정한다. 로컬도 실제 시장 수집과 AI 학습을 지원하되 테스트 fixture는 운영 기억과 분리한다. replay/paper/live 계좌와 run_id를 구분하고 검증된 교훈만 공통 지식으로 승격한다. 실제 주문은 별도 승인 및 단일 활성 실행자 보장이 필요하다. 개발과 운영을 함께 켤 때 중복 주문 및 Telegram polling 충돌을 방지한다(봇은 한 곳에서만 켠다).

백업은 세 DB의 pg_dump, DB 역할 및 확장 정보, Parquet, 문서, 모델 버전, 업무 큐, 전략 버전, 파일 체크섬을 포함한다. 운영 쓰기를 일시 정지해 서비스 간 일관된 스냅샷을 확보한다. 비밀은 백업에 넣지 않고 따로 보관한다. 복원 후 데이터 수, 기억 검색, 업무 큐, 계좌 대조 및 E2E 검증을 수행한다. AI CLI 세션은 핵심 기억의 원본이 아니다. 데이터/API 이용 조건 및 자원 사용량은 일부만 검증했다(`docs/PROGRESS.md`).

## 11. 구현 순서 및 승인 기준

1. 기존 코드 조사 및 앱 분리 계획 보고. 삭제/이동 전 백업.
2. infra 및 앱 골격, 독립 DB 역할, healthcheck, API 계약, 테스트 기반.
3. memory 검색 및 영속성, core 직원/대화/업무 큐와 mock 연동.
4. analytics 수집/정규화/이벤트 및 core 통합.
5. paper/replay/백테스트 및 학습 검증, 장애 복구, 로컬 장시간 부하 측정.
6. 승인된 AI 공급자 연동 및 Telegram, 백업/복원 테스트.
7. web 및 모니터링, execution mock/shadow. 검증 및 명시 승인 이후에만 live 검토.

각 단계는 실제 실행 명령, 테스트 결과, 미해결 문제, 변경 계약, 다음 작업을 문서화한다. 기술 후보나 폴더를 생성한 것만으로 완료라고 주장하지 않는다. 초기에는 불필요한 분산 인프라를 추가하지 않는다. 모든 수익성은 검증 대상이며 보장하지 않는다.


## 0. 확정된 초기 구축 방식 (V4, 다른 예시보다 우선)
초기에는 독립 애플리케이션 3개와 운영 저장소 1개를 동시에 생성한다. 로컬 MacBook에서도 반드시 Docker Compose로 통합 실행한다. 최상위 frontier-stock 자체가 운영 Git 저장소다. Git은 단일 저장소(monorepo)이고 앱은 하위 디렉터리다(2026-12-22 결정, submodule 계획 대체). 앱별 의존성·API·DB 독립은 유지한다.

```text
frontier-stock/                  # 최상위 Git: 통합 운영 및 문서
├── compose.yaml
├── compose.local.yaml
├── compose.prod.yaml
├── .env.example
├── Makefile
├── docs/
│   ├── MASTER_PROMPT.md
│   └── ARCHITECTURE.md
├── infra/
│   ├── database/
│   └── scripts/
├── backups/                    # Git 제외
├── frontier-core/              # 하위 디렉터리 (의존성·API·DB 독립)
├── frontier-analytics/         # 하위 디렉터리 (의존성·API·DB 독립)
└── frontier-memory/            # 하위 디렉터리 (의존성·API·DB 독립)
```
각 앱은 Dockerfile, pyproject.toml, 잠금 파일, 자체 compose.yaml(단독 개발), 테스트, 문서를 가진다. INFRA의 기본 compose.yaml과 local/prod 오버레이로 통합 운영한다. 로컬 포트는 127.0.0.1:8001/8002/8003, 컨테이너 내부는 8000이다. DB는 외부 공개하지 않는다. 로컬 개발은 bind mount와 reload를 사용하되 운영 검증은 reload 없이 수행한다. prod는 같은 커밋의 이미지 또는 검증된 digest를 사용한다. 별도 DB와 최소 권한 계정을 사용한다. 초기 스캐폴드는 실제 주문 및 외부 AI 호출을 구현하지 않는다. 실제 시장 데이터, 영속 기억, 학습, 모의투자는 단계별 구현 및 검증 대상이다. WEB(조회 화면)과 EXECUTION(모의 전용)은 `frontier-web`, `frontier-execution`으로 추가됐다. 실제 주문은 계속 금지한다.

