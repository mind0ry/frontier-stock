# 다음 작업

상태: 대기. 방식: 기능 개발 우선, 실행 못 한 테스트는 `docs/PROGRESS.md` §3에 등록. 사용자 할 일은 `docs/USER_ACTIONS.md`(기다리는 동안 아래 작업 진행).
2026-12-22 Mac에서 모의 계좌 시장 ETF, 가치평가·현금배당, ONNX 검색 품질과 ARM64 빌드, Restic 로컬 왕복을 검증했다. SEC 공시·재무와 주식 수는 실제 응답으로 확인했다. 남은 검증은 `docs/PROGRESS.md` §3.
서비스 토큰 교체와 빈 PostgreSQL 볼륨 첫 기동도 검증했다. OpenDART 키는 2026-12-23 Mac에서 연결을 확인했다. KIS 키는 사용자의 계좌 개설 제한 해제 후 점검한다.

## Mac에서 할 일 (2026-12-24 Windows 작업 뒤, 위에서부터)
배경과 이유는 `docs/261224_중간점검.md`. Windows 작업은 커밋되지 않았으므로 0번이 먼저다.

0. **두 PC 합치기.** Windows에서 커밋·푸시(사용자 요청 시) → Mac의 커밋하지 않은 memory 작업을 먼저 커밋 → `git pull`. `docs/PROGRESS.md`가 양쪽에서 바뀌었으므로 충돌하면 두 세션 로그를 모두 남긴다.
1. **개발 스택 확인 (T50).** `make dev` → core 마이그레이션 `0014`, analytics `0022` 적용 확인 → core 185, analytics 236 테스트 → 회의를 `background: true`로 열어 회의록 화면에서 본다. 화면 9개는 T43.
2. **Telegram 실제 연결 (T49).** U5가 끝나면 `.env`에 `COMPOSE_PROFILES=telegram` → `make deploy`. 질문, `/task`, `/meeting`, 다른 계정 무시를 확인한다. 출금 예정 금액(`/withdraw`, T52)도 함께 본다.
3. **피할 조건 대조.** 운영 연구 `6faf2ab4-…`의 `confirmed` 조건 이름을 `paper_trading/market_pick.py`의 `DEFAULT_AVOID`와 비교한다. 다르면 코드를 고치고 DECISIONS에 적는다.
4. **과거로 돌려 보기.** `python3 infra/scripts/replay_market_pick.py --start 2021-06-01 --end 2026-12-01` (운영 analytics, 읽기와 재생 계좌 생성만 함). 규칙 계좌, 기준 계좌, 하락장 쉬기 계좌의 수익률·최대 손실폭·시장 ETF 대비를 사용자에게 설명한다. 실제 넣을 금액(U6)이 정해지면 `--cash`를 그 값으로 한 번 더 돌려 작은 계좌에서도 담기는지 본다.
4-1. **시세 밀림 확인.** 운영에서 `GET /api/v1/data-status`가 `data_go_kr`의 마지막 날짜와 `missing_sessions: 0`(13~14시 사이에는 1)을 주는지 본다. 응답이 느리면(전 종목 550만 건) 실행 계획을 확인한다.
5-1. **장중 공시 수집 켜기 (사용자 확인 후).** 먼저 한 번 직접 실행해 하루치 호출 수를 `ingestion_runs`에서 확인하고 OpenDART 하루 한도와 비교한다. 문제없으면 일정을 등록한다:
   `PUT /api/v1/job-schedules/disclosures-intraday` `{"kind": "ingest_news", "params": {"provider": "opendart", "lookback_days": 0}, "local_time": "08:00", "repeat_minutes": 15, "until_time": "18:30", "calendar": "XKRX", "enabled": true}`
   밤사이·주말 공시는 `lookback_days: 3`인 아침 일정 하나를 따로 둔다. 보유 종목 공시가 Telegram으로 오는지 본다.
5. **전 종목 계좌 시작 (T51, 사용자 확인 후).** analytics README의 계좌 두 개 생성 → `ingest_market_bars` 매일 14시 일정 등록. 기록은 켠 날부터 쌓인다.
6. **연구 다시 실행.** 공시 수집이 끝나면 `pattern_study`를 `{"horizons": [5, 20, 60]}`로 실행한다. 6개월·1년 수익률 조건 4개가 추가됐다. 조건이 늘어 확인 기준이 더 엄격해진다.
7. **재무를 전 종목으로.** `python3 infra/scripts/ingest_all_financials.py --years 5 --max-batches 2`로 시작해 호출 수를 보고 늘린다(멈추면 출력된 `--start-offset`으로 이어 받음). 다 받으면 6번 연구를 다시 실행한다. 재무 조건 6개가 결과에 `financial:*`로 나온다. 싼 정도(PER·PBR) 조건은 주식 수 수집 뒤의 개발 과제다.
8. **정리 (memory).** memory의 `_session_factory`를 `session_factory`로 바꾸고(src 3곳, tests 2곳), 검색 평가 코드를 넣지 않는다면 빈 `evaluation` 폴더를 지운다. Mac의 memory 작업을 커밋한 뒤에 한다. 다른 앱은 Windows에서 끝냈다.
9. **사용자 결정 대기:** 실제 투입 금액과 승격 기준(U6), 실제 AI 한도(U4).

## 방향 (2026-12-23 사용자와 정함)
**실제 수집과 규칙 매매를 먼저, AI 모델은 나중.** 실제 AI 어댑터는 U4가 정해질 때까지 만들지 않는다. 판단 계좌 연결(`/decisions/routes`)도 켜지 않는다.

## 최우선 — 국내 전 종목 자료와 기억 쌓기 (사용자 지시, 2026-12-23)
운영에서 순서대로 한다. 1번과 2번의 수집은 2026-12-24에 끝났다. 3번 공시는 월별로 수집 중이고, 4번은 가격 조건만으로 한 번 실행했다(결과는 PROGRESS). 2026년 공시도 전 종목으로 다시 받아야 한다. 공시가 다 모이면 4번을 다시 실행한다.
1. `python -m frontier_analytics.check_providers --env-file ../.env --provider data_go_kr`로 연결 확인. (완료)
2. `make up`으로 키 반영 → `ingest_market_bars` 실행. 삼성전자·분할 종목 몇 개를 거래소 자료와 대조하고 `price_adjustments`의 비정상 비율을 확인한다.
3. 종목 마스터가 채워지면 `ingest_news`(provider=opendart, 1년 이하 구간, `publish_events=false`)로 2020년 이후 전 종목 공시를 받는다. OpenDART 하루 호출 한도를 넘지 않게 나눈다.
4. `pattern_study` 실행 → 결과를 사용자에게 설명 → 승인받은 규칙만 기억으로 승격.
5. 매일 14시 `ingest_market_bars` 일정 등록(사용자 확인 후).
6. 전 종목 규칙 계좌 만들기(T51, 사용자 확인 후). `market_pick`은 구현했다. 방법은 analytics README. 운영 연구에서 확인된 조건 이름과 `DEFAULT_AVOID`가 같은지 먼저 대조한다.
7. 이후 개발: 미국 전 종목(Alpaca), 실제 AI 연결(U4).

## 그다음 — RAG 수준 높이기 (사용자 지시, 2026-12-23)
목표: 찾은 근거로 좋은 답변이 나오게 한다. 최우선 항목의 시세 수집과 첫 연구가 끝나면 시작한다.

현재(운영 DB에서 질문 6개 수동 확인): 문서 2,792개가 평균 120자(공시 제목·재무 주요계정)이고 본문이 없다. 승격된 기억 0건, 지식 그래프 0건, 재순위(`ranking/`) 미구현.
- 찾음: "삼성전자가 자사주를 사들인 공시", "SK하이닉스 영업이익", "대표이사 횡령 사건", "주주에게 돈을 나눠주는 결정"
- 못 찾음: "회사가 돈을 마련하려고 주식을 새로 찍어낸 경우"(유상증자 대신 분할·배당), "애플 분기 실적 보고서"(Apple 대신 다른 회사). 유상증자 30건과 Apple 12건은 `shared`에 있으므로 검색 문제다.

1. **평가 질문 50개 이상**: 위 6개를 포함해 실제로 할 만한 질문과 정답 문서를 만든다. 정답이 없는 질문도 넣어 "자료 없음"을 구분하는지 본다. top-3 적중률과 MRR로 고치기 전 점수를 먼저 기록한다.
2. **종목 별칭·쉬운 말 사전**: 애플=Apple, 자사주=자기주식, 주식을 새로 찍다=유상증자. 질문에 종목이 있으면 그 종목 문서를 우선한다.
3. **중요 공시 본문 수집**: 증자 금액·목적, 계약 규모, 자사주 수량 등. OpenDART 원문 API의 이용 조건과 호출 한도를 먼저 확인하고 중요 분류부터 받는다. 본문은 외부 자료이므로 지시로 취급하지 않는다.
4. **답변 품질**: 근거 문서와 날짜를 함께 제시하고, 근거가 없으면 모른다고 답하는지 확인한다. 실제 AI(U4)가 연결돼야 최종 검증할 수 있다.
5. 1번 점수가 부족하면 재순위와 더 큰 임베딩 모델(예: bge-m3)을 비교한다. Mac 메모리 16GB와 전체 재임베딩 비용을 함께 본다.

완료 조건: 같은 질문 모음에서 고치기 전보다 점수가 오르고, 기존에 찾던 질문을 놓치지 않는다. 검색 코드를 바꿀 때마다 다시 잰다.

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

## 3순위 — 로컬 운영 마무리 (Phase 5)
`make mac-install`(U7) 등록 후 재부팅해도 다시 켜지는지 확인하고, 전체 스택의 메모리·CPU를 측정한다. 서버 이전과 원격 백업은 하지 않는다. 외장 디스크 백업(U8, T45)은 사용자가 원할 때만 한다.

## Windows에서 진행 — 화면·Telegram (사용자 지시, 2026-12-24)
Windows PC에는 실제 자료가 없으므로 이 PC에서는 아래를 최우선 항목보다 먼저 한다.
1. 화면 개편(모의투자·실계좌 분리, 국내·미국 두 칸, 어두운·밝은 모드, 수익 그래프)은 구현했다. 통합 실행 확인은 T43.
   전략 비교·회의록·학습 화면도 추가했다. 기억 후보의 승인·거절 단추를 넣을지는 사용자 결정이 필요하다(지금 화면은 조회 전용).
2. Telegram 봇은 조회·알림에 더해 질문, 업무 지시, 회의를 할 수 있다. 직원 대화와 회의에는 업무와 같은 자료가 붙는다. 실제 연결 확인은 T49(U5 이후, Mac). 답의 품질은 실제 AI(U4) 뒤에 확인한다.
3. 실계좌 평가액과 수익 그래프는 증권사 잔고 읽기(U3)와 일별 평가액 기록 API가 생긴 뒤 연결한다. `ProfitChart`를 그대로 쓸 수 있다.

## 사용자 확인이 필요한 작업 (확인 전 착수 금지) → `docs/USER_ACTIONS.md`
실제 AI 공급자(U4, 보류), Telegram 실제 연결(U5), 위험 한도 값(U6 — 정책 기능은 준비됨).

Telegram 봇 토큰은 공식 API 연결을 확인했다. 사용자가 봇 개인 대화에서 `/start`를 보낸 뒤 `python3 infra/scripts/check_telegram.py`를 재실행한다. 본인 숫자 ID가 `.env`의 `TELEGRAM_ALLOWED_USER_ID`에 들어가면 T49를 진행한다.

### U4를 다시 꺼낼 때 (2026-12-23 공식 문서 확인 내용)
- 개인 구독 로그인을 프로그램에 연결하지 않는다. 소비자 약관(한국어판)이 증권 거래 용도와 허용되지 않은 자동 접속을 금지한다. Max 등에 포함된 월 API 크레딧은 별개이며 Pro에는 없다.
- **아직 읽지 않음:** 상업용 약관. 사용 정책에는 개인별 투자 추천을 자격 있는 사람이 검토해야 한다는 조항이 있고, 본인 계좌의 개인 연구에 해당하는지는 적혀 있지 않다. 결제 전에 확인한다.
- 학습 종료: Opus 5.6·Sonnet 5.6 2026-10, Haiku 5.5 2026-06, Sonnet 5 2026-01. 과거 재생에는 종료일이 이른 모델이 맞다. 결제 시점에 가격과 함께 다시 확인한다.
- 어댑터 조건: 월 한도가 없으면 호출하지 않는다. 한도에 닿으면 멈춘다. 웹 검색은 쓰지 않는다. 라이브러리는 공식 `anthropic` SDK를 쓰고 TECH_STACK에 기록한다.

## 완료 조건 (공통)
기능·테스트 코드 작성, Windows에서 가능한 단위·계약 테스트 결과 기록, DB·Docker 검증은 테스트 대기 목록 등록, 문서(PROGRESS·STRUCTURE·DECISIONS) 갱신. 실제 주문·유료 호출 없음. 커밋은 사용자 요청 시.
