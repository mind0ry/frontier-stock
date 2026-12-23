# 설계 결정

- 독립 서비스 및 DB 소유권 유지. 책임: 금융 데이터 수집·정규화·정량 분석·백테스트·모의투자. CORE에 종속되지 않으며 시점 및 데이터 품질 검증.
- 공통 개발 지침은 AGENTS.md, CLAUDE.md는 참조용.
- 계약 변경은 상위 docs/DECISIONS.md와 조율한다.
- 2026-12-22 analytics v1: instrument_id `<MIC>:<코드>`, 일봉 Postgres 저장(available_at 기준 as_of), 품질 error 제외·실행 기록, 합성 공급자 기본 제외·운영 비활성, 실제 공급자는 미검증 후보로만 등록. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 이벤트·outbox(계약 `contracts/events/market-event-v1.schema.json`), 백테스트 다음날 시가 체결·비용, 모의 체결 최근 종가±슬리피지·5일 초과 가격 거절. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 내부 인증, 워크포워드(학습 252봉·검증 63봉 기본, 조합 최대 50, kind=walk_forward). 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 replay(uuid5 event_id, 이벤트 계약 선택 필드 mode·replay_run_id·as_of, outbox payload). 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 다종목 백테스트, 전략 연결 모의 계좌·비교, 성과 지표, 장기 작업 큐·worker(마이그레이션 0005~0006). 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 정기 작업 일정·일일 파이프라인·모의 계좌 평가액 기록(마이그레이션 0007). 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 뉴스·공시 수집과 사건 묶음(마이그레이션 0008), KIS·OpenDART·RSS 어댑터, momentum·mean_reversion 전략. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 가격 조정(액면분할 등, 마이그레이션 0009)과 모의 계좌 수량 조정, 워크포워드 통계 보정, 대기열 지표. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 KIS 미국 종목·일봉, SEC EDGAR 공시, 일일 작업의 시장 기준 ETF 수집. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 재무 주요 계정(OpenDART·SEC), 경제지표(ECOS·FRED), 마이그레이션 0010·0011. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-23 공시 전략 v1은 일봉 공개 시각 기준의 유상증자 원결정으로 새 주문을 쉰다. OpenDART 범위 수집은 기존 실행 기록으로 추적한다. 세부 분류를 OpenAPI v1에 추가했다. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-23 자회사·종속회사의 유상증자는 공시 회사의 직접 증자와 구분한다. 기존 공개 분류는 유지하고 공시 회사 주식의 매매 신호에서는 제외한다.
- 2026-12-23 규칙 전략 재생은 한 작업에서 공통 기간·자본·일봉 출처를 쓰고 계좌 ID를 재시도에 재사용한다. 직접 적재한 파일의 시세는 명시한 백테스트·재생에서만 쓴다. OpenDART 주요계정만 적재하는 넓은 수집과 공시 이벤트를 발행하지 않는 저장 전용 수집을 지원한다. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-23 AI 포함 재생 비교 준비, 규칙 신호 조회, 출처 고정 context. 상세는 상위 `../docs/DECISIONS.md`.
