# 다음 작업

상태: 대기. 방식: 기능 개발 우선, 실행 못 한 테스트는 `docs/PROGRESS.md` §3에 등록. 사용자 할 일은 `docs/USER_ACTIONS.md`(기다리는 동안 아래 작업 진행).
2026-12-22 Mac에서 모의 계좌 시장 ETF, 가치평가·현금배당, ONNX 검색 품질과 ARM64 빌드, Restic 로컬 왕복을 검증했다. SEC 공시·재무와 주식 수는 실제 응답으로 확인했다. 남은 검증은 `docs/PROGRESS.md` §3.
서비스 토큰 교체와 빈 PostgreSQL 볼륨 첫 기동도 검증했다. 사용자가 새 키를 입력하고 알려주면 해당 공급자 점검부터 진행한다.

## 방향 (2026-12-23 사용자와 정함)
**실제 수집과 규칙 매매를 먼저, AI 모델은 나중.** 실제 AI 어댑터는 U4가 정해질 때까지 만들지 않는다. 판단 계좌 연결(`/decisions/routes`)도 켜지 않는다.

## 0순위 — KIS·OpenDART·경제지표 키가 준비될 때 (U3)
0. 순서: 키 점검(T35) → `bash infra/scripts/backup.sh` → 최신 코드로 `up -d --build`(사용자 허락 뒤) → 종목 수집 → 일봉 1년치 → 공시 → 비교 계좌 만들기 → 정기 일정(사용자 확인 뒤).
   비교 계좌는 같은 자본·같은 시작일로 만든다: 지수(`buy_and_hold`, 시장 ETF 한 종목, 그룹 미지정), 규칙(`momentum` 등, `comparison_group=quant`). `data_source=kis`, `allow_synthetic=false`. 종목과 자본은 사용자가 정한다.
1. T35로 연결 점검. `--provider kis` 또는 `--provider opendart`를 붙이면 공급자별로 실행한다. 키 값은 화면·문서·로그에 남기지 않는다.
2. T36~T38, T40~T42의 남은 KIS·OpenDART·ECOS·FRED 실데이터 수집을 확인한다. OpenDART는 공시·재무와 유통 주식 수, KIS는 국내·미국 일봉과 ETF·분할을 확인한다. 이용 조건 확인 후 `ProviderInfo`와 위험 R34를 갱신한다.
3. 정기 일정 제안값(사용자 확인 후 enabled=true): `daily_pipeline` provider=kis 평일 18:30, calendar=XKRX(18:10 이전에는 당일 일봉이 없음), `ingest_news` provider=opendart 평일 12:00·18:00, `ingest_macro` provider=ecos·fred 매일 07:00, `ingest_financials` provider=opendart 매주 토요일.

## 1순위 — 키 없이 진행할 작업
1. **공시 반응 규칙 전략** (Phase 3, analytics). 사용자에게 제안했고 아직 "시작" 답은 받지 않았다. 다른 지시가 없으면 이것부터 한다.
   - 목표: "유상증자 공시가 나오면 N일 동안 사지 않는다"처럼 공시 분류에 반응하는 규칙을 모델 없이 백테스트·모의 계좌에서 돌린다.
   - 지금 상태: 전략 인터페이스 `strategy_engine/base.py`의 `target_weight(history)`는 일봉만 받는다. 공시는 `news_items`에 `category`·`available_at`과 함께 저장된다. 분류 규칙은 `news_intelligence/rules.py`에 있고 `capital`이 유상증자·무상증자·자기주식을 한 묶음으로 다뤄 방향을 구분하지 못한다.
   - 할 일: ① 분류를 방향이 갈리는 항목으로 세분한다(기존 `category` 값과 이벤트 계약은 유지하고 세부 값을 더한다). ② 전략이 그날까지 `available_at`인 공시를 함께 받게 한다. 기존 전략 4종의 결과는 바뀌면 안 된다. ③ 호출 지점은 `backtest/{engine,portfolio,service,walk_forward}.py`와 `paper_trading/strategy_runner.py`다. ④ 과거 공시를 날짜 구간으로 채우는 수집을 추가한다(지금 `ingest_news`는 최근 30일까지만 받는다).
   - 주의: 정정 공시를 새 공시로 세지 않는다(`case_id`). 지난 공시의 `available_at`은 접수일이 끝난 시각이라 다음 거래일부터 반응한다. 공시 자료가 없는 기간을 "공시 없음"으로 보지 말고 백테스트 결과에 경고를 남긴다. 규칙의 숫자는 검증 전 가정으로 적고, 여러 값을 시험하면 워크포워드와 시도 횟수 보정을 쓴다.
   - 완료 조건: 미래 공시가 섞이지 않는 시험, 기존 전략 결과가 그대로인 시험, 백테스트와 모의 계좌의 신호가 같은 시험. 계약 갱신, analytics 전체 시험과 `replay_e2e.py` 통과.
2. **재생 실행 묶음** (Phase 3): 재생 실행 1회에 비교용 계좌(지수·정량·AI·정량+AI)와 판단 계좌 연결을 묶어 만들고, 업무가 모두 끝나면 시계를 끝까지 옮기는 작업을 추가한다. 지금은 계좌 생성, 연결(`PUT /api/v1/decisions/routes/{account_id}`), 재생 실행, 시계 이동을 따로 호출해야 한다.
3. **T46** 실제 모델로 지연 임베딩 확인.
4. **증권사 모의 API 어댑터** (Phase 7)는 KIS 모의투자 키(U3)와 사용자 확인 뒤에 한다. 같은 `Broker` 인터페이스로 추가한다. ETF·ETN 호가 단위는 거래소 규정 원문을 확인한 뒤 추가한다.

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
