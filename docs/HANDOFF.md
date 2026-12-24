# 작업 인수인계

> 다음 세션(주로 **Codex**)이 이전 대화 없이 이어가기 위한 문서. 이 파일은 현재 상태만 담는다. 세션별 이력은 `docs/PROGRESS.md` 세션 로그(2026-12-23 이전은 `docs/PROGRESS_ARCHIVE.md`), 결정 이유는 `docs/DECISIONS.md`.

최종 갱신: 2026-12-24, Claude Code (Windows), 이슈 연구·모의매매 학습, 나눈 계좌, 단타, 화면 제어

## 0. Codex가 먼저 알아야 할 것
1. **개발은 `make dev`(`frontier-stock-dev-*`), 실제 자료는 운영(`frontier-stock-prod-*`)에 있다.** 운영에 `up --build`를 직접 쓰지 말고 커밋 후 `make deploy`를 쓴다. 커밋·푸시는 사용자 요청 시 한다.
2. **지금 목표는 국내 전 종목 자료로 모의 매매를 연구해 기억을 쌓는 것이다.** 수집(`ingest_market_bars`)·연구(`pattern_study`)·기억 후보 등록은 구현했다. 2026-12-24 운영 DB에 2020-01-02~2026-12-22 일봉 5,523,371건을 받았다. 전 종목 공시와 첫 연구가 남았다. AI 모델 결제는 보류다. 순서는 `docs/NEXT_TASK.md` 최우선 항목. 그다음은 사용자가 지시한 RAG 수준 높이기다(같은 문서).
3. **Mac 운영 DB에 OpenDART 실자료를 적재했다.** KIS 키는 계좌 개설 제한으로 대기 중이다. 자체 모의투자는 격리된 재생 E2E에서 가짜 시세로 검증했다. 실제 일봉을 합친 전략 검증은 T48에 남았다.
4. **AI 판단·복기·교훈 기능은 완성했지만 켜지 않는다.** 가짜 AI로만 확인했다. 실제 수집을 켜면 이벤트마다 가짜 분석 업무가 생기지만 dev로 표시돼 기억으로 승격되지 않는다. 이 결과를 성과로 보고하지 않는다.
5. **지금 매매의 중심은 "모의매매로 배운 대로 움직이는 나눈 계좌" 하나다 (사용자 결정 2026-12-24).** 이슈 매매 50·전 종목 규칙 25·단타 15·현금 10. 시장 ETF는 쓰지 않고, 연구와 학습에 AI를 쓰지 않는다. 구조는 §1의 "나눈 계좌와 학습", 실제로 켜는 순서는 `docs/NEXT_TASK.md`의 "켜는 순서"를 반드시 따른다. **실제 자료로는 아직 한 번도 돌리지 않았다.** 지금까지의 확인은 모두 가짜 시세와 임시 PostgreSQL이다.
6. 사용자는 비개발 용어로 짧게 설명받기를 원한다. Windows PC에서는 화면·Telegram을 먼저 한다(2026-12-24 지시, `docs/NEXT_TASK.md`).
7. **2026-12-24 Windows 작업은 모두 GitHub `main`에 있다.** 배포하면 core `0014`·`0015`, analytics `0020`~`0027`이 적용된다. 내용은 `docs/PROGRESS.md` 세션 로그, Docker·실자료 확인은 T49~T56.

## 1. 지금 상태
- 데이터 확대 후 Mac의 `frontier_analytics`에는 국내 30종목과 미국 8종목의 공시 7,776건·재무 453건이 있다. `frontier_memory.shared`에는 OpenDART 814건과 SEC EDGAR 1,978건이 있다. 국내 12종목은 2026년 완료 날짜의 공시를 채웠고, 추가 국내 18종목은 3년 범위 재무 주요계정과 12월 공시를 적재했다. 미국 8종목의 3년 범위 재무·최근 30일 공시는 SEC 공식 API에서 받았다.
- 자체 모의 비교는 `POST /api/v1/replay/strategy-comparisons` → `GET /api/v1/jobs/{id}`를 사용한다. 규칙 전략 2~8개를 공통 시세로 재생하고 재시도 시 같은 계좌를 쓴다. `frontier_analytics.import_prices`는 출처를 확인한 일봉 CSV를 별도 연구용 `data_source`로 저장한다. 합성 시세와 CSV 체결 테스트는 전용 DB에서 수행했다. 실제 가격 데이터 입수 후 검증이 남았다.
- AI 포함 비교는 core `POST /api/v1/replay-comparisons` → `GET /{id}`를 쓴다. 지수·정량·AI·정량+AI 계좌를 만들고 worker가 이벤트를 하나씩 처리한다. 사용법은 core README, 규칙은 DECISIONS. 지금은 mock AI라 AI 계좌의 성과에 의미가 없다.
- 첫 적재에서는 엑셀세라퓨틱스·지슨의 정정 연결과 삼성전자·SK하이닉스 주식 수를 공식 자료와 대조했다. 이후 ONNX 한국어 검색과 core 업무의 문서 참조를 확인했다. 실제 AI 공급자는 보류이며, 이 자료는 직원 업무의 검색에 사용된다.
- 운영 DB 조회 주소는 `127.0.0.1:55430`이다. 앱 DB와 서비스 계정 이름은 `frontier_memory`, `frontier_analytics`, `frontier_core`이며 암호는 `.env`의 `MEMORY_DB_PASSWORD`, `ANALYTICS_DB_PASSWORD`, `CORE_DB_PASSWORD`다. 비밀값을 로그나 문서로 옮기지 않는다.
- 서버 이전 계획과 전용 코드는 삭제했다. Mac에서 운영한다. 기존 볼륨 `frontier-stock_pgdata`·`frontier-stock_memory-models`는 새 운영 볼륨으로 복사한 뒤 남겨 둔 원본이다. 사용자 확인 없이 지우지 않는다.
- 재생 비교는 `event_types: ["disclosure"]`로 공시에서도 판단을 시작한다. 격리 DB의 합성 자료로만 확인했다.
- 진행률은 `docs/PROGRESS.md` 표를 본다. Mac 로컬 세 API·워커를 기동했다. 규칙 전략 모의 비교와 작업자 복구를 격리 Compose에서 확인했다.
- `capital_raise_pause` v1은 국내 주식의 유상증자 결정을 기준으로 백테스트·워크포워드·모의 계좌에서 일정 기간 새 주문을 쉰다. 기존 보유분은 유지한다. 기본값 5일은 검증 전 가정이다. 과거 수집은 `ingest_news`의 `provider=opendart`, `start`·`end`로 실행한다. 사용법과 한계는 analytics README 및 `docs/DECISIONS.md` 참조.
- Mac의 기본 Frontier Stock DB 볼륨이 없는 것을 확인한 뒤 최상위 `.env`에 남아 있던 내부용 예시 값·빈값 9개를 생성값으로 교체했다. 사용자가 입력한 외부 설정은 보존했다. DB 볼륨이 있으면 DB 비밀번호를 임의로 바꾸지 않는다.
- 실제 연결을 확인한 외부 설정은 OpenDART·SEC·Telegram 봇 토큰이다. OpenDART에서 유가증권·코스닥 공시 1,360건과 삼성전자 재무 4건을 받았고, 그중 2건에 유통 주식 수가 포함됐다. 연결 점검은 DB에 쓰지 않았다. SEC Apple 공시·재무·유통 주식 수를 검증했다. Telegram은 `getMe`가 성공했고 개인 대화의 `/start`와 `TELEGRAM_ALLOWED_USER_ID`가 남아 있다. KIS·경제지표 설정은 `docs/USER_ACTIONS.md` 참조.
- worker 강제 종료 복구를 격리 Compose에서 확인했다(T18, T29). 마이그레이션 최신 버전은 analytics `0027`(Mac에는 아직 `0019`), core `0015`(Mac에는 아직 `0013`), memory `0004`, execution `0004`다. Mac 로컬 DB에도 적용했다. Codex의 변경은 기존 수집 실행의 JSON 필드를 사용한다. 커밋·푸시는 사용자 요청 시 한다.
- Windows PC의 `.env`에는 내부용 값만 있고 외부 공급자 키가 없다. 그 PC의 기존 통합 스택은 analytics DB가 `0011`이라 현재 코드와 맞지 않는다. 예전 프로젝트 이름(`frontier-stock`)이라 그대로 쓰지 않고, README의 Windows 개발 명령으로 새 개발 스택을 만든다(예전 볼륨 유지).
### 나눈 계좌와 학습 (2026-12-24, analytics `src/frontier_analytics/`)

| 방식 | 매매 | 배우는 곳 | 배운 것이 남는 곳 |
|---|---|---|---|
| 이슈 매매 | `paper_trading/issue_trade.py` | `pattern_research/issues.py`의 `learn` | `issue_playbooks.entries` (`grade_now`, `exit_now`, `size`, `change`, `live`) |
| 전 종목 규칙 | `paper_trading/market_pick.py` | 같은 파일의 `learn_conditions` | `issue_playbooks.summary.conditions` (`role`) |
| 단타 | `paper_trading/day_runner.py`, `day_trade.py` | `paper_trading/day_lesson.py` | 계좌 `strategy_state.day_trade`의 `lesson`(날마다의 기록)·`plan`·`ranking` |

- 비율과 몫의 구분은 `paper_trading/allocation.py`(전략 이름 `mix`). 비율은 사용자가 화면에서 정하고 학습이 바꾸지 않는다.
- 실행 시점: 전 종목 시세 수집 뒤 전 종목 규칙과 이슈 매매, 새 공시 수집 뒤 이슈 매매, 1분봉 수집 뒤 단타. 전 종목 시세가 최신이 되면 하루 한 번 `issue_playbook`이 저절로 들어간다(`jobs/handlers.py`의 `_relearn`).
- 배운 것이 바꿀 수 없는 것: 단타의 거래당·하루·한 달 손실 한도, 종목당 상한(단타 몫의 10%, 계좌의 3%). 올리려면 사용자 승인이 필요하다.
- 알려진 한계: 뉴스 본문은 쓰지 않는다(공시 종류·실적·가격·거래량만). 단타는 신호 다음 1분봉 시가 체결을 가정하고 1~2분 늦게 안다. KIS 1분봉 응답의 시각 해석은 실제 키로 확인하지 못했다. 전 종목 조건은 20거래일 묶음으로 세어 느리게 배운다.
- `pattern_research/issues.py`가 이슈별 대응표를 만들고(과거 연구 + 모의매매 학습) `paper_trading/issue_trade.py`가 따른다. 두 파일의 사고파는 시점(가격 이슈 이틀 뒤 시가, 공시 다음 장, 추세·손절 이틀 뒤)은 반드시 함께 바꾼다. 첫 대응표를 만든 날이 `live_start`가 되므로 운영에서는 공시·재무 과거분을 다 받은 뒤 처음 실행한다.
- 나눈 계좌의 `strategy_state`는 전 종목 규칙의 선정 기록이고, 이슈와 단타의 상태는 그 안의 `issue`·`day_trade`에 있다. `run_strategy(part=...)`로 작업마다 해당 방식만 돌린다. 한 종목은 한 방식만 가질 수 있고, 어느 방식의 보유인지는 마지막 매수 주문의 `client_ref`로 안다(`allocation.owners`). JSON 열은 제자리에서 고치면 저장되지 않으니 새 dict로 바꾼다.
- 단타(`day_trade` v1)는 1분봉이 들어와야 움직이며 KIS 키가 없는 지금은 가짜 1분봉(`provider: fixture`)으로만 돈다. 위험 한도와 그 상한은 `DayTrade` 클래스에 있고, 상한을 올리는 것은 위험 정책 변경이라 사용자 승인이 필요하다. 실제 주문 연결은 없다.

### 화면과 그 밖
- 화면 메뉴는 개요, 모의투자, 조건 연구, 뉴스·공시, 수집, 설정이다. 계좌 비교는 계좌가 둘 이상일 때, 실계좌는 연결된 실계좌가 있을 때, 투자 판단·직원 업무·회의록·학습은 `ai_provider`가 mock이 아닐 때만 메뉴에 나온다(`frontier-web/src/App.tsx`의 `Menu`). 주소(`#meetings` 등)로는 언제나 열린다. 자동 일정 켜고 끄기와 지금 실행은 수집 화면, 나머지 제어(알림, 계좌 만들기, 투자 비율, 출금·입금)는 설정 화면에 있다. 가짜 서버(`npm run mock`)는 나눈 계좌 하나를 보여 주고 `MOCK_ACCOUNTS=all`이면 예전 계좌들도 보여 준다.
- AI 응답은 전부 MockProvider의 시험용 답변이다. 판단·복기·교훈도 형식만 맞춘 가짜라 dev로 표시되고 기억으로 승격되지 않는다. 실제 주문 기능은 없다. `frontier-execution`은 시뮬레이션 증권사만 쓰며 Compose `execution` 프로필로 켠다. core 판단은 `mode=execution`으로 연결된다.

## 2. 시작 순서
1. `git pull --ff-only`로 최신 상태를 받고 `git status`로 미커밋 변경을 확인한 뒤(있으면 보존) `docs/PROGRESS.md` §0 잠금을 `IN_PROGRESS`로 바꾼다.
2. 아래 §3 명령으로 기준 결과가 그대로인지 확인한다.
3. 준비된 것에 따라 고른다.

| 상황 | 할 일 |
|---|---|
| OpenDART로 자료를 더 쌓음 | 등록된 종목의 공시·재무 수집 후 `python3 infra/scripts/seed_dart_memory.py <종목ID...>` 실행. 합성 데이터는 격리 Compose에서만 사용 |
| KIS·ECOS·FRED 키를 추가함 | 공급자별 연결 점검 → 준비된 공급자의 실자료 검증을 진행한다. 키 값은 화면·로그·문서에 남기지 않는다 |
| 외부 수집과 별개로 진행 | `docs/NEXT_TASK.md` 1순위(CSV가 있으면 실제 시세 재생 비교, 없으면 개발 후보) |

DB를 건드리는 코드를 고쳤으면 통합 테스트까지 실행한다(§3). 실패하면 테스트를 느슨하게 바꾸기 전에 코드 쪽 원인을 먼저 본다.

## 3. 테스트 방법과 기준 결과
uv 설치는 Windows `winget install astral-sh.uv`, Mac `brew install uv`를 사용한다. Windows에서는 `PYTHONUTF8=1`을 설정한다. 아래는 2026-12-22~23 기준 결과다.

| 위치 | 명령 | 기준 결과 |
|---|---|---|
| `frontier-core` | `uv run --locked pytest -q` | DB 연결 시 247 passed (2026-12-24 Windows, 임시 PostgreSQL) |
| `frontier-analytics` | 〃 | DB 연결 시 351 passed (2026-12-24 Windows, 임시 PostgreSQL) |
| `frontier-memory` | 〃 | Mac Docker 테스트 DB와 `MEMORY_TEST_MODEL_DIR` 지정 시 54 passed(2026-12-23 추가 테스트 2개 이전). 모델 없이 Windows에서 55 passed·1 skipped |
| `frontier-execution` | 〃 | Docker 테스트 DB 연결 시 71 passed (Windows) |
| 네 앱 | `uv run --locked ruff check .` | 통과 |
| 최상위 | `python infra/tests/execution_e2e.py` (모의 주문 전체 흐름, 별도 Compose·tmpfs DB) | `통과`, 이미지 준비 후 약 100~135초 |
| 최상위 | `python3 infra/tests/worker_recovery.py` (worker 강제 종료, 별도 Compose·tmpfs DB) | Mac 통과, 이미지 준비 후 50초 |
| 최상위 | `python3 infra/tests/replay_e2e.py` (과거 재생 전체 흐름, 별도 Compose·tmpfs DB) | Mac 통과, 이미지 준비 후 40초 |
| `frontier-web` | `npm ci && npm test && npm run build` | 18 passed, 빌드 성공 |

- 각 앱에서 `docker compose --profile test up -d --wait test-db` 후 전용 DB URL을 주고 같은 명령을 실행한다. memory 한국어 평가는 `MEMORY_TEST_MODEL_DIR`에 다운로드가 끝난 실제 모델을 지정한다.
  - Mac의 `frontier-test-db-1`(55432)은 다른 폴더(`~/Desktop/frontier`)의 DB다. memory 테스트 전에 포트 주인을 확인한다(통합 테스트는 테이블을 비운다).
  - `CORE_TEST_DATABASE_URL=postgresql://test:test@127.0.0.1:55433/test`, `ANALYTICS_…:55434/test`, `MEMORY_…:55432/test`, `EXECUTION_…:55435/test`
  - Windows에서는 `localhost` 대신 **`127.0.0.1`**을 쓴다(`localhost`는 첫 연결에 130초 이상 걸림).
- 마이그레이션 문법만 확인: `uv run alembic upgrade head --sql`.
- `python -m`으로 실행하는 명령은 `PYTHONPATH=src`가 필요하다(pytest·alembic은 필요 없음). PowerShell은 `$env:PYTHONPATH="src"`.
- API를 바꾸면 `PYTHONPATH=src uv run python -m <패키지>.export_openapi`로 계약을 갱신한다.
- 키 점검(Docker 없이, `frontier-analytics`에서): `PYTHONPATH=src uv run python -m frontier_analytics.check_providers --env-file ../.env --provider sec_edgar`. 공급자 선택을 빼면 설정된 공급자를 순서대로 확인한다.

## 4. 코드를 고칠 때 지킬 것
**가격·계좌**
- 일봉은 원주가로 저장한다. 여러 날을 비교하는 코드는 `storage/adjustments.py`의 `adjusted_bars`를 거친다.
- 모의 계좌 보유 수량을 읽어 거래하는 코드는 먼저 `apply_corporate_actions`를 호출한다.
- 시장 기준 ETF는 analytics `paper_trading/snapshots.py`와 core `evaluation/rules.py` 두 곳에 있다. analytics 일일 파이프라인은 스냅샷 매핑을 공유한다.
- 시장 비교값은 평가에 사용한 일봉과 거래일·출처가 같은 ETF 종가가 스냅샷 시각에 이용 가능할 때만 기록한다. 기존 평가액과 동일 비중 비교는 그대로 조회된다. 수익률 기준과 빈 값 처리 규칙은 DECISIONS의 모의 계좌 시장 비교 항목을 따른다.
- 현금배당 입력에는 확인된 배당락일·지급일·주당액과 출처가 필요하다. 모의 계좌는 지급 이력이 있는 배당을 다시 반영하지 않는다.

**시점(미래 정보 차단)**
- 모든 자료에는 `available_at`이 있고 조회는 `as_of`로 거른다. 새 자료도 같은 규칙을 따른다.
- 공시 전략의 신호 시각은 일봉의 `available_at`으로 고정한다. 지연 실행·재생에서도 같은 일봉은 같은 시각을 쓴다. 정정 공시는 신호에 넣지 않고 `case_id`별 원결정을 한 번 쓴다. 과거 수집은 별도 수집 범위를 기록하고 이벤트를 발행하지 않는다.
- 정정 보고서와 개정된 경제지표는 새 행으로 쌓는다. 기존 행을 고치지 않는다.
- 재무 손익은 회계연도 누적값이다(`months`).

**외부 공급자**
- 종목 ID는 `XNYS:BRK.B` 형식. KIS(`/`), SEC(`-`) 표기로 바꾸는 일은 어댑터 안에서만 한다.
- 인증키가 주소에 들어가므로 HTTP 호출은 `providers/http.py`를 쓰고 예외 문구에 주소를 넣지 않는다.
- SEC에는 사용자가 `SEC_USER_AGENT`에 직접 적은 값만 보낸다. 다른 곳에서 알게 된 이메일을 넣지 않는다.
- 실제 Apple 공시를 대조한 결과 SEC 제출 목록의 UTC 시각과 공시 페이지의 미국 동부 시각이 일치했다. 공시는 접수 시각과 조회용 공개 시각을 구분한다. companyfacts 재무는 제출일을 기준으로 한다.
- 같은 종목을 fixture와 kis로 모두 수집하면 종목 정보는 마지막 출처로 덮인다(일봉은 출처별로 따로 저장).

**저장소 구성**
- MASTER_PROMPT·ARCHITECTURE의 "독립 Git / submodule" 설명은 옛 설계다. 지금은 단일 저장소다(DECISIONS). 앱끼리 import·DB 공유를 금지하는 규칙은 그대로다.

**작업 큐·일정**
- core는 일정 실행 시각에 analytics에 거래일을 묻는다. 조회가 실패하면 업무를 만든다. `next_run_at`은 휴장일을 가리킬 수 있고 그 시각이 되면 건너뛴다.
- 거래일 판단은 `instruments/calendar.py`를 거친다. 일정의 `calendar`는 거래소 현지 시간대와 함께만 쓸 수 있다(XKRX=Asia/Seoul, XNYS=America/New_York). 라이브러리에 없는 임시 휴장일이 있을 수 있으므로 달력만 믿고 수집을 실패 처리하지 않는다.
- 완료·실패 저장은 임대가 유효한 시도만 할 수 있다. core는 `lease_owner`와 `attempts`, analytics는 `lease_token`으로 구분하며, 임대를 잃으면 `None`을 돌려주고 결과를 버린다. 만료 판정은 DB의 `clock_timestamp()`를 쓴다.
- 작업 종류를 추가하면 `jobs/handlers.py`의 JOB_KINDS와 `api/schemas/jobs.py`의 JobKindName을 함께 고친다. 다시 실행하면 부작용이 겹치는 작업은 `max_attempts=1`.
- 정기 일정은 하나도 등록돼 있지 않다. 등록·활성화는 사용자 확인 후 한다(제안값은 NEXT_TASK).

**AI 판단과 학습(core)**
- 정해진 형식의 업무(decision, retrospective, lesson_check)를 추가하면 `tasks/structured.py`의 `Prepared`를 돌려주고 `providers/mock.py`에도 답변을 만든다. 저장은 업무 완료와 같은 트랜잭션에서 한다.
- AI는 비율만 정하고 주식 수는 코드가 계산한다. 근거는 프롬프트의 번호(R1, M1)로만 댈 수 있다.
- 재생 비교(`replay/service.py`)는 단계마다 커밋하고 다시 잠근다. 단계를 추가하면 도중에 끊겨도 같은 결과가 되게 하고, 앞선 주문이 확정되기 전에 계좌의 시계를 옮기지 않는다.
- 자동 실행은 재생 계좌에서만 된다(DB 제약 포함). 실시간 판단은 `proposed`에서 멈추고 독립 검토를 기다린다.
- 복기와 교훈 재확인에는 직원의 기억이나 현재 시장 자료를 붙이지 않는다. 재확인 업무에는 종목·날짜·결과를 넣지 않는다.
- 교훈은 `lessons`에만 있고 `confirmed`가 된 뒤에야 memory 후보로 간다. 이 순서를 우회하지 않는다.
- 새 모델을 쓰면 `AI_MODEL_CUTOFFS`에 학습 종료일을 넣는다. 없으면 재생 판단은 모두 참고용이고 교훈 재확인에도 쓰이지 않는다.

**주문(execution)**
- 확인할 수 없으면 거절한다. 결과를 모르는 주문은 다시 보내지 않는다. 증권사 호출 중에는 DB 잠금을 잡지 않는다. 자세한 규칙은 `frontier-execution/HANDOFF.md`.
- core는 execution의 최종 상태(`order_finished`)만 반영한다. 전송 응답을 못 받으면 판단을 `approved`로 두고 `execute`를 다시 호출한다. 같은 키라 새 주문은 생기지 않는다.
- 위험 정책은 기본값이 없다. 한도 값은 사용자가 정한다(U6). 시험에 쓴 값을 기본값으로 넣지 않는다.

**보안**
- CEO 화면 쿠키는 GET과, `X-Frontier-Control: 1` 헤더가 있는 `/api/v1/control/*`만 통과한다. GET에 상태를 바꾸는 동작을 넣지 않고, 화면에서 바꿀 것은 control 경로에만 추가한다. 실제 주문·판단 승인·위험 한도는 넣지 않는다.
- 외부에서 온 글은 프롬프트의 참고자료 구역에만 넣는다(`context/builder.py`).
- `restore.sh`는 DB를 덮어쓴다. 사용자 확인과 `backup.sh`가 먼저다.
- `risk.paper` 정책은 기본으로 꺼져 있고 전략 계좌 주문에는 적용되지 않는다(R29).
- 서비스 토큰 교체는 `make rotate-token SERVICE=analytics`를 사용한다. 운영 또는 격리 프로젝트 옵션과 실패 복구는 README의 서비스 토큰 교체 절차를 따른다. 실제 로컬 토큰은 교체 테스트에 사용하지 않았다.
- 통합 PostgreSQL은 `infra/database/Dockerfile`에서 빌드한다. 처음 시작할 때는 개발 `make dev`, 운영 `make deploy`로 이미지를 준비한다. 기존 볼륨이 이미 부분 초기화돼 있다면 `/ready`로 넘어가기 전에 로그와 DB 상태를 확인한다.

## 5. 사용자가 정한 것
- 계좌는 여러 개 두지 않고 하나를 비율로 나눈다. ETF는 빼고 세 방식 모두 모의매매로 배운 대로 움직인다. 단타는 한 종목에 큰돈을 넣지 않는다(완화 금지). 매매 학습에 AI를 쓰지 않는다. (모두 2026-12-24)
- 푸시할지 되묻지 않는다. 사용자가 말할 때만 한다.
- 기능 개발을 우선하고, 다음 작업은 에이전트가 스스로 골라 이어간다.
- Telegram 조회 봇을 구현했다(2026-12-24). 기본으로 꺼져 있고 `COMPOSE_PROFILES=telegram`으로 켠다. 실제 연결은 T49.
- `frontier-web`은 2026-12-24에 개편했다. 가짜 데이터로 브라우저 확인까지 했고 통합 실행 화면은 남아 있다(T43).
- **수집과 규칙 매매를 먼저, AI 결제는 나중** (2026-12-23). 쓴다면 클로드 API다. 공개 모델은 쓰지 않기로 했다.
- 실제 AI 연결(U4), Telegram(U5), 위험 한도(U6), 유료 API, 실전 전환은 사용자가 결정하기 전에 시작하지 않는다.

## 갱신 형식
세션을 마칠 때 §1과 바뀐 규칙만 고친다. 목표·변경 파일·테스트 결과 등 이력은 PROGRESS 세션 로그에 남긴다.
