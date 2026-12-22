# 작업 인수인계

> 다음 세션(주로 **Codex**)이 이전 대화 없이 이어가기 위한 문서. 이 파일은 현재 상태만 담는다. 세션별 이력은 `docs/PROGRESS.md` 세션 로그, 결정 이유는 `docs/DECISIONS.md`.

최종 갱신: 2026-12-22, Claude Code (Windows) → Codex

## 1. 지금 상태
- 구현 약 55%, **검증 약 2%**. 단위·계약 테스트만 통과했고 DB·Docker·서비스 간 연동은 한 번도 실행하지 않았다.
- **첫 커밋 0447949 이후의 모든 작업이 커밋되지 않았다** (Windows 작업 트리에만 있음). `git stash`·`reset`·`checkout --`·`clean`을 쓰지 않는다. 커밋은 사용자가 요청할 때만 한다.
- `.env` 없음, Docker 꺼짐 (2026-12-22 확인). AI 응답은 전부 MockProvider의 시험용 문장이다. 실제 주문 기능은 없다.

## 2. 시작 순서
1. `git status`로 미커밋 변경이 남아 있는지 확인하고 `docs/PROGRESS.md` §0 잠금을 `IN_PROGRESS`로 바꾼다.
2. 아래 §3 명령으로 기준 결과가 그대로인지 확인한다.
3. 준비된 것에 따라 고른다.

| 상황 | 할 일 |
|---|---|
| Docker가 켜져 있음 | **통합 테스트부터**: PROGRESS §3의 T6·T9·T12 → T1·T2·T5 → 서비스 간 T15~T17. 새 기능보다 먼저 한다 |
| `.env`에 키가 있음 | T35(연결 점검) → T36~T38, T40~T42. 키 값은 화면·로그·문서에 남기지 않는다 |
| 둘 다 없음 | `docs/NEXT_TASK.md` 1순위 개발 |

처음 실행하는 통합 테스트이므로 실패가 나올 수 있다. 테스트를 느슨하게 바꾸기 전에 코드 쪽 원인을 먼저 본다.

## 3. 테스트 방법과 기준 결과
uv 설치: Windows `winget install astral-sh.uv`, Mac `brew install uv`. Windows에서는 `PYTHONUTF8=1`을 설정한다. (2026-12-22 새 환경에서 아래 명령으로 확인함)

| 위치 | 명령 | 기준 결과 |
|---|---|---|
| `frontier-core` | `uv run --locked pytest -q` | 72 passed, 20 skipped |
| `frontier-analytics` | 〃 | 116 passed, 24 skipped (약 15초) |
| `frontier-memory` | 〃 | 36 passed, 15 skipped |
| 세 앱 | `uv run --locked ruff check .` | 통과 |
| `frontier-web` | `npm ci && npm test && npm run build` | 5 passed, 빌드 성공 |

- skipped는 DB가 필요한 통합 테스트 59건이다. 실행 명령은 PROGRESS §3 T6·T9·T12.
- 마이그레이션 문법만 확인: `uv run alembic upgrade head --sql`.
- `python -m`으로 실행하는 명령은 `PYTHONPATH=src`가 필요하다(pytest·alembic은 필요 없음). PowerShell은 `$env:PYTHONPATH="src"`.
- API를 바꾸면 `PYTHONPATH=src uv run python -m <패키지>.export_openapi`로 계약을 갱신한다.
- 키 점검(Docker 없이, `frontier-analytics`에서): `PYTHONPATH=src uv run python -m frontier_analytics.check_providers --env-file ../.env`

## 4. 코드를 고칠 때 지킬 것
**가격·계좌**
- 일봉은 원주가로 저장한다. 여러 날을 비교하는 코드는 `storage/adjustments.py`의 `adjusted_bars`를 거친다.
- 모의 계좌 보유 수량을 읽어 거래하는 코드는 먼저 `apply_corporate_actions`를 호출한다.
- 시장 기준 ETF는 analytics `pipelines/daily.py`와 core `evaluation/rules.py` 두 곳에 있다. 함께 바꾼다.

**시점(미래 정보 차단)**
- 모든 자료에는 `available_at`이 있고 조회는 `as_of`로 거른다. 새 자료도 같은 규칙을 따른다.
- 정정 보고서와 개정된 경제지표는 새 행으로 쌓는다. 기존 행을 고치지 않는다.
- 재무 손익은 회계연도 누적값이다(`months`).

**외부 공급자**
- 종목 ID는 `XNYS:BRK.B` 형식. KIS(`/`), SEC(`-`) 표기로 바꾸는 일은 어댑터 안에서만 한다.
- 인증키가 주소에 들어가므로 HTTP 호출은 `providers/http.py`를 쓰고 예외 문구에 주소를 넣지 않는다.
- SEC에는 사용자가 `SEC_USER_AGENT`에 직접 적은 값만 보낸다. 다른 곳에서 알게 된 이메일을 넣지 않는다.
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

## 5. 사용자가 정한 것
- 기능 개발을 우선하고, 다음 작업은 에이전트가 스스로 골라 이어간다.
- **화면보다 나머지 기능이 먼저다** (2026-12-22). `frontier-web`은 초안에서 멈췄고 브라우저 확인을 하지 않았다(T43).
- 실제 AI 연결(U4), Telegram(U5), 위험 한도(U6), 유료 API, 실전 전환은 사용자가 결정하기 전에 시작하지 않는다.

## 갱신 형식
세션을 마칠 때 §1과 바뀐 규칙만 고친다. 목표·변경 파일·테스트 결과 등 이력은 PROGRESS 세션 로그에 남긴다.
