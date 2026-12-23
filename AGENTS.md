# Frontier Stock — 공통 개발 지침

최상위 저장소는 통합 운영, 계약, 배포, 백업 및 전체 설계 담당이다. 별도 frontier-infra 저장소를 만들지 않는다. Git은 단일 저장소(monorepo, origin `mind0ry/frontier-stock`)이며 세 앱은 하위 디렉터리로 들어 있다(코드·의존성·DB 독립성은 그대로 유지). 시작 전 README.md와 docs/{MASTER_PROMPT,ARCHITECTURE,ROADMAP,PROGRESS,DECISIONS,NEXT_TASK,HANDOFF}.md를 읽는다. 앱 수정 시 해당 앱 AGENTS.md도 읽는다. 아래 공통 절차의 진행 문서는 최상위에서는 docs/ 아래에 있다. docs/PROGRESS.md 맨 위의 작업 잠금을 시작 시 IN_PROGRESS로, 종료 시 IDLE로 갱신하고, 종료 시 전체 진행률 표와 세션 로그를 갱신한다.

## 공통 작업 절차 (Codex / Claude Code 동일)
1. 현재 저장소의 AGENTS.md, README.md, 진행 기록, NEXT_TASK.md, HANDOFF.md, DECISIONS.md를 읽고 git status/diff 및 실제 코드를 확인한다. 기록과 코드가 다르면 코드와 테스트를 조사하고 차이를 보고한다.
2. 사용자 지시와 승인된 설계를 기준으로 다음 작업 하나의 범위, 완료 조건, 테스트 계획을 정한다. 명시된 작업은 NEXT_TASK보다 우선하되 안전 제한을 우회하지 않는다. 불명확한 중대한 변경은 확인한다.
3. 기존 미커밋 변경을 보존하고 동일 파일을 다른 에이전트가 동시에 수정하지 않도록 한다. 관련 없는 리팩터링, 강제 reset, 무단 commit/push, 비밀정보 노출 금지.
4. 구현 후 해당 저장소 테스트 및 필요한 계약/통합 테스트를 실행한다. 실행 명령, 결과, 실패, 미실행 사유를 기록한다. Docker 검증 없이 통합 완료라고 쓰지 않는다.
5. 작업 종료 또는 중단 전 PROGRESS, NEXT_TASK, HANDOFF를 갱신하고 설계 변경은 DECISIONS에 기록한다. 상위 계약/통합 상태에 영향이 있으면 상위 docs에도 반영한다(접근 불가 시 인수인계에 명시).
6. 다음 에이전트는 이전 대화 없이 문서와 코드만으로 재개할 수 있어야 한다. 완료 조건을 충족하지 못한 작업은 완료 처리하지 않는다.

## 공통 안전 및 품질
- 세 앱은 독립 Git/의존성/API/DB를 유지한다. 타 서비스 소스 import 및 DB 직접 접근 금지. 계약 변경은 버전과 호환성 테스트를 함께 관리한다.
- 개발(`frontier-stock-dev`)과 운영(`frontier-stock-prod`)은 Compose로 분리하고 개발 중 확인은 개발 스택에서 한다. 운영 반영은 커밋 후 `make deploy`로만 한다. 모두 영속 볼륨 유지. down -v, DB 초기화/삭제, 운영 데이터 덮어쓰기 금지(명시 승인 없는 경우).
- 실제 주문은 비활성화한다. 유료 API 도입, 위험 정책 변경, 실전 전환은 별도 사용자 승인. 비밀은 Git/MD/로그에 기록하지 않는다.
- 모의/실전/재현/개발 데이터 구분, 출처 및 시점 보존. 확인되지 않은 수익·성능·기능 주장 금지.
- 문서의 단일 지침 원본은 AGENTS.md다. CLAUDE.md는 이를 참조하며 독자적인 상충 규칙을 만들지 않는다. 도구별 세션이나 메모리는 개발 상태의 원본이 아니다.

## 코드 및 문서 규칙
- 모든 소스·설정 파일 맨 위에 **한국어로 파일 역할 주석**을 쓴다 (Python은 모듈 docstring, YAML/TOML/Dockerfile/셸은 `#`). 코드 내 설명 주석도 한국어로 쓴다. 예외: JSON·`uv.lock` 같은 자동 생성 파일.
- 파일을 추가·삭제·이동하거나 역할이 바뀌면 같은 작업에서 docs/PROJECT_STRUCTURE.md를 갱신한다.
- 기능 개발 우선: Windows 등 환경 제약으로 실행하지 못한 테스트는 docs/PROGRESS.md의 "테스트 대기 목록"에 실행 명령과 기대 결과를 등록하고, 해당 기능은 "구현됨(검증 대기)"로 표시한다. 검증(주로 Mac)을 마치면 목록에서 옮기고 결과를 세션 로그에 남긴다. 검증 전 기능을 완료로 표시하지 않는다.
- 기술 선택은 docs/TECH_STACK.md를 따른다. 새 라이브러리 도입이나 변경은 DECISIONS와 TECH_STACK에 기록한다.

## Git 커밋 규칙
- 커밋·푸시는 **사용자가 요청할 때만** 한다. 요청을 받으면 추가 질문 없이 변경을 확인하고 커밋한다(푸시는 별도 요청 시).
- 메시지 형식: `<type>(<scope>): <한국어 요약>` + 빈 줄 + 한국어 글머리표 본문(무엇을·왜). type: feat, fix, refactor, test, docs, build, chore. scope: core, analytics, memory, infra, docs (여러 개면 쉼표, 전체면 생략).
- 서로 관련 없는 변경은 나눠서 커밋한다. `.env`, 백업, 비밀정보, 캐시는 커밋하지 않는다(`git status`로 확인).
- 사용자가 해야 할 일(계정·키·승인)은 docs/USER_ACTIONS.md에 적고, 그 항목을 기다리는 동안 다른 작업을 계속한다.
