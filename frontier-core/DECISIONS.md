# 설계 결정

- 독립 서비스 및 DB 소유권 유지. 책임: AI 직원, 업무 큐, 대화, 학습, 투자 판단 및 Telegram. 분석/기억은 API로 요청하며 실제 주문 금지.
- 공통 개발 지침은 AGENTS.md, CLAUDE.md는 참조용.
- 계약 변경은 상위 docs/DECISIONS.md와 조율한다.
- 2026-12-22 core v1: 직원 5명(catalog 기준, 주문 권한 없음), 메시지 원문 불변·순번 잠금·멱등, AI 공급자 mock만, memory 검색 컨텍스트(장애 시 폴백), 비동기 DB. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 업무 큐: 자체 SKIP LOCKED 큐(깊이 3, 직원별 대기 50, 토큰 한도), 이벤트 수신 중복 제거→업무, 투자 판단 paper 전용·독립 검토 필수. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 내부 인증(Bearer, 미설정 503), 학습 루프 1단계(memory_outbox, mock 결과 mode=dev). 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 기억 후보 승인/거절(ceo·memory:verify, dev 승격 금지), replay 업무(run_mode·as_of, 기억 검색 as_of 제한), 업무 실행 기억 컨텍스트. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 제한된 직원 회의, CEO 승인 정책·risk.paper 한도(마이그레이션 0005~0006). 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 업무 참고 자료(문서·지식 그래프), 투자 판단 사후 평가(마이그레이션 0007). 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 공시·뉴스 이벤트 유형 수신(계약 v1 확장). 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 판단 평가에 액면분할 반영, 대기열 지표. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 판단 평가에 시장 대비 초과 수익률 추가(마이그레이션 0008). 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 업무 프롬프트에 시세·재무·경제지표 첨부, CEO 조회 전용 로그인과 조회 대행 API. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-23 AI 포함 재생 비교와 판단 계좌 연결의 재생 범위(마이그레이션 0013). 상세는 상위 `../docs/DECISIONS.md`.
