# 진행 상황

> 상위 작업 공간이 있으면 전체 현황·테스트 대기 목록은 `../docs/PROGRESS.md`가 원본이다.

## 현재 상태 (2026-12-22) — 진행률 약 35%
- 구현됨(검증 대기): 종목 마스터, 일봉 정규화·품질·저장·as_of 조회, 공급자 레지스트리·합성 공급자(충격일 포함), 배치 수집, 이벤트 감지(가격 급변·거래량 급증)·outbox·publisher, Market Context, 단일 종목 백테스트(sma_cross v1, 벤치마크, 비용), 모의 계좌·주문.
- 마이그레이션 0001~0002, uv.lock, compose(migrate·test-db 55434), 계약 파일(OpenAPI + 이벤트 JSON Schema), JSON 로그·/metrics.
- 미구현: 실제 공급자(사용자 확인 필요), 뉴스·공시, replay·워크포워드·다종목, 정기 수집, 장기 작업 비동기화, 내부 인증.

## 테스트
- Windows 임시 venv: `pytest -q` → 31 passed, 11 skipped(통합). ruff 통과. alembic 오프라인 SQL 정상.
- 대기: 통합 42개 전체, 이벤트 E2E·성능 → 상위 PROGRESS §3 T12~T13, T16~T17, T19~T20.

## 이력
- 2026-12-22 Claude Code: 이벤트·outbox, Market Context, 백테스트, 모의투자.
- 2026-12-22 Claude Code: 종목·일봉 수집 틀, 합성 공급자, 관측성.
- 초기: API 및 모듈 골격 생성.
