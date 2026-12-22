# Frontier Stock

3개 독립 애플리케이션 + 최상위 통합 운영 저장소. 별도 frontier-infra 저장소 없음.

## 시작 (Mac Docker Desktop 실행 필요)
```bash
make up
make status
```
### Windows (Docker Desktop + Git Bash, `make` 미설치 시)
```bash
bash infra/scripts/bootstrap.sh                                         # make bootstrap
docker compose -f compose.yaml -f compose.local.yaml up -d --build      # make up
docker compose -f compose.yaml -f compose.local.yaml ps                 # make status
docker compose -f compose.yaml -f compose.local.yaml down               # make down (볼륨 보존)
bash infra/scripts/backup.sh                                            # make backup
```
앱 테스트는 `uv run pytest`(uv 설치: `winget install astral-sh.uv`). 줄바꿈은 `.gitattributes`로 LF 강제된다. 콘솔 한글이 깨지면 `PYTHONIOENCODING=utf-8`. 테스트는 주로 Mac에서 진행하며 대기 목록은 `docs/PROGRESS.md` §3.

API: http://localhost:8001/docs (core), 8002 (analytics), 8003 (memory). DB는 내부 전용. `make down`은 볼륨을 보존한다. `down -v` 금지. `make backup`은 DB만 백업한다. 전체 파일/복원 자동화는 후속 작업이다.

## Git
ZIP에는 Git 이력이나 가짜 원격 주소를 포함하지 않는다. 각 앱과 최상위의 실제 private 원격 저장소를 만든 뒤 아래 절차를 진행한다. 앱별로 `git init`, `git add .`, `git commit -m "Initial scaffold"`, 원격 등록 및 push를 먼저 수행한다. 최상위에서 `git init` 후 각 기존 앱 경로에 `git submodule add <실제 앱 원격 URL> frontier-core` (analytics, memory도 동일)를 실행한다. `.gitmodules`와 gitlink를 커밋한다. 앱 변경은 앱에서 먼저 커밋/push하고 최상위에서 gitlink를 갱신한다. 원격 설정 전 최상위에서 무작정 git add . 하지 않는다.

## 개발
Claude Code 또는 Codex에 docs/MASTER_PROMPT.md 및 docs/ARCHITECTURE.md를 읽게 한다. 기술 스택은 docs/TECH_STACK.md, 파일별 역할은 docs/PROJECT_STRUCTURE.md. 현재 memory 기억 API·임베딩, core 직원·대화·업무 큐·이벤트 수신·투자 판단(MockProvider, paper 전용), analytics 수집·이벤트·outbox·백테스트·모의투자(합성 데이터)가 구현(검증 대기)되어 있다. 통합 Compose는 API 3개 + worker 2개(core-worker, analytics-outbox) + migrate 3개 + postgres. 실제 주문/실제 AI 호출/실제 시장 데이터 수집은 미구현. 각 앱의 compose는 단독 개발용으로 통합 실행과 동시에 같은 포트를 사용하지 않는다.

## Codex / Claude Code 교대 개발
진행 현황의 시작점은 `docs/PROGRESS.md`(작업 잠금, 현재 스냅샷, 체크리스트, 세션 로그)다. 두 도구 모두 AGENTS.md를 공통 원본으로 사용한다. CLAUDE.md는 이를 import한다. 시작 시 NEXT_TASK/HANDOFF/PROGRESS를 확인하고 종료 시 갱신한다. 최상위는 docs/ 아래, 앱은 각 루트에 있다. 동시에 같은 작업 트리를 수정하지 않는다.

공통 시작 프롬프트: `AGENTS.md와 지정된 문서를 읽고 현재 코드 및 변경 사항을 확인한 뒤 NEXT_TASK의 작업을 이어서 수행해. 테스트 결과와 인수인계를 기록해.`
