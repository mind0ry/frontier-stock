# 설계 결정

- 독립 서비스 및 DB 소유권 유지. 책임: 범용 RAG, 임베딩, 기억 저장/검색, 지식 그래프. 출처·검증 상태·namespace·모델 버전 보존. CORE에 종속되지 않는다.
- 공통 개발 지침은 AGENTS.md, CLAUDE.md는 참조용.
- 계약 변경은 상위 docs/DECISIONS.md와 조율한다.
- 2026-12-22 기억 API v1: 상태 전이(candidate→verified|rejected, verified→superseded), Idempotency-Key 멱등, 검색 기본 verified·namespace 필수·as_of 시점 필터, 한글 bigram 색인, 개발용 HashEmbedder. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 임베딩: ONNX e5-small(query:/passage:, 평균 풀링, model_name에 모델 해시), 기본값은 검증 전까지 hash. 상세는 상위 `../docs/DECISIONS.md`.
