# 다음 작업

상태: 대기. 방식: 기능 개발 우선, 실행 못 한 테스트는 `docs/PROGRESS.md` §3에 등록. 사용자 할 일은 `docs/USER_ACTIONS.md`(기다리는 동안 아래 작업 진행).
통합 테스트는 2026-12-22에 모두 통과했다. 남은 확인 항목은 `docs/PROGRESS.md` §3.

## 0순위 — 사용자가 `.env`에 키를 넣은 뒤 (U3)
1. T35로 연결 점검 → 실패하면 출력된 오류 코드로 원인 수정. 키 값은 화면·문서·로그에 남기지 않는다.
2. T36~T38, T40~T42로 실제 국내·미국 공시·일봉·재무·경제지표 수집과 액면분할 처리를 확인. 이용 조건을 약관에서 확인해 `providers/{kis,opendart}.py`의 INFO와 위험 R34 갱신.
3. 정기 일정 제안값(사용자 확인 후 enabled=true): `daily_pipeline` provider=kis 평일 18:30(18:10 이전에는 당일 일봉이 없음), `ingest_news` provider=opendart 평일 12:00·18:00, `ingest_macro` provider=ecos·fred 매일 07:00, `ingest_financials` provider=opendart 매주 토요일.

## 1순위 — 분석 보강 (Phase 2~3)
키가 준비돼 있으면 위 검증이 먼저다. 아래는 하나씩 나눠서 한다.
1. **모의 계좌의 시장 비교** (R31, 외부 자료 불필요): `paper_trading/snapshots.py`의 평가액 기록에 기준 ETF(KODEX 200·SPY) 수익률을 추가. 기준 ETF 일봉은 `pipelines/daily.py`가 이미 함께 수집한다. 완료 조건: 같은 거래일끼리만 비교하고, ETF 자료가 없으면 비워 둔다.
2. **상장 주식 수 → 시가총액·PER·PBR** (R42): OpenDART 정기보고서의 주식 총수와 SEC companyfacts의 발행 주식 수가 후보(규격은 공식 문서에서 먼저 확인). `fundamentals/`에 시점 기준으로 저장하고, 액면분할 비율을 반영한 뒤 Market Context와 core `context/market_context.py`에 추가. PER에는 누적 이익이 아니라 최근 12개월 이익을 쓴다.
3. **배당 → 총수익률** (R38): 배당락일·지급액을 저장하고 백테스트·모의 계좌에 반영.

## 2순위 — 검색 품질
ONNX 임베딩을 기본값으로 전환하고 `reembed` 실행(T14), 한국어 검색 평가(T8).

## 3순위 — 운영 (Phase 5)
Restic 원격 백업, 서비스 토큰 교체 절차(R8).

## 후순위 — CEO 화면 (Phase 6)
초안 상태. 2026-12-22 사용자 지시로 나머지 기능을 먼저 한다. 재개할 때 T43부터.

## 사용자 확인이 필요한 작업 (확인 전 착수 금지) → `docs/USER_ACTIONS.md`
실제 AI 공급자(U4), Telegram(U5), 위험 한도 값(U6 — 정책 기능은 준비됨).

## 완료 조건 (공통)
기능·테스트 코드 작성, Windows에서 가능한 단위·계약 테스트 결과 기록, DB·Docker 검증은 테스트 대기 목록 등록, 문서(PROGRESS·STRUCTURE·DECISIONS) 갱신. 실제 주문·유료 호출 없음. 커밋은 사용자 요청 시.
