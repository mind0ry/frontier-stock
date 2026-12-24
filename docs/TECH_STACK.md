# 기술 스택 결정 (v1, 2026-12-22)

상태: **확정 (2026-12-22), 사용자 이의 시 수정**. MASTER_PROMPT/ARCHITECTURE의 "기술 스택 후보"를 실제 선택으로 좁힌 문서다. 불일치 시 이 문서가 우선한다.
정확한 버전은 문서에 고정하지 않고 각 앱의 `uv.lock`이 원본이다. ARM64(맥 M3) 호환성은 "확인 필요" 표시 항목을 맥에서 검증한다.

## 선택 기준
1. **제약**: 맥 M3 16GB, 추가 운영비 0원, Docker Compose 단일 호스트, 1인 + AI 에이전트 교대 개발.
2. **원칙**: 인프라 구성 요소 최소화(Postgres 하나로 큐·검색·그래프 처리), 세 앱 같은 기본 도구 사용(에이전트가 저장소를 옮겨 다녀도 같은 관례), 프레임워크보다 얇은 자체 추상화(투자 도메인 규칙을 숨기지 않게).

---

## 1. 공통 기반 (core / analytics / memory)

| 영역 | 선택 | 이유 / 대안 |
|---|---|---|
| 언어 | Python 3.12 | onnxruntime·polars 등 ARM64 휠이 가장 안정적인 버전. 3.13은 Phase 5 이후 재검토 |
| 패키지/잠금 | **uv** + `uv.lock` | 빠르고 플랫폼 공통 잠금. Docker에서 `uv sync --locked` |
| 웹 API | FastAPI + Pydantic v2 | OpenAPI 자동 생성 → 계약 파일로 사용 |
| 설정 | pydantic-settings | 환경변수 검증 |
| DB 접근 | SQLAlchemy 2.0 + psycopg 3 | memory/analytics는 **동기** 세션(CPU 작업 위주, 단순), core는 **비동기** 세션(Telegram·HTTP·AI 대기 위주) |
| 마이그레이션 | Alembic | 앱별 독립, Compose의 1회성 `*-migrate` 서비스로 실행. 설정은 `pyproject.toml [tool.alembic]`(alembic.ini는 Windows cp949에서 한글 주석을 못 읽음) |
| 서비스 간 HTTP | httpx + tenacity | 타임아웃·제한 재시도·idempotency key |
| 로그 | 표준 logging + JSON 포맷터 (`observability.py`) | 요청 ID 포함. structlog는 필요해지면 도입 |
| 지표 | prometheus-client (`/metrics`) | VictoriaMetrics가 수집 |
| 작업 큐/스케줄 | **자체 Postgres 큐** (`FOR UPDATE SKIP LOCKED` + 임대 만료) + schedules 테이블 | 2026-12-22 procrastinate에서 변경: 도메인 규칙(비용 한도·깊이·임대)을 직접 관리, 의존성 축소. Redis·Celery 불필요 |
| 품질 도구 | ruff(lint+format), pytest, mypy(점진 적용) | |
| 계약 | FastAPI OpenAPI를 `contracts/openapi-v1.json`로 커밋 + 스냅샷 계약 테스트 | 이벤트 페이로드는 JSON Schema |
| 컨테이너 | `python:3.12-slim` + uv, 비root 사용자, multi-arch(buildx) | |

## 2. frontier-core — AI 직원·업무·판단

| 영역 | 선택 | 비고 |
|---|---|---|
| AI 호출 | **자체 `AIProvider` 인터페이스** + MockProvider 우선. 출력은 Pydantic 모델로 구조화 검증 | LangChain/LangGraph 미사용(추상화가 두껍고 버전 변동 큼). 실제 공급자(Anthropic/OpenAI API, CLI)는 이용 조건·비용 확인 후 **사용자 승인** |
| 업무 큐 | 도메인 `tasks` 테이블(직원·우선순위·비용 한도·상태·임대) + 자체 worker(`python -m frontier_core.worker`) | 동시 실행 1개부터 |
| 스케줄 | `schedules` 테이블(요일·현지 시각·시간대) + worker 반복 확인 | 별도 스케줄러 프로세스 불필요 |
| Telegram | python-telegram-bot (async, long polling) | 허용 사용자 ID 목록. 운영·개발 동시 polling 금지 |
| 프롬프트 | 저장소 내 버전 관리 파일(역할별) | 프롬프트 버전을 판단 기록에 저장 |

## 3. frontier-analytics — 데이터·정량·백테스트·모의투자

| 영역 | 선택 | 비고 |
|---|---|---|
| 데이터프레임 | **NumPy** (전 종목 행렬 계산). Polars는 아직 쓰지 않는다 | pandas는 외부 라이브러리 경계에서만 |
| 시계열 저장 | 일봉·메타·이벤트·계좌·outbox는 **Postgres**, 분봉·틱 등 대용량은 **Parquet**(시장/날짜 파티션) + **DuckDB**(둘 다 아직 미사용) | 일봉 규모(연 수백만 행)는 Postgres로 충분 (2026-12-22 결정) |
| 지표 계산 | 표준 라이브러리·NumPy로 직접 구현 | TA-Lib은 C 의존성으로 ARM 빌드 부담 |
| 거래소 일정 | exchange_calendars 4.13 (XKRX, XNYS) | 2026-12-23 도입. pandas·numpy를 함께 설치하며 `instruments/calendar.py`에서만 사용 |
| 행렬 계산 | numpy 2.5 | 2026-12-23 직접 의존성으로 명시(이전에는 exchange_calendars가 함께 설치). `pattern_research`에서만 사용 |
| 공급자 어댑터 | **httpx로 직접 구현**한 Provider 인터페이스(실시간·replay 동일 계약) | KIS Open API, OpenDART, SEC EDGAR, FRED, ECOS. FinanceDataReader/yfinance는 연구용 과거 데이터에 한정(이용 조건 확인 필요) |
| 실시간 | 미구현. 도입 시 websockets (별도 collector 프로세스) | |
| 뉴스 | 표준 라이브러리로 RSS 파싱·제목 유사도 계산 (feedparser·rapidfuzz·datasketch는 필요해지면 도입) | 본문 저장은 라이선스 확인 범위 내 |
| 백테스트/replay/paper | **자체 이벤트 기반 엔진**(가상 시계 공유) + NumPy 행렬 연구 | 같은 전략 코드가 replay/paper에서 동작해야 하므로. backtrader(정체), vectorbt(오픈소스판 제한)는 제외. nautilus_trader는 규모가 커질 때 재검토 |
| 금액 | `Decimal` / 최소 단위 정수 | float 금지 |

## 4. frontier-memory — RAG·기억·지식 그래프

| 영역 | 선택 | 비고 |
|---|---|---|
| 저장/벡터 | PostgreSQL 17 + **pgvector (HNSW, cosine)** | 별도 벡터 DB 없음 |
| 키워드 검색 | Postgres FTS(`simple`) + **pg_trgm** | |
| 한국어 토큰화 | **앱 측 문자 bigram**(한글) + 단어(영문·숫자)로 만든 `search_text`를 tsvector로 저장 | Postgres에 한국어 파서가 없음. DB 확장(textsearch_ko, pg_bigm)은 이미지 커스텀 필요. **kiwipiepy는 0.26.0까지 Linux ARM64 휠이 없어 보류**(2026-12-22 PyPI 확인). 검색 품질 평가 후 형태소 분석 재검토 |
| 결합 | RRF (k=60) | |
| 임베딩 | **multilingual-e5-small (384차원), onnxruntime CPU + HF tokenizers** (코드 구현, 모델 실검증 대기) | 비교 평가 후보: multilingual-e5-base, bge-m3(품질↑, RAM·속도 부담). 모델 버전별 인덱스 |
| 재순위(reranker) | 초기 미도입 | 검색 품질 평가 후 결정 |
| 문서 파싱 | pypdf(PDF), trafilatura(HTML), lxml(DART XML) | PyMuPDF는 AGPL이라 기본 제외 |
| 지식 그래프 | Postgres `nodes`/`edges` 테이블 + 재귀 CTE | Neo4j/Apache AGE는 필요 입증 전 미도입 |

## 5. frontier-stock (최상위 운영)

| 영역 | 선택 | 비고 |
|---|---|---|
| 오케스트레이션 | Docker Compose (local/prod 오버레이) | |
| DB 이미지 | `pgvector/pgvector:pg17` 기반으로 초기화 파일을 포함해 빌드 → 운영 전 **버전 태그 고정**(예: `0.8.x-pg17`) | Compose healthcheck는 TCP 접속과 세 DB·vector 확장 존재를 확인 |
| 외부 접속 | **Tailscale** (사설망) | 공개 포트 없음. 리버스 프록시가 필요해지면 Caddy(설정 단순, TLS 자동) |
| 백업 | pg_dump + **Restic** (외장 디스크, 선택) | 원격 저장소는 쓰지 않는다 |
| 모니터링 | VictoriaMetrics single + vmalert + Grafana + node-exporter (`compose.monitoring.yaml`), cAdvisor는 필요 시 | 로그는 Docker json-file 순환 |
| 비밀 | `.env`(권한 600, Git 제외) (운영 `.env`, 개발 `.env.dev`) | |
| CI | GitHub Actions (lint/test/build) | private 저장소 무료 분량·ARM64 러너 조건 확인 필요. 불가 시 맥에서 buildx |
| Git 구성 | 단일 저장소(monorepo) `mind0ry/frontier-stock` | submodule 계획을 대체 (DECISIONS) |

## 6. 웹과 execution (구현됨)

| 저장소 | 선택 | 비고 |
|---|---|---|
| frontier-web | **Vite + React + TypeScript** SPA, TanStack Query, 자체 CSS·SVG, Caddy | 1인용 내부 화면이라 SSR이 필요 없어 Next.js 대신 정적 빌드. core API만 호출. Router·Tailwind/shadcn·ECharts는 필요해지면 추가 |
| frontier-execution | **Python** (FastAPI, 같은 공통 기반) | 언어를 통일해 에이전트 교대 개발 부담 감소. 성능 문제가 입증되면 Go 재검토 |

## 7. 도입하지 않는 것 (필요성 입증 전)
Kafka, Redis, Celery, Kubernetes, Elasticsearch/OpenSearch, Neo4j, 별도 벡터 DB, LangChain/LangGraph, TA-Lib.

## 8. 기존 문서 대비 변경점
- APScheduler → 자체 Postgres 큐 + schedules 테이블 (procrastinate 검토 후 미채택)
- Nginx → 기본 미사용(Tailscale), 필요 시 Caddy
- Next.js → Vite + React SPA
- execution 언어 미정 → Python
- 한국어 검색: 앱 측 한글 bigram 토큰화 추가 (kiwipiepy는 ARM64 휠 부재로 보류)
- 추가: uv 잠금, ruff, prometheus-client, tenacity, exchange_calendars, pypdf, trafilatura
- 일봉 저장: Parquet → Postgres (분봉·틱만 Parquet)
- 로그: structlog → 표준 logging JSON 포맷터
