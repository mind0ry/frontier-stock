# frontier-execution

주문 의도를 받아 위험 규칙으로 검증하고, 통과한 주문을 증권사에 보내 체결을 장부에 반영한다. **지금은 모의 전용이다.** 외부로 주문을 보내는 코드가 없고 `LIVE_TRADING_ENABLED=true`면 시작하지 않는다.

## 계좌 모드
- `broker_mock`: 프로세스 안의 시뮬레이션 증권사로 보낸다. 최근 종가±슬리피지로 즉시 전량 체결하며, 지정가가 불리하면 미체결로 남긴다. 증권사의 모의 API가 아니다.
- `shadow`: 검증 결과만 `shadowed`로 남기고 보내지 않는다. 실제 계좌 읽기는 연결되어 있지 않다.

## API (계약: contracts/openapi-v1.json)
- `POST /api/v1/order-intents` (`Idempotency-Key` 필수), `GET /order-intents[/{id}]`, `POST /order-intents/{id}/cancel`
- `POST /api/v1/accounts`, `GET /accounts[/{id}]`, `POST /accounts/{id}/unblock`(CEO, 장부가 일치할 때만)
- `POST /api/v1/risk-policies`, `GET /risk-policies/active?currency=` — 승인된 정책이 없으면 모든 주문을 거절한다. `max_volume_ratio`·`max_total_loss`는 선택 한도로, 비우면 적용하지 않는다
- `GET/PUT /api/v1/kill-switch`, `GET /api/v1/audit`
- `/health`, `/ready`, `/metrics`, `/api/v1/status`

`actor`·`approved_by`는 호출자가 적은 값이다. 서비스 토큰을 가진 쪽을 믿는 구조이며 사용자 인증을 대신하지 않는다.

## 실행
- 통합: 최상위에서 `bash infra/scripts/bootstrap.sh .env.dev` 후 `docker compose --env-file .env.dev -f compose.yaml -f compose.local.yaml --profile execution up -d --build` → http://localhost:8004/docs
- 전송은 `python -m frontier_execution.worker`(통합의 `execution-worker`)가 한다. 결과는 `python -m frontier_execution.outbox_worker`(`execution-outbox`)가 core에 알린다. 단독 compose에는 worker, outbox와 analytics가 없어 API 확인만 할 수 있다.
- 테스트: `docker compose --profile test up -d --wait test-db` 후 `EXECUTION_TEST_DATABASE_URL=postgresql://test:test@127.0.0.1:55435/test uv run pytest`
- 전체 흐름: 최상위에서 `python infra/tests/execution_e2e.py`

## AI 개발 인수인계
AGENTS.md, PROGRESS.md, NEXT_TASK.md, HANDOFF.md, DECISIONS.md를 사용한다. 파일별 역할은 `../docs/PROJECT_STRUCTURE.md`.
