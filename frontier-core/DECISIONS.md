# 설계 결정

- 독립 서비스 및 DB 소유권 유지. 책임: AI 직원, 업무 큐, 대화, 학습, 투자 판단 및 Telegram. 분석/기억은 API로 요청하며 실제 주문 금지.
- 공통 개발 지침은 AGENTS.md, CLAUDE.md는 참조용.
- 계약 변경은 상위 docs/DECISIONS.md와 조율한다.
- 2026-12-22 core v1: 직원 5명(catalog 기준, 주문 권한 없음), 메시지 원문 불변·순번 잠금·멱등, AI 공급자 mock만, memory 검색 컨텍스트(장애 시 폴백), 비동기 DB. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 업무 큐: 자체 SKIP LOCKED 큐(깊이 3, 직원별 대기 50, 토큰 한도), 이벤트 수신 중복 제거→업무, 투자 판단 paper 전용·독립 검토 필수. 상세는 상위 `../docs/DECISIONS.md`.
