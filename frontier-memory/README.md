# frontier-memory

범용 RAG 및 장기 기억. 기억 API v1, 임베딩(개발용 hash / multilingual-e5-small ONNX) 구현됨(검증 대기).

임베딩 모델: `python -m frontier_memory.embeddings.download` → `EMBEDDING_BACKEND=onnx` → `python -m frontier_memory.reembed`.

## API (계약: contracts/openapi-v1.json)
- `POST /api/v1/memories/candidates` — 기억 후보 등록 (`Idempotency-Key` 헤더 지원)
- `POST /api/v1/memories/search` — 하이브리드 검색 (namespace 필수, 기본 verified만, `as_of` 시점 필터)
- `GET /api/v1/memories/{id}` — 단건 조회
- `POST /api/v1/memories/{id}/verify` — 상태 변경 (verified/rejected/superseded, 이력 보존)
- `GET /api/v1/memories?status=&namespace=&mode=` — 목록 (검증 대기 후보 조회 등)
- `POST /api/v1/documents`, `GET /api/v1/documents[/{id}]`, `POST /api/v1/documents/search` — 문서 수집(텍스트·HTML·PDF)·청크 검색 (결과는 untrusted)

인증: `/api/`는 `Authorization: Bearer $MEMORY_API_TOKEN` 필요 (단독 compose는 AUTH_DISABLED).

단독 개발: `docker compose up -d --build` (통합 환경과 동시 실행하지 말 것).
테스트: `uv run pytest` (통합 테스트: `docker compose --profile test up -d --wait test-db` 후 `MEMORY_TEST_DATABASE_URL=postgresql://test:test@127.0.0.1:55432/test uv run pytest`). 마이그레이션: `uv run alembic upgrade head`. API: http://localhost:8003/docs.

## AI 개발 인수인계
Codex와 Claude Code 모두 AGENTS.md 및 PROGRESS.md, NEXT_TASK.md, HANDOFF.md, DECISIONS.md를 사용한다. 작업 종료 전 갱신한다.
