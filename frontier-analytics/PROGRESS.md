# 진행 상황

> 상위 작업 공간이 있으면 전체 현황·테스트 대기 목록은 `../docs/PROGRESS.md`가 원본이다.

## 현재 상태 (2026-12-22) — 진행률 약 85%
- 구현됨(검증 대기): 종목 마스터, 일봉 정규화·품질·저장·as_of 조회, 공급자 레지스트리·합성 공급자(충격일 포함), 배치 수집, 이벤트 감지(가격 급변·거래량 급증)·outbox·publisher, Market Context, 단일 종목 백테스트(sma_cross v1, 벤치마크, 비용), 모의 계좌·주문.
- 구현됨(검증 대기): 내부 토큰 인증(outbox→core 토큰 포함), 워크포워드 검증.
- 마이그레이션 0001~0003, uv.lock, compose(migrate·test-db 55434), 계약 파일(OpenAPI + 이벤트 JSON Schema), JSON 로그·/metrics.
- 시장 상태(`/market-regime`)·스크리닝(`/screener`)·백테스트 상태별 성과 구현 (2026-12-23).
- 미구현: 배당 자동 수집, 장중 시세.

- 구현됨(검증 대기): replay 실행(과거 이벤트 재발행, 이벤트 계약 선택 필드).
- 구현됨(검증 대기): 다종목 백테스트, 전략 연결 모의 계좌·비교, 성과 지표, 장기 작업 큐·worker(마이그레이션 0005~0006).
- 구현됨(검증 대기): 정기 작업 일정·일일 파이프라인·모의 계좌 평가액 기록(마이그레이션 0007).
- 구현됨(검증 대기): 뉴스·공시 수집과 사건 묶음(마이그레이션 0008), KIS·OpenDART·RSS 어댑터, momentum·mean_reversion 전략.
- 구현됨(검증 대기): 가격 조정(액면분할 등, 마이그레이션 0009)과 모의 계좌 수량 조정, 워크포워드 통계 보정, 대기열 지표.
- 구현됨(검증 대기): KIS 미국 종목·일봉, SEC EDGAR 공시, 일일 작업의 시장 기준 ETF 수집.
- 구현됨(검증 대기): 재무 주요 계정(OpenDART·SEC), 경제지표(ECOS·FRED), 마이그레이션 0010·0011.

- 구현됨(실제 자료 검증 대기): 문장 속 종목 찾기, 전 종목 규칙 계좌 `market_pick` v1(상위 T51).

## 테스트
- 2026-12-24 Claude Code (Windows, 임시 PostgreSQL 16): 통합 포함 227 passed(스키마 분리·연구 조건 추가 뒤). 2,600종목 가짜 일봉에서 한 번 고르는 데 5.7초.
- 2026-12-23 Claude Code (Mac): AI 포함 재생 비교의 계좌·이벤트 준비, 규칙 신호 조회, context 출처 고정. 통합 포함 193 passed.
- 2026-12-23 Mac Docker: `pytest -q` 189개, `ruff check .`, OpenAPI v1 및 `replay_e2e.py`·`worker_recovery.py` 통과. 규칙 전략 재생 재시도·출처 고정, CSV 멱등·분할·일반 조회 분리를 확인했다. 실제 OpenDART·SEC 공시 7,776건과 재무 453건을 저장했다.
- 2026-12-23 Mac Docker: `pytest -q` 184개와 `ruff check .` 통과. 실제 OpenDART 국내 8종목 공시·재무를 로컬 DB에 저장했고 최근 공시 재수집에서 중복 행과 이벤트가 생기지 않았다. 자회사·종속회사 증자 제목의 모회사 신호 제외를 단위 테스트로 확인했다.
- 2026-12-23 Mac Docker, 통합·OpenAPI 계약 포함 184 passed. `ruff check .`, Alembic 오프라인 SQL, 별도 Compose의 `replay_e2e.py` 통과. 실제 KIS·OpenDART 자료는 상위 T48 대기.
- 2026-12-22 Windows Docker, 통합 포함: 140 passed. 위의 "검증 대기"는 이 확인 이전 표기이며 남은 항목은 상위 PROGRESS §3.
- Windows 임시 venv: `pytest -q` → 116 passed, 24 skipped(통합). ruff 통과. alembic 오프라인 SQL 정상.
- 대기: 통합 포함 140개 전체, 워크포워드(T23), 이벤트 E2E·성능 → 상위 PROGRESS §3 T12~T13, T16~T17, T19~T20.

## 이력
- 2026-12-23 Codex: `capital_raise_pause` v1, 공시 세부 분류·OpenDART 날짜 구간 수집·수집 누락 경고. 단일·다종목·워크포워드 백테스트와 재생 모의 계좌 확인.
- 2026-12-23 Claude Code: 과거 재생 전용 모의 계좌(마이그레이션 0018). 통합 포함 175 passed.
- 2026-12-23 Claude Code: 다음 장 시가 체결, 비교 그룹 평가(마이그레이션 0017), 부분 체결(0016). 통합 포함 173 passed.
- 2026-12-23 Claude Code: 거래일 조회 API. 통합 포함 159 passed.
- 2026-12-23 Claude Code: 거래소 달력(일정 휴장일 제외, 누락 거래일 경고, 마이그레이션 0015). 통합 포함 158 passed.
- 2026-12-23 Claude Code: 만료된 임대의 연장·저장 차단 회귀 테스트, 강제 종료 복구 확인. 통합 포함 145 passed.
- 2026-12-22 Claude Code: 재무 주요 계정(OpenDART·SEC), 경제지표(ECOS·FRED), 마이그레이션 0010·0011.
- 2026-12-22 Claude Code: KIS 미국 종목·일봉, SEC EDGAR 공시, 일일 작업의 시장 기준 ETF 수집.
- 2026-12-22 Claude Code: 가격 조정(액면분할 등, 마이그레이션 0009)과 모의 계좌 수량 조정, 워크포워드 통계 보정, 대기열 지표.
- 2026-12-22 Claude Code: 뉴스·공시 수집과 사건 묶음(마이그레이션 0008), KIS·OpenDART·RSS 어댑터, momentum·mean_reversion 전략.
- 2026-12-22 Claude Code: 정기 작업 일정·일일 파이프라인·모의 계좌 평가액 기록(마이그레이션 0007).
- 2026-12-22 Claude Code: 다종목 백테스트, 전략 연결 모의 계좌·비교, 성과 지표, 장기 작업 큐·worker(마이그레이션 0005~0006).
- 2026-12-22 Claude Code: 학습 루프 2단계·문서·replay 관련 기능 추가.
- 2026-12-22 Claude Code: 내부 인증, 워크포워드.
- 2026-12-22 Claude Code: 이벤트·outbox, Market Context, 백테스트, 모의투자.
- 2026-12-22 Claude Code: 종목·일봉 수집 틀, 합성 공급자, 관측성.
- 초기: API 및 모듈 골격 생성.
