# frontier-analytics

금융 데이터 및 정량 분석. 수집 파이프라인, Market Context, 백테스트, 모의투자, 현금배당을 제공한다. SEC 실제 공시·재무·유통 주식 수를 검증했다. KIS·OpenDART·경제지표의 실제 연동 상태는 `../docs/PROGRESS.md`를 참조한다.

## API (계약: contracts/openapi-v1.json)
- `GET /api/v1/instruments?q=&exchange=`, `GET/PUT /api/v1/instruments/{instrument_id}` — 종목 마스터 (`XKRX:005930` 형식)
- `GET /api/v1/instruments/{instrument_id}/bars/daily?start=&end=&as_of=&include_synthetic=` — 일봉 (합성 데이터 기본 제외, 금액은 문자열)
- `GET /api/v1/providers` — 공급자 목록 (구현 여부·이용 조건 검증 여부)
- `POST /api/v1/ingestion/instruments`, `POST /api/v1/ingestion/daily-bars`, `GET /api/v1/ingestion/runs/{id}` — 수집 실행·기록
- `GET /api/v1/news` — 뉴스·공시 목록. 공시의 `category_detail`은 유상·무상증자, 자기주식 취득·처분 등을 구분한다.
- `python -m frontier_analytics.check_providers --env-file ../.env --provider sec_edgar` — 지정 공급자 연결 점검. `--provider`를 생략하면 설정된 공급자를 점검
- `GET /api/v1/instruments/{instrument_id}/context?as_of=` — 시점 기준 Market Context 및 자료가 충분할 때의 유통 주식 수·시가총액·PER·PBR
- `GET /api/v1/market-regime?as_of=` — 국내·미국 시장 상태 추정 / `GET /api/v1/screener?currency=KRW` — 유동성·품질을 통과한 종목 후보
- `PUT /api/v1/instruments/{instrument_id}/dividends/{ex_date}`, `GET /api/v1/instruments/{instrument_id}/dividends?as_of=` — 확인한 현금배당 등록 및 시점 조회
- `GET /api/v1/events`, `GET /api/v1/outbox/stats` — 감지 이벤트, core 전달 상태
- `POST /api/v1/backtests`, `GET /api/v1/backtests/{id}` — 단일 종목 일봉 백테스트 (sma_cross v1, buy_and_hold 벤치마크)
- `POST /api/v1/backtests/walk-forward` — 워크포워드 검증 (학습 구간 파라미터 선택 → 미사용 구간 검증)
- `POST/GET /api/v1/paper/accounts`, `POST /api/v1/paper/orders`, `GET /api/v1/paper/accounts/{id}/orders` — 모의투자 (실제 주문 아님)
  - `fill_timing=next_open`: `pending`으로 접수하고 다음 장 시가로 체결한다(core 판단과 전략 계좌가 사용). 기본값 `last_close`는 최근 종가로 바로 체결한다.
- `GET /api/v1/paper/comparison` — 비교 그룹 계좌와 시장 지수를 같은 날짜 구간으로 비교
- 과거 재생 계좌: `replay_start`로 만들고 `POST /api/v1/paper/accounts/{id}/advance`로 가상 시계를 옮긴다. 목록·비교는 `replay=true`로 따로 조회한다
- `GET /api/v1/paper/accounts/{id}/equity` — 일일 평가액, 기준 ETF 수익률 및 초과수익률
- `POST /api/v1/replay/decision-comparisons` — AI 포함 비교의 계좌·이벤트 준비 (core `/replay-comparisons`가 호출)
- `GET /api/v1/paper/accounts/{id}/signals/{종목}?as_of=` — 전략 계좌의 규칙 신호 (주문 없음)
- `POST /api/v1/replay/runs`, `GET /api/v1/replay/runs/{id}` — 과거 이벤트 재생 (core에 가상 시각 업무 생성)
- `POST /api/v1/replay/strategy-comparisons` — 같은 구간·시세·초기 자본으로 규칙 전략 모의 계좌를 만들고 비동기로 비교
- `/health`, `/ready`, `/metrics`, `/api/v1/status`

### 과거 공시 수집과 모의 전략

종목 마스터를 준비하고 `POST /api/v1/jobs`에 아래처럼 날짜를 지정한다. 한국 시간으로 이미 끝난 날짜를 양쪽 모두 포함하며 한 번에 최대 366일을 받는다. 수집은 유가증권·코스닥 시장에서 종목 마스터와 연결되는 공시를 저장하고, 업무를 만드는 이벤트는 발행하지 않는다. 최근분 수집에는 기존 `lookback_days`를 쓰고, 자료만 채울 때는 `publish_events=false`를 지정한다.

```json
{"kind":"ingest_news","params":{"provider":"opendart","start":"2025-01-01","end":"2025-03-31"}}
```

`capital_raise_pause` v1을 백테스트 또는 KRW 모의 계좌의 전략으로 지정한다. 국내 상장 주식의 유상증자 원결정이 알려진 한국 날짜부터 `pause_days` 동안 보유 수량을 유지하고 새 주문을 쉰다. 기본값은 5일(허용 범위 1~90일)이며 연구용 가정이다. 신호는 일봉의 공개 시각에 결정하고 다음 거래일 시가에 체결한다. 조회 범위에는 실험 시작 전 대기 일수만큼의 날짜를 포함한다. 수집이 확인되지 않은 구간은 `missing_disclosure_coverage`로 표시되며 전략은 저장된 공시를 기준으로 계산한다. 여러 대기 기간을 비교하려면 워크포워드를 쓴다.

OpenDART 재무를 넓게 모을 때 `ingest_financials`에 `provider=opendart`, `include_share_counts=false`, `instrument_ids`를 넘기면 주요계정부터 받는다. 작업당 종목은 200개까지 지정할 수 있고 공급자 호출은 회사 100개 단위로 묶는다. 주식 수가 필요한 종목은 기본 옵션으로 다시 수집한다. 기존에 저장한 주식 수는 보존한다. [OpenDART 다중회사 주요계정](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019017)

### 자체 모의 전략 재생 비교

이미 저장한 일봉의 `data_source`를 지정해 `POST /api/v1/replay/strategy-comparisons`에 아래처럼 보낸다. `Idempotency-Key`를 붙여 재요청하면 같은 작업을 조회한다. 응답의 `id`로 `GET /api/v1/jobs/{id}`에서 계좌, 공통 평가일, 체결·비용, 낙폭과 공시 누락 경고를 확인한다. 한국 날짜 기준 최대 400일, 비교할 전략은 2~8개다.

```json
{
  "currency": "KRW",
  "start": "2025-01-02",
  "end": "2025-03-31",
  "data_source": "kis",
  "initial_cash": "10000000",
  "instrument_ids": ["XKRX:005930"],
  "strategies": [
    {"name": "기준", "strategy": "buy_and_hold"},
    {"name": "모멘텀", "strategy": "momentum"},
    {"name": "평균회귀", "strategy": "mean_reversion"}
  ]
}
```

합성 시세 시험은 테스트 DB에 `fixture` 일봉을 수집한 뒤 `data_source=fixture-synthetic`, `allow_synthetic=true`를 명시한다. 일반 모의 계좌와 재생 모의 계좌는 각각의 조회 화면에서 확인한다.

#### KIS 키 없이 과거 일봉 사용

사용 권한과 출처가 확인된 원주가 파일을 UTF-8 CSV로 준비한다. 필수 열은 `instrument_id,trade_date,open,high,low,close,volume,split_adjusted_close`다. `split_adjusted_close`는 액면분할 등 주식 수 단위를 맞춘 종가이며 현금배당만으로 재조정한 총수익 종가는 사용하지 않는다. 선택 열 `available_at`은 시간대가 포함된 공급자 공개 시각이다. 날짜만 있으면 거래소 현지 기준 다음 날 0시부터 사용한다. 종목은 Analytics에 먼저 등록한다.

```bash
docker compose -f compose.yaml -f compose.prod.yaml exec -T analytics \
  python -m frontier_analytics.import_prices - --label dataset-name --source-ref '공급자와 다운로드 출처' < prices.csv
```

명령이 출력하는 `data_source`를 비교 요청에 넣는다. 동일 파일과 출처를 다시 넣으면 기존 실행을 반환한다. 파일별 출처를 분리하고 가격 관계·거래일·공개 시각을 모두 검사한 뒤 일괄 저장한다. CSV는 명시한 과거 연구에서 사용하며 일반 시장 조회 및 일반 모의 계좌는 정기 공급자의 시세를 사용한다.

인증: `/api/`는 `Authorization: Bearer $ANALYTICS_API_TOKEN` 필요 (단독 compose는 AUTH_DISABLED).

이벤트 계약: `contracts/events/market-event-v1.schema.json`. outbox publisher: `python -m frontier_analytics.outbox_worker` (통합 compose의 `analytics-outbox`). 장기 작업: `POST /api/v1/jobs`(202)로 등록하고 `python -m frontier_analytics.job_worker`(통합 compose의 `analytics-worker`)가 실행한다.

단독 개발: `docker compose up -d --build` (통합 환경과 동시 실행하지 말 것).
출금 예정 금액: `PUT /api/v1/paper/accounts/{id}/reserve` `{"amount": "500000", "note": "1월 출금"}`. 그 금액은 매수에 쓰지 않고 전략의 투자 금액에서 뺀다. 현금이 모자라면 보유 종목을 평가액 비중대로 파는 가상 주문을 낸다(다음 장 시가). `amount: 0`이면 해제한다. 실제로 출금했으면 `POST /api/v1/paper/accounts/{id}/withdrawals`로 기록한다(`amount`를 비우면 예정 금액 전부, `Idempotency-Key` 지원). 더 넣은 돈은 `/deposits`로 기록한다. 수익률은 입출금의 영향을 빼고 계산한다. 내역은 `GET /api/v1/paper/accounts/{id}/cash-flows`.

정기 일정의 장중 반복: `PUT /api/v1/job-schedules/{id}`에 `repeat_minutes`(5~240)와 `until_time`을 함께 주면 그날 `local_time`부터 그 간격으로 실행한다. 공시를 장중에 받을 때 쓴다(`ingest_news`, `lookback_days: 0`).

시세가 맞게 들어왔는지: `GET /api/v1/data-quality` — 최근 5거래일의 종목 수 급감, 범위를 벗어난 시가·종가, 분할을 반영하고도 31% 넘는 변동.

시세가 제때 들어오는지: `GET /api/v1/data-status` — 출처·통화별 마지막 일봉 날짜, 지금쯤 있어야 할 날짜, 빠진 거래일 수.

## 전 종목 수집과 모의 매매 연구

1. `POST /api/v1/jobs` `{"kind": "ingest_market_bars", "params": {}}` — 금융위원회 자료로 국내 전 종목·ETF 일봉을 2020-01-02부터 이어 받는다. 하루 단위로 저장하므로 멈춰도 다음 실행이 이어 간다. 하루 1회 일정으로 등록할 수 있다(13시 이후).
2. `POST /api/v1/jobs` `{"kind": "pattern_study", "params": {"horizons": [5, 20]}}` — 가격·거래량·공시·재무 조건을 전 종목에 적용해 모의로 사고판다. 재무 조건은 `python3 infra/scripts/ingest_all_financials.py`로 재무를 받아 둔 종목에만 생긴다. 앞 60% 기간에서 찾고 뒤 40%에서 한 번 확인한다.
   가치평가 조건(`valuation:*`)은 상장주식수(`ingest_listed_shares` 작업으로 과거분을 채움)와 200종목 이상의 재무가 있어야 나온다.
3. `GET /api/v1/pattern-studies/{id}` — 조건별 결과. `confirmed`(재확인됨), `inconclusive`, `refuted`(뒤 기간에 반대), `no_effect`, `insufficient`(사례 부족).
4. core `POST /api/v1/learning/pattern-studies/{id}/memories` — `confirmed`만 기억 후보로 보낸다.

수익은 같은 날 살 수 있었던 전 종목 평균과의 차이다. 시세가 다음 거래일 13시에 나오므로 신호 이틀 뒤 시가에 산 것으로 계산한다. 같은 자료로 조건을 바꿔 가며 반복하면 우연히 통과하는 규칙이 늘어난다.

### 규칙 조합의 빠른 과거 검증
`POST /api/v1/jobs` `{"kind": "pick_backtest", "params": {"split_date": "2024-02-29"}}` → `GET /api/v1/jobs/{id}`의 `result`.
- `variants`를 비우면 기본 조합(기준, 피할 조건, 하락장 쉬기, 종목 수, 먼저 담을 조건들)을 돌린다. 직접 줄 때는 `[{"name": "이름", "size": 20, "avoid": [...], "prefer": [...], "cash_in_downtrend": false}]` (최대 40개).
- 조합마다 `discovery`(고르는 기간)·`holdout`(확인 기간)·`all`의 수익률·한 해 평균·최대 하락과 `by_year`, `turnover`를 준다. `market`은 같은 기간의 시장 ETF다.
- 계좌와 주문을 만들지 않는 어림 계산이다(같은 비중, 새로 사고파는 종목에만 비용). 고른 조합은 과거 재생이나 실제 모의 계좌로 다시 확인한다.

### 이슈 연구와 이슈 매매
`POST /api/v1/jobs` `{"kind": "issue_playbook"}` → `GET /api/v1/issue-playbooks`. 이슈마다 파는 방법 6가지를 비교한 연구와, 모의매매로 배운 지금의 대응을 준다.

- 과거(처음 실행한 날까지): 앞 60%에서 방법을 고르고 뒤 40%에서 확인한다. `methods`(방법별 손익), `contexts`(종목 유형·장세별 방법), `path`(산 뒤 움직임), `by_year`, `examples`.
- 모의매매(처음 실행한 다음 날부터): 새로 난 이슈를 모두 가상 매매로 쳐서 `size`(살 양의 배수), `exit_now`, `grade_now`를 고친다. `change`가 바뀐 이유다.
- `mix` 계좌의 `issue` 몫이 가장 최근 표를 따른다. 상태는 `strategy_state.issue`에 있다. 계좌가 있으면 전 종목 시세가 들어온 날마다 자동으로 다시 배운다.
- 첫 실행은 공시·재무 과거분을 모두 받은 뒤에 한다.

### 투자방식을 나눈 계좌 (`mix`)
계좌 하나를 이슈 매매(`issue`)·단타(`day_trade`)·전 종목 규칙(`market_pick`)·시장 ETF(`index`, KODEX 200)의 비율(정수 %)로 나눈다. 나머지는 현금이다.

- 만들기: `POST /api/v1/paper/accounts` `{"strategy": "mix", "strategy_params": {"weights": {"issue": 50, "day_trade": 15, "market_pick": 25}}}`. 비우면 이 값이다. `market_pick`, `day_trade`에 각 방식의 설정을 넣을 수 있다(종목 수 기본 10).
- 비율 변경: `PUT /api/v1/paper/accounts/{id}/allocation` `{"weights": {...}}`. 단타 30% 이하, 합계 95% 이하. ETF·전 종목 규칙은 다음 전 종목 시세 때, 단타는 다음 거래일부터 맞춘다.
- 계좌 응답의 `allocation`에 몫별 목표·현재 비율, 금액, 손익(비용 뺀 값)이 있다. 분할 때의 단주 대금은 몫별 손익에 넣지 않는다.
- 세 방식 모두 모의매매로 배운다. 이슈와 전 종목 조건은 `issue_playbook`(전 종목 조건은 `summary.conditions`), 단타 규칙은 계좌 상태의 `day_trade.plan`·`ranking`에 있다.
- 시장 ETF 몫(`index`)은 기본 0이며 화면에서는 쓰지 않는다.
- 단타는 다른 몫이 들고 있거나 주문해 둔 종목을 보지 않는다.

### 단타 모의 계좌 (`day_trade` v1)
하루 안에 사고파는 모의 계좌다. 실제 주문은 내지 않는다. 계좌는 `POST /api/v1/paper/accounts`에 `{"strategy": "day_trade", "strategy_params": {}}`로 만든다(원화, 종목은 스스로 고른다).

- 볼 종목: 장 시작 전에 알 수 있었던 최근 5거래일 거래대금 상위 30개 국내 보통주(`data_source`의 일봉, 기본 `data_go_kr`).
- 사는 때: 장 시작 뒤 첫 30분의 고가를, 그 구간 분당 평균의 1.5배 거래량으로 넘고 그날 평균 체결가 위에 있을 때. 다음 1분봉 시가에 산다. 13:00 뒤에는 새로 사지 않는다.
- 파는 때: 손절가(첫 구간 저가와 2% 아래 중 가까운 쪽), 목표가(손절 폭의 2배), 15:15 가운데 먼저 닿는 것. 손절 폭만큼 오르면 손절가를 본전으로 올린다.
- 한도: 거래당 자본의 0.3%, 종목당 10%이면서 계좌 전체의 3% 이하, 동시 3종목, 하루 6번, 하루 손실 1%면 모두 팔고 쉼, 연속 2번 손실이면 그날 쉼, 한 달 손실 5%면 그 달 쉼. `strategy_params`로 바꿀 수 있지만 상한(1%, 20%, 5종목, 10번, 3%, 10%)을 넘으면 400이다.
- 1분봉: `POST /api/v1/jobs {"kind": "ingest_minute_bars", "params": {"provider": "kis"}}`가 오늘 것을 이어 받고 단타 계좌를 돌린다. 장중에 1~2분마다 돌리고 15:40 뒤 한 번 더 돌리면 그날이 마감된다. `GET /api/v1/minute-bars`로 쌓인 날 수를 본다.
- 검증: `{"kind": "day_trade_backtest", "params": {"rules": {}}}` → `GET /api/v1/jobs/{id}`. 계좌와 같은 계산을 쓴다. 60거래일보다 적으면 `enough: false`다.
- 가정: 신호 다음 1분봉 시가에 살 수 있다고 본다. KIS 응답의 체결 시각을 그 1분의 시작으로 본다(실제 키로 확인 전).

### 전 종목에서 골라 사는 모의 계좌 (`market_pick` v1)
`POST /api/v1/paper/accounts`로 같은 자본의 계좌 두 개를 만든다. 종목은 비운다. 둘의 차이가 피할 조건의 효과다.
```json
{"name": "전 종목 규칙", "currency": "KRW", "initial_cash": "100000000", "strategy": "market_pick", "comparison_group": "quant"}
{"name": "전 종목 기준", "currency": "KRW", "initial_cash": "100000000", "strategy": "market_pick", "strategy_params": {"avoid": []}, "comparison_group": "quant"}
```
- 거래대금 상위 200종목에서 `avoid` 조건에 걸린 종목을 빼고 거래대금 순으로 `size`(기본 20)종목을 같은 비중으로 담는다. 매달 첫 일봉이 나오면 바꾼다.
- `avoid`: 연구의 조건 이름 또는 `disclosure:<공시 종류>`. `avoid_days`(기본 1): 최근 며칠의 신호까지 피할지.
- 한 자리의 돈으로 한 주도 못 사는 종목은 건너뛴다(결과의 `selection.unaffordable`).
- `GET /api/v1/paper/accounts/{id}/selections` — 달마다 고른 종목과 피한 종목의 이후 평균 수익률(비용 제외). 피할 조건이 앞으로도 통하는지 보는 자료다.
- `prefer`: 먼저 담을 조건(기본 비어 있음). 연구에서 사는 조건이 확인됐을 때만 쓴다.
- `cash_in_downtrend: true`면 교체하는 날 시장 ETF가 하락 추세일 때 새로 담지 않고 판다(기본 꺼짐, 효과 검증 전).
- 고른 종목과 피한 종목·이유는 계좌 조회의 `strategy_state`에 남는다. 화면과 Telegram이 이것을 보여 준다.
- 과거로 돌려 비교: `python3 infra/scripts/replay_market_pick.py --start 2021-06-01 --end 2026-12-01`.
- `ingest_market_bars`가 최신까지 받으면 자동으로 실행한다. `replay_start`를 주면 과거로도 돌려 볼 수 있다. 피할 조건은 2024-02-29 이후 자료까지 보고 정했으므로 과거 재생은 동작 확인용이며 성과의 증거가 아니다.

테스트: `uv run pytest` (통합: `docker compose --profile test up -d --wait test-db` 후 `ANALYTICS_TEST_DATABASE_URL=postgresql://test:test@127.0.0.1:55434/test uv run pytest`). 마이그레이션: `uv run alembic upgrade head`. API: http://localhost:8002/docs.

## AI 개발 인수인계
Codex와 Claude Code 모두 AGENTS.md 및 PROGRESS.md, NEXT_TASK.md, HANDOFF.md, DECISIONS.md를 사용한다. 작업 종료 전 갱신한다. 파일별 역할은 `../docs/PROJECT_STRUCTURE.md`.
