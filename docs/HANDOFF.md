# 작업 인수인계

> 다음 세션(주로 **Codex**)이 이전 대화 없이 이어가기 위한 문서. 이 파일은 현재 상태만 담는다. 세션별 이력은 `docs/PROGRESS.md` 세션 로그, 결정 이유는 `docs/DECISIONS.md`.

최종 갱신: 2026-12-23, Claude Code (Windows), AI 판단·복기·교훈 재확인 구현과 다음 방향(수집·규칙 매매 먼저)

## 0. Codex가 먼저 알아야 할 것
1. **2026-12-23 작업은 `a2b7b05` 다음에 앱별로 커밋했지만 아직 푸시하지 않았다.** Windows PC(`D:\Study\frontier-stock`)의 main에만 있다. 푸시했는지는 `git status -sb`로 확인한다. 푸시 전에는 다른 PC에서 `git pull`해도 보이지 않는다. 최신 마이그레이션 analytics `0018`, core `0012`가 없으면 아직 받지 못한 것이니 사용자에게 푸시를 요청한다. 같은 PC라면 변경을 지우지 말고 이어서 작업한다.
2. **방향이 바뀌었다.** 실제 시세·공시 수집과 규칙 매매를 먼저 하고 AI 모델은 보류한다. 할 일은 `docs/NEXT_TASK.md`, 사용자가 할 일은 `docs/USER_ACTIONS.md` 맨 위에 있다.
3. **실제 수집은 아직 돌지 않는다.** 이 Windows PC에는 외부 키가 하나도 없고 정기 일정도 등록하지 않았다. DB에 있는 시세는 합성 자료다.
4. **AI 판단·복기·교훈 기능은 완성했지만 켜지 않는다.** 가짜 AI로만 확인했다. 실제 수집을 켜면 이벤트마다 가짜 분석 업무가 생기지만 dev로 표시돼 기억으로 승격되지 않는다. 이 결과를 성과로 보고하지 않는다.
5. 사용자는 비개발 용어로 짧게 설명받기를 원한다. 화면·모니터링은 보류 중이다.

## 1. 지금 상태
- 구현 약 70%, 검증 약 56%. 앞서 검증한 가치평가·현금배당·ONNX·Restic에 더해, 격리 Docker Compose에서 서비스 토큰 교체와 복구를 확인했다. 새 PostgreSQL 이미지로 빈 볼륨을 초기화했고 세 API·워커·마이그레이션을 기동했다.
- Mac의 기본 Frontier Stock DB 볼륨이 없는 것을 확인한 뒤 최상위 `.env`에 남아 있던 내부용 예시 값·빈값 9개를 생성값으로 교체했다. 사용자가 입력한 외부 설정은 보존했다. DB 볼륨이 있으면 DB 비밀번호를 임의로 바꾸지 않는다.
- 현재 실제 확인한 외부 설정은 SEC와 Telegram 봇 토큰이다. SEC Apple 공시·재무·유통 주식 수를 검증했다. Telegram은 `getMe`가 성공했고 개인 대화의 `/start`와 `TELEGRAM_ALLOWED_USER_ID`가 남아 있다. KIS·OpenDART·ECOS·FRED 키 발급과 입력은 `docs/USER_ACTIONS.md`에 있다. 사용자가 키를 넣고 알려주면 해당 공급자를 먼저 검증한다.
- worker 강제 종료 복구를 격리 Compose에서 확인했다(T18, T29). 2026-12-23 변경은 앱별로 커밋했다(§0). 마이그레이션 최신 버전은 analytics `0018`, core `0012`, memory `0004`, execution `0004`다. 커밋·푸시는 사용자 요청 시 한다.
- Windows PC의 `.env`에는 내부용 값만 있고 외부 공급자 키가 없다. 그 PC의 기존 통합 스택은 analytics DB가 `0011`이라 현재 코드와 맞지 않는다. 쓰기 전에 README의 Windows `up -d --build` 명령으로 마이그레이션한다(볼륨 유지).
- AI 응답은 전부 MockProvider의 시험용 답변이다. 판단·복기·교훈도 형식만 맞춘 가짜라 dev로 표시되고 기억으로 승격되지 않는다. 실제 주문 기능은 없다. `frontier-execution`은 시뮬레이션 증권사만 쓰며 Compose `execution` 프로필로 켠다. core 판단은 `mode=execution`으로 연결된다.

## 2. 시작 순서
1. `git pull --ff-only`로 최신 상태를 받고 `git status`로 미커밋 변경을 확인한 뒤(있으면 보존) `docs/PROGRESS.md` §0 잠금을 `IN_PROGRESS`로 바꾼다.
2. 아래 §3 명령으로 기준 결과가 그대로인지 확인한다.
3. 준비된 것에 따라 고른다.

| 상황 | 할 일 |
|---|---|
| KIS·OpenDART·ECOS·FRED 키를 추가함 | 공급자별 T35 연결 점검 → 준비된 공급자의 T36~T38, T40~T42를 실행한다. 키 값은 화면·로그·문서에 남기지 않는다 |
| 추가 키가 없음 | `docs/NEXT_TASK.md` 1순위(공시 반응 규칙 전략) |

DB를 건드리는 코드를 고쳤으면 통합 테스트까지 실행한다(§3). 실패하면 테스트를 느슨하게 바꾸기 전에 코드 쪽 원인을 먼저 본다.

## 3. 테스트 방법과 기준 결과
uv 설치는 Windows `winget install astral-sh.uv`, Mac `brew install uv`를 사용한다. Windows에서는 `PYTHONUTF8=1`을 설정한다. 아래는 2026-12-22~23 기준 결과다.

| 위치 | 명령 | 기준 결과 |
|---|---|---|
| `frontier-core` | `uv run --locked pytest -q` | Docker 테스트 DB 연결 시 131 passed (Windows) |
| `frontier-analytics` | 〃 | Docker 테스트 DB 연결 시 175 passed (Windows) |
| `frontier-memory` | 〃 | Mac Docker 테스트 DB와 `MEMORY_TEST_MODEL_DIR` 지정 시 54 passed(2026-12-23 추가 테스트 2개 이전). 모델 없이 Windows에서 55 passed·1 skipped |
| `frontier-execution` | 〃 | Docker 테스트 DB 연결 시 71 passed (Windows) |
| 네 앱 | `uv run --locked ruff check .` | 통과 |
| 최상위 | `python infra/tests/execution_e2e.py` (모의 주문 전체 흐름, 별도 Compose·tmpfs DB) | `통과`, 이미지 준비 후 약 100~135초 |
| 최상위 | `python infra/tests/worker_recovery.py` (worker 강제 종료, 별도 Compose·tmpfs DB) | `통과`, 이미지 준비 후 약 75초 |
| 최상위 | `python infra/tests/replay_e2e.py` (과거 재생 전체 흐름, 별도 Compose·tmpfs DB) | `통과`, 이미지 준비 후 약 35초 |
| `frontier-web` | `npm ci && npm test && npm run build` | 5 passed, 빌드 성공 |

- 각 앱에서 `docker compose --profile test up -d --wait test-db` 후 전용 DB URL을 주고 같은 명령을 실행한다. memory 한국어 평가는 `MEMORY_TEST_MODEL_DIR`에 다운로드가 끝난 실제 모델을 지정한다.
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
- 작업 종류를 추가하면 `jobs/handlers.py`의 JOB_KINDS와 `api/schemas.py`의 JobKindName을 함께 고친다. 다시 실행하면 부작용이 겹치는 작업은 `max_attempts=1`.
- 정기 일정은 하나도 등록돼 있지 않다. 등록·활성화는 사용자 확인 후 한다(제안값은 NEXT_TASK).

**AI 판단과 학습(core)**
- 정해진 형식의 업무(decision, retrospective, lesson_check)를 추가하면 `tasks/structured.py`의 `Prepared`를 돌려주고 `providers/mock.py`에도 답변을 만든다. 저장은 업무 완료와 같은 트랜잭션에서 한다.
- AI는 비율만 정하고 주식 수는 코드가 계산한다. 근거는 프롬프트의 번호(R1, M1)로만 댈 수 있다.
- 자동 실행은 재생 계좌에서만 된다(DB 제약 포함). 실시간 판단은 `proposed`에서 멈추고 독립 검토를 기다린다.
- 복기와 교훈 재확인에는 직원의 기억이나 현재 시장 자료를 붙이지 않는다. 재확인 업무에는 종목·날짜·결과를 넣지 않는다.
- 교훈은 `lessons`에만 있고 `confirmed`가 된 뒤에야 memory 후보로 간다. 이 순서를 우회하지 않는다.
- 새 모델을 쓰면 `AI_MODEL_CUTOFFS`에 학습 종료일을 넣는다. 없으면 재생 판단은 모두 참고용이고 교훈 재확인에도 쓰이지 않는다.

**주문(execution)**
- 확인할 수 없으면 거절한다. 결과를 모르는 주문은 다시 보내지 않는다. 증권사 호출 중에는 DB 잠금을 잡지 않는다. 자세한 규칙은 `frontier-execution/HANDOFF.md`.
- core는 execution의 최종 상태(`order_finished`)만 반영한다. 전송 응답을 못 받으면 판단을 `approved`로 두고 `execute`를 다시 호출한다. 같은 키라 새 주문은 생기지 않는다.
- 위험 정책은 기본값이 없다. 한도 값은 사용자가 정한다(U6). 시험에 쓴 값을 기본값으로 넣지 않는다.

**보안**
- CEO 화면 쿠키는 GET만 통과한다. GET에 상태를 바꾸는 동작을 넣지 않는다.
- 외부에서 온 글은 프롬프트의 참고자료 구역에만 넣는다(`context/builder.py`).
- `restore.sh`는 DB를 덮어쓴다. 사용자 확인과 `backup.sh`가 먼저다.
- `risk.paper` 정책은 기본으로 꺼져 있고 전략 계좌 주문에는 적용되지 않는다(R29).
- 서비스 토큰 교체는 `make rotate-token SERVICE=analytics`를 사용한다. 운영 또는 격리 프로젝트 옵션과 실패 복구는 README의 서비스 토큰 교체 절차를 따른다. 실제 로컬 토큰은 교체 테스트에 사용하지 않았다.
- 통합 PostgreSQL은 `infra/database/Dockerfile`에서 빌드한다. 처음 시작할 때는 `make up` 또는 Compose `up --build`로 이미지를 준비한다. 기존 볼륨이 이미 부분 초기화돼 있다면 `/ready`로 넘어가기 전에 로그와 DB 상태를 확인한다.

## 5. 사용자가 정한 것
- 기능 개발을 우선하고, 다음 작업은 에이전트가 스스로 골라 이어간다.
- **화면보다 나머지 기능이 먼저다** (2026-12-22). `frontier-web`은 가짜 데이터로 브라우저 확인까지 했고 통합 실행 화면은 남아 있다(T43).
- **수집과 규칙 매매를 먼저, AI 결제는 나중** (2026-12-23). 쓴다면 클로드 API다. 공개 모델은 쓰지 않기로 했다.
- 실제 AI 연결(U4), Telegram(U5), 위험 한도(U6), 유료 API, 실전 전환은 사용자가 결정하기 전에 시작하지 않는다.

## 갱신 형식
세션을 마칠 때 §1과 바뀐 규칙만 고친다. 목표·변경 파일·테스트 결과 등 이력은 PROGRESS 세션 로그에 남긴다.
