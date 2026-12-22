# 다음 작업

상태: 대기. 방식: 기능 개발 우선, 실행 못 한 테스트는 `docs/PROGRESS.md` §3에 등록. 사용자 할 일은 `docs/USER_ACTIONS.md`(기다리는 동안 아래 작업 진행).
2026-12-22 Mac에서 모의 계좌 시장 ETF, 가치평가·현금배당, ONNX 검색 품질과 ARM64 빌드, Restic 로컬 왕복을 검증했다. SEC 공시·재무와 주식 수는 실제 응답으로 확인했다. 남은 검증은 `docs/PROGRESS.md` §3.
서비스 토큰 교체와 빈 PostgreSQL 볼륨 첫 기동도 검증했다. 사용자가 새 키를 입력하고 알려주면 해당 공급자 점검부터 진행한다.

## 0순위 — KIS·OpenDART·경제지표 키가 준비될 때 (U3)
1. T35로 연결 점검. `--provider kis` 또는 `--provider opendart`를 붙이면 공급자별로 실행한다. 키 값은 화면·문서·로그에 남기지 않는다.
2. T36~T38, T40~T42의 남은 KIS·OpenDART·ECOS·FRED 실데이터 수집을 확인한다. OpenDART는 공시·재무와 유통 주식 수, KIS는 국내·미국 일봉과 ETF·분할을 확인한다. 이용 조건 확인 후 `ProviderInfo`와 위험 R34를 갱신한다.
3. 정기 일정 제안값(사용자 확인 후 enabled=true): `daily_pipeline` provider=kis 평일 18:30(18:10 이전에는 당일 일봉이 없음), `ingest_news` provider=opendart 평일 12:00·18:00, `ingest_macro` provider=ecos·fred 매일 07:00, `ingest_financials` provider=opendart 매주 토요일.

## 1순위 — 키 없이 진행할 운영 보강 (Phase 5)
**업무 worker 강제 종료 복구** (T18, T29). 임시 Compose 프로젝트에서 core와 analytics worker가 처리 중 중단될 때, 업무 임대 만료와 재실행·최종 상태를 확인한다.

## 2순위 — 배당 실자료 (Phase 2~3)
공식 출처에서 배당락일·지급일·주당액이 모두 확인되는 종목으로 T44를 수행한다. 함께 제공하는 공급자를 확인한 뒤 자동 수집을 추가하고, 시장 ETF 총수익은 배당 자료의 범위가 확인된 뒤 다룬다.

## 3순위 — 원격 보관 (Phase 5)
Restic 목적지 선택(U8) 후 실제 목적지에서 T45 보관·복구 검증을 수행한다.

## 후순위 — CEO 화면 (Phase 6)
초안 상태. 2026-12-22 사용자 지시로 나머지 기능을 먼저 한다. 재개할 때 T43부터.

## 사용자 확인이 필요한 작업 (확인 전 착수 금지) → `docs/USER_ACTIONS.md`
실제 AI 공급자(U4), Telegram(U5), 위험 한도 값(U6 — 정책 기능은 준비됨).

Telegram 봇 토큰은 공식 API 연결을 확인했다. 사용자가 봇 개인 대화에서 `/start`를 보낸 뒤 `python3 infra/scripts/check_telegram.py`를 재실행한다. 본인 숫자 ID가 `.env`의 `TELEGRAM_ALLOWED_USER_ID`에 들어가면 인증부터 검증하고, long polling과 명령 핸들러는 별도 작업으로 진행한다.

## 완료 조건 (공통)
기능·테스트 코드 작성, Windows에서 가능한 단위·계약 테스트 결과 기록, DB·Docker 검증은 테스트 대기 목록 등록, 문서(PROGRESS·STRUCTURE·DECISIONS) 갱신. 실제 주문·유료 호출 없음. 커밋은 사용자 요청 시.
