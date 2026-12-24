# frontier-core

AI 직원 및 업무 조정. 직원 5명·대화·업무 큐·worker·정기 일정·이벤트 수신·투자 판단(paper·execution 모의 계좌) 구현됨(검증 대기). 실제 AI 호출·실제 주문 없음.

## API (계약: contracts/openapi-v1.json)
- `GET /api/v1/employees`, `GET /api/v1/employees/{id}` — AI 직원 5명 (cio, market-analyst, company-analyst, risk-manager, strategy-researcher)
- `POST /api/v1/conversations`, `GET /api/v1/conversations`, `GET /api/v1/conversations/{id}` — 직원별 대화
- `POST /api/v1/conversations/{id}/messages` — CEO 메시지 전송 → 직원(MockProvider) 응답 (`Idempotency-Key` 지원)
- `GET /api/v1/conversations/{id}/messages?after_seq=` — 메시지 목록
- `POST/GET /api/v1/tasks`, `GET /api/v1/tasks/{id}`, `POST /api/v1/tasks/{id}/cancel` — 업무 큐 (`Idempotency-Key`, `dedupe_key`)
- `GET /api/v1/schedules`, `PATCH /api/v1/schedules/{id}` — 정기 업무 (기본 비활성)
- `POST /api/v1/events` — analytics 시장 이벤트 수신 (event_id 중복 제거 → 업무 생성)
- `POST/GET /api/v1/decisions`, `GET /{id}`, `POST /{id}/review`, `POST /{id}/execute` — 투자 판단 → 독립 리스크 검토 → 모의 주문. `mode=execution`이면 frontier-execution에 주문 의도를 보내고 결과는 이벤트로 받는다
- `POST /api/v1/tasks`의 `kind=decision` + `decision {instrument_id, paper_account_id}` — AI 답변을 검증해 투자 판단 제안으로 저장
- `GET /api/v1/decisions/routes`, `PUT /routes/{account_id}` — 이벤트 분석을 이 모의 계좌의 판단으로 이어 간다(`auto_execute`는 재생 계좌만)
- `POST/GET /api/v1/replay-comparisons`, `GET /{id}`, `POST /{id}/cancel` — 지수·정량·AI·정량+AI를 같은 과거 구간에서 비교 (`Idempotency-Key`)
- `GET /api/v1/learning/lessons` — 복기에서 나온 교훈과 다른 기간에서 재확인한 결과
- `POST /api/v1/learning/pattern-studies/{id}/memories` — analytics 모의 매매 연구에서 재확인된 규칙을 공용 기억 후보로 등록
- `GET /api/v1/market/paper-comparison` — 비교 그룹 평가에 계좌별 AI 토큰 사용량을 붙여 준다(`replay=true`면 과거 재생 계좌)
- `GET /api/v1/market/execution` — CEO 화면용 모의 주문 현황(계좌·주문·긴급 정지). execution이 꺼져 있으면 `available=false`
- `GET /api/v1/learning/outbox/stats` — 업무 결과 → memory 기억 후보 전달 상태
- `GET /api/v1/learning/candidates`, `POST /api/v1/learning/candidates/{memory_id}/approve|reject` — 기억 후보 검증 (CEO·risk-manager, dev 승격 금지)
- `/health`, `/ready`, `/metrics`, `/api/v1/status`

인증: `/api/`는 `Authorization: Bearer $CORE_API_TOKEN` 필요 (단독 compose는 AUTH_DISABLED).

worker: `python -m frontier_core.worker` (compose의 `worker`/`core-worker` 서비스).

화면의 제어 API: `/api/v1/control` (알림 설정, 자동 일정 켜고 끄기, 정해 둔 작업 실행, 전 종목·단타 모의 계좌 만들기, 출금 예정·입출금 기록, 제어 기록). 화면 로그인은 이 경로에서만, `X-Frontier-Control: 1` 헤더와 함께 바꿀 수 있다.

Telegram 봇: `python -m frontier_core.telegram.bot` (통합 Compose의 `core-telegram`, 선택 프로필 `telegram`). 허용된 사용자 한 명에게만 답한다. 조회(`/status`, `/accounts`, `/holdings`, `/decisions`, `/report`, `/week`, `/results`)와 질문·업무 지시·회의 요청, 모의 계좌의 출금 예정 금액과 입출금 기록(`/withdraw` 또는 평소 말투, 말투는 되물은 뒤 실행)만 하며 주문·승인 요청은 없다. 설정은 `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID`, `TELEGRAM_REPORT_TIME`, `CORE_URL`, `API_TOKEN`.

### AI 포함 재생 비교

```json
{"currency": "KRW", "start": "2025-01-01", "end": "2025-12-30", "data_source": "csv-...", "initial_cash": "10000000",
 "instrument_ids": ["XKRX:005930"], "strategy": "momentum", "max_events": 50}
```

worker가 이벤트를 하나씩 처리한다. `next_event`/`events_total`이 진행 상황이고, 끝나면 `result.comparison`에 계좌별 성과와 AI 사용량, `result.failures`에 실패 수가 들어간다. 이벤트마다 AI 호출이 최소 3번 든다. 기간은 최대 400일이고 합성 시세는 `allow_synthetic=true`가 필요하다. 같은 출처에 시장 ETF 일봉이 없으면 지수 계좌는 빠진다.

단독 개발: `docker compose up -d --build` (통합 환경과 동시 실행하지 말 것, 단독 실행 시 memory 연동 꺼짐).
테스트: `uv run pytest` (통합: `docker compose --profile test up -d --wait test-db` 후 `CORE_TEST_DATABASE_URL=postgresql://test:test@127.0.0.1:55433/test uv run pytest`). 마이그레이션: `uv run alembic upgrade head`. API: http://localhost:8001/docs.

## AI 개발 인수인계
Codex와 Claude Code 모두 AGENTS.md 및 PROGRESS.md, NEXT_TASK.md, HANDOFF.md, DECISIONS.md를 사용한다. 작업 종료 전 갱신한다. 파일별 역할은 `../docs/PROJECT_STRUCTURE.md`.
