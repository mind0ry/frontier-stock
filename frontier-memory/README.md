# frontier-memory

범용 RAG 및 장기 기억. 기억 API v1, 개발용 hash와 multilingual-e5-small ONNX 임베딩을 지원한다.

기본 `auto`는 첫 사용 때 모델 파일과 다운로드 manifest가 있으면 ONNX를 선택하고, 준비 전에는 hash를 사용한다. 통합 Compose에서 `MEMORY_EMBEDDING_BACKEND`로 선택을 고정할 수 있다. 단독 개발에서는 `EMBEDDING_BACKEND`를 쓴다.

기존 DB를 전환하려면 모델 볼륨에 `python -m frontier_memory.embeddings.download`로 모델을 준비한다. 검색과 등록을 잠시 멈춘 상태에서 동일 볼륨과 DB를 보는 일회성 컨테이너로 `EMBEDDING_BACKEND=onnx python -m frontier_memory.reembed`를 실행한다. 재임베딩이 끝나면 memory를 재시작하고 검색 응답의 `embedding_model`을 확인한다. 모델별 벡터를 섞지 않으므로 전환 중에는 일부 자료가 키워드로만 검색될 수 있다.

한국어 평가는 전용 테스트 DB와 내려받은 모델 경로를 사용한다. `MEMORY_TEST_DATABASE_URL`과 `MEMORY_TEST_MODEL_DIR`를 지정한 뒤 `uv run --locked pytest -q -s tests/integration/test_korean_search_quality.py`를 실행하면 검색 순위와 지연을 출력한다.

## API (계약: contracts/openapi-v1.json)
- `POST /api/v1/memories/candidates` — 기억 후보 등록 (`Idempotency-Key` 헤더 지원)
- `POST /api/v1/memories/search` — 하이브리드 검색 (namespace 필수, 기본 verified만, `as_of` 시점 필터, `point_in_time=true`면 그 시점의 상태로 검색)
- `GET /api/v1/memories/{id}` — 단건 조회
- `POST /api/v1/memories/{id}/verify` — 상태 변경 (verified/rejected/superseded, 이력 보존)
- `GET /api/v1/memories?status=&namespace=&mode=` — 목록 (검증 대기 후보 조회 등)
- `POST /api/v1/documents`, `GET /api/v1/documents[/{id}]`, `POST /api/v1/documents/search` — 문서 수집(텍스트·HTML·PDF)·청크 검색 (결과는 untrusted). 큰 문서는 `POST /documents?defer_embedding=true`로 등록하면 202로 바로 답하고 임베딩은 뒤에서 채운다. 진행은 단건 조회의 `pending_chunks`

인증: `/api/`는 `Authorization: Bearer $MEMORY_API_TOKEN` 필요 (단독 compose는 AUTH_DISABLED).

단독 개발: `docker compose up -d --build` (통합 환경과 동시 실행하지 말 것).
테스트: `uv run pytest` (통합 테스트: `docker compose --profile test up -d --wait test-db` 후 `MEMORY_TEST_DATABASE_URL=postgresql://test:test@127.0.0.1:55432/test uv run pytest`). 마이그레이션: `uv run alembic upgrade head`. API: http://localhost:8003/docs.

## AI 개발 인수인계
Codex와 Claude Code 모두 AGENTS.md 및 PROGRESS.md, NEXT_TASK.md, HANDOFF.md, DECISIONS.md를 사용한다. 작업 종료 전 갱신한다.
