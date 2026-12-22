# frontier-analytics

금융 데이터 및 정량 분석. 수집 파이프라인(정규화→품질 검사→저장→이벤트 감지→outbox), Market Context, 백테스트, 모의투자 구현됨(검증 대기). 현재 공급자는 합성 데이터(fixture)뿐이며 실제 시장 데이터는 미수집.

## API (계약: contracts/openapi-v1.json)
- `GET /api/v1/instruments?q=&exchange=`, `GET/PUT /api/v1/instruments/{instrument_id}` — 종목 마스터 (`XKRX:005930` 형식)
- `GET /api/v1/instruments/{instrument_id}/bars/daily?start=&end=&as_of=&include_synthetic=` — 일봉 (합성 데이터 기본 제외, 금액은 문자열)
- `GET /api/v1/providers` — 공급자 목록 (구현 여부·이용 조건 검증 여부)
- `POST /api/v1/ingestion/instruments`, `POST /api/v1/ingestion/daily-bars`, `GET /api/v1/ingestion/runs/{id}` — 수집 실행·기록
- `GET /api/v1/news` — 뉴스·공시 목록 (수집은 `POST /api/v1/jobs` kind=ingest_news)
- `python -m frontier_analytics.check_providers` — 실제 공급자 키 점검 (`.env.example`의 KIS·OpenDART·RSS 항목)
- `GET /api/v1/instruments/{instrument_id}/context?as_of=` — 시점 기준 Market Context
- `GET /api/v1/events`, `GET /api/v1/outbox/stats` — 감지 이벤트, core 전달 상태
- `POST /api/v1/backtests`, `GET /api/v1/backtests/{id}` — 단일 종목 일봉 백테스트 (sma_cross v1, buy_and_hold 벤치마크)
- `POST /api/v1/backtests/walk-forward` — 워크포워드 검증 (학습 구간 파라미터 선택 → 미사용 구간 검증)
- `POST/GET /api/v1/paper/accounts`, `POST /api/v1/paper/orders`, `GET /api/v1/paper/accounts/{id}/orders` — 모의투자 (실제 주문 아님)
- `POST /api/v1/replay/runs`, `GET /api/v1/replay/runs/{id}` — 과거 이벤트 재생 (core에 가상 시각 업무 생성)
- `/health`, `/ready`, `/metrics`, `/api/v1/status`

인증: `/api/`는 `Authorization: Bearer $ANALYTICS_API_TOKEN` 필요 (단독 compose는 AUTH_DISABLED).

이벤트 계약: `contracts/events/market-event-v1.schema.json`. outbox publisher: `python -m frontier_analytics.outbox_worker` (통합 compose의 `analytics-outbox`). 장기 작업: `POST /api/v1/jobs`(202)로 등록하고 `python -m frontier_analytics.job_worker`(통합 compose의 `analytics-worker`)가 실행한다.

단독 개발: `docker compose up -d --build` (통합 환경과 동시 실행하지 말 것).
테스트: `uv run pytest` (통합: `docker compose --profile test up -d --wait test-db` 후 `ANALYTICS_TEST_DATABASE_URL=postgresql://test:test@localhost:55434/test uv run pytest`). 마이그레이션: `uv run alembic upgrade head`. API: http://localhost:8002/docs.

## AI 개발 인수인계
Codex와 Claude Code 모두 AGENTS.md 및 PROGRESS.md, NEXT_TASK.md, HANDOFF.md, DECISIONS.md를 사용한다. 작업 종료 전 갱신한다. 파일별 역할은 `../docs/PROJECT_STRUCTURE.md`.
