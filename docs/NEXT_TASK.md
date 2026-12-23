# 다음 작업

상태: 대기. 방식: 기능 개발 우선, 실행 못 한 테스트는 `docs/PROGRESS.md` §3에 등록. 사용자 할 일은 `docs/USER_ACTIONS.md`(기다리는 동안 아래 작업 진행).
2026-12-22 Mac에서 모의 계좌 시장 ETF, 가치평가·현금배당, ONNX 검색 품질과 ARM64 빌드, Restic 로컬 왕복을 검증했다. SEC 공시·재무와 주식 수는 실제 응답으로 확인했다. 남은 검증은 `docs/PROGRESS.md` §3.
서비스 토큰 교체와 빈 PostgreSQL 볼륨 첫 기동도 검증했다. OpenDART 키는 2026-12-23 Mac에서 연결을 확인했다. KIS 키는 사용자의 계좌 개설 제한 해제 후 점검한다.

## 방향 (2026-12-23 사용자와 정함)
**실제 수집과 규칙 매매를 먼저, AI 모델은 나중.** 실제 AI 어댑터는 U4가 정해질 때까지 만들지 않는다. 판단 계좌 연결(`/decisions/routes`)도 켜지 않는다.

## 최우선 — 국내 전 종목 자료와 기억 쌓기 (사용자 지시, 2026-12-23)
`DATA_GO_KR_API_KEY`(USER_ACTIONS 0번)가 들어오면 운영에서 순서대로 한다.
1. `python -m frontier_analytics.check_providers --env-file ../.env --provider data_go_kr`로 연결 확인. 응답 형식은 공식 명세로 만들었고 실제 응답은 아직 보지 못했다.
2. `make up`으로 키 반영 → `ingest_market_bars` 실행. 삼성전자·분할 종목 몇 개를 거래소 자료와 대조하고 `price_adjustments`의 비정상 비율을 확인한다.
3. 종목 마스터가 채워지면 `ingest_news`(provider=opendart, 1년 이하 구간, `publish_events=false`)로 2020년 이후 전 종목 공시를 받는다. OpenDART 하루 호출 한도를 넘지 않게 나눈다.
4. `pattern_study` 실행 → 결과를 사용자에게 설명 → 승인받은 규칙만 기억으로 승격.
5. 매일 14시 `ingest_market_bars` 일정 등록(사용자 확인 후).
6. 이후 개발: 확인된 규칙으로 전 종목에서 골라 사는 모의 계좌(앞으로의 실시간 성적 확인), 미국 전 종목(Alpaca), 실제 AI 연결(U4).

## 0순위 — OpenDART·메모리 자료 확대
1. 2026-12-23 Mac 영속 DB에 국내 30종목과 미국 8종목을 적재했다. 다음 확대에서는 OpenDART `ingest_financials`의 `include_share_counts=false`로 전체 후보의 주요계정부터 수집하고, 시가총액·가치평가에 쓸 선별 종목은 기본 설정으로 유통 주식 수를 보강한다. 작업당 종목 입력은 최대 200개다.
2. 공시를 모을 때 `ingest_news`의 `publish_events=false`로 분석 업무를 만들지 않고 저장할 수 있다. 이어 `python3 infra/scripts/seed_dart_memory.py --provider <opendart|sec_edgar> <종목ID...>`로 공용 자료를 채운다. 미국 종목의 공식 CIK는 종목 마스터의 `external_ids.sec_edgar`에 넣는다. 운영은 이 Mac에서 한다. 자동 수집 시간표는 사용자 확인 후, `make mac-install`(U7)로 잠자기 방지를 켠 다음 활성화한다.

## KIS와 경제지표 키가 준비되면 (U3)
1. KIS는 T35 → 종목 수집 → 일봉 1년치 → 비교 계좌 만들기 순서로 진행한다. 국내·미국 일봉과 ETF·분할(T37·T38·T40), 실제 일봉을 연결한 공시 전략(T48 매매 단계)을 확인한다.
   비교 계좌는 같은 자본·같은 시작일로 만든다: 지수(`buy_and_hold`, 시장 ETF 한 종목, 그룹 미지정), 규칙(`momentum` 등, `comparison_group=quant`). `data_source=kis`, `allow_synthetic=false`. 종목과 자본은 사용자가 정한다.
2. 경제지표는 ECOS·FRED 중 설정된 공급자부터 T42를 진행한다. 각 키는 `--provider`로 해당 공급자만 지정해서 점검한다. 키 값은 화면·문서·로그에 남기지 않는다.
3. 정기 일정 제안값(사용자 확인 후 enabled=true): `daily_pipeline` provider=kis 평일 18:30, calendar=XKRX(18:10 이전에는 당일 일봉이 없음), `ingest_news` provider=opendart 평일 12:00·18:00 및 `lookback_days=3`(월요일에 금요일부터 다시 수집), `ingest_macro` provider=ecos·fred 매일 07:00, `ingest_financials` provider=opendart 매주 토요일.

## 1순위 — 키 없이 진행할 작업
1. **실제 시세로 재생 비교 검증** (Phase 3). 사용 권한이 있는 일봉 CSV가 필요하다(대상 종목과 시장 ETF `XKRX:069500` 또는 `ARCX:SPY`를 한 파일에). `frontier_analytics.import_prices`로 적재한 뒤 나온 `data_source`로 core `POST /api/v1/replay-comparisons`를 실행한다. 완료 조건: 네 계좌가 모두 만들어지고 `failures`가 0이며, 체결가가 원본 CSV의 다음 거래일 시가와 맞는다. AI는 mock이므로 AI 계좌의 수익률은 해석하지 않는다.
   - CSV를 기다리는 동안의 개발 후보: 장기 기억 추가·직원 협업 비교군(`ai_memory`, `ai_team`).
   - 시세를 정기 수집하는 실시간 PAPER는 시세 공급자 키가 필요하다.
2. **T46** 실제 모델로 지연 임베딩 확인.
3. **증권사 모의 API 어댑터** (Phase 7)는 KIS 모의투자 키(U3)와 사용자 확인 뒤에 한다. 같은 `Broker` 인터페이스로 추가한다. ETF·ETN 호가 단위는 거래소 규정 원문을 확인한 뒤 추가한다.

공시 반응 규칙 전략 `capital_raise_pause` v1과 과거 수집은 구현했다. 키 없이 재현하는 검증은 `docs/PROGRESS.md` 세션 로그에, 실제 자료 검증은 T48에 있다.

execution 코드를 고치면 `python infra/tests/execution_e2e.py`를 다시 실행한다. worker 강제 종료 복구(T18, T29)는 2026-12-23에 완료했다. 큐·worker 코드를 고치면 `python infra/tests/worker_recovery.py`를 다시 실행한다.

## 2순위 — 배당 실자료 (Phase 2~3)
공식 출처에서 배당락일·지급일·주당액이 모두 확인되는 종목으로 T44를 수행한다. 함께 제공하는 공급자를 확인한 뒤 자동 수집을 추가하고, 시장 ETF 총수익은 배당 자료의 범위가 확인된 뒤 다룬다.

## 3순위 — 원격 보관 (Phase 5)
Restic 목적지 선택(U8) 후 실제 목적지에서 T45 보관·복구 검증을 수행한다.

## 보류 — CEO 화면·모니터링 (Phase 6)
2026-12-23 사용자 지시로 보류하고 기능 개발을 먼저 한다. 조회 화면 6개는 가짜 데이터로 확인했다. 재개할 때 T43(통합 실행, 어두운 모드, 모의 주문 화면의 휴대폰 폭)부터.

## 사용자 확인이 필요한 작업 (확인 전 착수 금지) → `docs/USER_ACTIONS.md`
실제 AI 공급자(U4, 보류), Telegram(U5), 위험 한도 값(U6 — 정책 기능은 준비됨).

Telegram 봇 토큰은 공식 API 연결을 확인했다. 사용자가 봇 개인 대화에서 `/start`를 보낸 뒤 `python3 infra/scripts/check_telegram.py`를 재실행한다. 본인 숫자 ID가 `.env`의 `TELEGRAM_ALLOWED_USER_ID`에 들어가면 인증부터 검증하고, long polling과 명령 핸들러는 별도 작업으로 진행한다.

### U4를 다시 꺼낼 때 (2026-12-23 공식 문서 확인 내용)
- 개인 구독 로그인을 프로그램에 연결하지 않는다. 소비자 약관(한국어판)이 증권 거래 용도와 허용되지 않은 자동 접속을 금지한다. Max 등에 포함된 월 API 크레딧은 별개이며 Pro에는 없다.
- **아직 읽지 않음:** 상업용 약관. 사용 정책에는 개인별 투자 추천을 자격 있는 사람이 검토해야 한다는 조항이 있고, 본인 계좌의 개인 연구에 해당하는지는 적혀 있지 않다. 결제 전에 확인한다.
- 학습 종료: Opus 5.6·Sonnet 5.6 2026-10, Haiku 5.5 2026-06, Sonnet 5 2026-01. 과거 재생에는 종료일이 이른 모델이 맞다. 결제 시점에 가격과 함께 다시 확인한다.
- 어댑터 조건: 월 한도가 없으면 호출하지 않는다. 한도에 닿으면 멈춘다. 웹 검색은 쓰지 않는다. 라이브러리는 공식 `anthropic` SDK를 쓰고 TECH_STACK에 기록한다.

## 완료 조건 (공통)
기능·테스트 코드 작성, Windows에서 가능한 단위·계약 테스트 결과 기록, DB·Docker 검증은 테스트 대기 목록 등록, 문서(PROGRESS·STRUCTURE·DECISIONS) 갱신. 실제 주문·유료 호출 없음. 커밋은 사용자 요청 시.
