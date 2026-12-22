# 설계 결정

- 독립 서비스 및 DB 소유권 유지. 책임: 금융 데이터 수집·정규화·정량 분석·백테스트·모의투자. CORE에 종속되지 않으며 시점 및 데이터 품질 검증.
- 공통 개발 지침은 AGENTS.md, CLAUDE.md는 참조용.
- 계약 변경은 상위 docs/DECISIONS.md와 조율한다.
- 2026-12-22 analytics v1: instrument_id `<MIC>:<코드>`, 일봉 Postgres 저장(available_at 기준 as_of), 품질 error 제외·실행 기록, 합성 공급자 기본 제외·운영 비활성, 실제 공급자는 미검증 후보로만 등록. 상세는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 이벤트·outbox(계약 `contracts/events/market-event-v1.schema.json`), 백테스트 다음날 시가 체결·비용, 모의 체결 최근 종가±슬리피지·5일 초과 가격 거절. 상세는 상위 `../docs/DECISIONS.md`.
