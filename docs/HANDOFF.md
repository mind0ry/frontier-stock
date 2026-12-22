# 작업 인수인계

> 다음 세션(주로 **Codex**)이 이전 대화 없이 이어가기 위한 문서. 이 파일은 현재 상태만 담는다. 세션별 이력은 `docs/PROGRESS.md` 세션 로그, 결정 이유는 `docs/DECISIONS.md`.

최종 갱신: 2026-12-22, Codex (Mac), 서비스 토큰 교체·PostgreSQL 초기화·사용자 설정 안내

## 1. 지금 상태
- 구현 약 59%, 검증 약 42%. 앞서 검증한 가치평가·현금배당·ONNX·Restic에 더해, 격리 Docker Compose에서 서비스 토큰 교체와 복구를 확인했다. 새 PostgreSQL 이미지로 빈 볼륨을 초기화했고 세 API·워커·마이그레이션을 기동했다.
- Mac의 기본 Frontier Stock DB 볼륨이 없는 것을 확인한 뒤 최상위 `.env`에 남아 있던 내부용 예시 값·빈값 9개를 생성값으로 교체했다. 사용자가 입력한 외부 설정은 보존했다. DB 볼륨이 있으면 DB 비밀번호를 임의로 바꾸지 않는다.
- 현재 실제 확인한 외부 설정은 SEC와 Telegram 봇 토큰이다. SEC Apple 공시·재무·유통 주식 수를 검증했다. Telegram은 `getMe`가 성공했고 개인 대화의 `/start`와 `TELEGRAM_ALLOWED_USER_ID`가 남아 있다. KIS·OpenDART·ECOS·FRED 키 발급과 입력은 `docs/USER_ACTIONS.md`에 있다. 사용자가 키를 넣고 알려주면 해당 공급자를 먼저 검증한다.
- 작업 시작 시 Mac의 `main`과 로컬 `origin/main`은 `f0cabf7`이었다. 이후 변경은 작업 트리에 있고 마이그레이션 최신 버전은 analytics `0014`다. 커밋·푸시는 사용자 요청 시 한다.
- AI 응답은 전부 MockProvider의 시험용 문장이다. 실제 주문 기능은 없다.

## 2. 시작 순서
1. `git pull --ff-only`로 최신 상태를 받고 `git status`로 미커밋 변경을 확인한 뒤(있으면 보존) `docs/PROGRESS.md` §0 잠금을 `IN_PROGRESS`로 바꾼다.
2. 아래 §3 명령으로 기준 결과가 그대로인지 확인한다.
3. 준비된 것에 따라 고른다.

| 상황 | 할 일 |
|---|---|
| KIS·OpenDART·ECOS·FRED 키를 추가함 | 공급자별 T35 연결 점검 → 준비된 공급자의 T36~T38, T40~T42를 실행한다. 키 값은 화면·로그·문서에 남기지 않는다 |
| 추가 키가 없음 | `docs/NEXT_TASK.md` 1순위 검증(worker 강제 종료 복구) |

DB를 건드리는 코드를 고쳤으면 통합 테스트까지 실행한다(§3). 실패하면 테스트를 느슨하게 바꾸기 전에 코드 쪽 원인을 먼저 본다.

## 3. 테스트 방법과 기준 결과
uv 설치는 Windows `winget install astral-sh.uv`, Mac `brew install uv`를 사용한다. Windows에서는 `PYTHONUTF8=1`을 설정한다. 아래는 2026-12-22 기준 결과다.

| 위치 | 명령 | 기준 결과 |
|---|---|---|
| `frontier-core` | `uv run --locked pytest -q` | Mac Docker 테스트 DB 연결 시 93 passed |
| `frontier-analytics` | 〃 | Mac Docker 테스트 DB 연결 시 144 passed |
| `frontier-memory` | 〃 | Mac Docker 테스트 DB와 `MEMORY_TEST_MODEL_DIR` 지정 시 54 passed |
| 세 앱 | `uv run --locked ruff check .` | 통과 |
| `frontier-web` | `npm ci && npm test && npm run build` | 5 passed, 빌드 성공 |

- 각 앱에서 `docker compose --profile test up -d --wait test-db` 후 전용 DB URL을 주고 같은 명령을 실행한다. memory 한국어 평가는 `MEMORY_TEST_MODEL_DIR`에 다운로드가 끝난 실제 모델을 지정한다.
  - `CORE_TEST_DATABASE_URL=postgresql://test:test@127.0.0.1:55433/test`, `ANALYTICS_…:55434/test`, `MEMORY_…:55432/test`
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
- 작업 종류를 추가하면 `jobs/handlers.py`의 JOB_KINDS와 `api/schemas.py`의 JobKindName을 함께 고친다. 다시 실행하면 부작용이 겹치는 작업은 `max_attempts=1`.
- 정기 일정은 하나도 등록돼 있지 않다. 등록·활성화는 사용자 확인 후 한다(제안값은 NEXT_TASK).

**보안**
- CEO 화면 쿠키는 GET만 통과한다. GET에 상태를 바꾸는 동작을 넣지 않는다.
- 외부에서 온 글은 프롬프트의 참고자료 구역에만 넣는다(`context/builder.py`).
- `restore.sh`는 DB를 덮어쓴다. 사용자 확인과 `backup.sh`가 먼저다.
- `risk.paper` 정책은 기본으로 꺼져 있고 전략 계좌 주문에는 적용되지 않는다(R29).
- 서비스 토큰 교체는 `make rotate-token SERVICE=analytics`를 사용한다. 운영 또는 격리 프로젝트 옵션과 실패 복구는 README의 서비스 토큰 교체 절차를 따른다. 실제 로컬 토큰은 교체 테스트에 사용하지 않았다.
- 통합 PostgreSQL은 `infra/database/Dockerfile`에서 빌드한다. 처음 시작할 때는 `make up` 또는 Compose `up --build`로 이미지를 준비한다. 기존 볼륨이 이미 부분 초기화돼 있다면 `/ready`로 넘어가기 전에 로그와 DB 상태를 확인한다.

## 5. 사용자가 정한 것
- 기능 개발을 우선하고, 다음 작업은 에이전트가 스스로 골라 이어간다.
- **화면보다 나머지 기능이 먼저다** (2026-12-22). `frontier-web`은 초안에서 멈췄고 브라우저 확인을 하지 않았다(T43).
- 실제 AI 연결(U4), Telegram(U5), 위험 한도(U6), 유료 API, 실전 전환은 사용자가 결정하기 전에 시작하지 않는다.

## 갱신 형식
세션을 마칠 때 §1과 바뀐 규칙만 고친다. 목표·변경 파일·테스트 결과 등 이력은 PROGRESS 세션 로그에 남긴다.
