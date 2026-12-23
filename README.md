# Frontier Stock

3개 독립 서비스(core·analytics·memory), 선택 실행하는 모의 주문 서비스(execution)와 CEO 조회 화면(frontier-web) + 최상위 통합 운영 저장소. 별도 frontier-infra 저장소 없음.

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

API: http://localhost:8001/docs (core), 8002 (analytics), 8003 (memory). 모의 주문 서비스는 `docker compose -f compose.yaml -f compose.local.yaml --profile execution up -d --build`로 켠다(8004, 실제 주문 없음). CEO 화면: http://127.0.0.1:8080 (비밀번호는 `.env`의 `CEO_PASSWORD`). 로컬 DB 접속은 아래 DBeaver 절을 따른다. `make down`은 볼륨을 보존한다. `down -v` 금지. `make backup`은 DB만 백업한다. 복원은 `make restore`(DB를 덮어쓰므로 확인 문구 필요).

외부 데이터 API 키 발급과 Telegram 토큰 입력·사용자 ID 확인은 [설정 안내](docs/USER_ACTIONS.md)를 따른다. Telegram 봇 토큰을 추가한 뒤 최상위에서 `python3 infra/scripts/check_telegram.py`로 연결을 확인할 수 있다.

OpenDART 공시·재무 수집이 끝나면 `python3 infra/scripts/seed_dart_memory.py XKRX:005930 XKRX:000660`으로 검색용 참고 문서를 Memory에 넣을 수 있다. SEC EDGAR는 공식 CIK를 등록한 종목에 `--provider sec_edgar XNAS:AAPL`을 지정한다. 원문 링크가 있는 실제 공시 제목과 재무 주요계정을 `shared` 문서로 적재하고, 같은 내용은 재실행해도 한 번만 저장한다. 공시 조회는 종목당 최근 2,000건, 재무는 최근 16개 결산 기간이 기본이다.

자체 모의투자에서 여러 전략을 같은 과거 시세로 비교하려면 `POST /api/v1/replay/strategy-comparisons`를 사용한다. KIS 없이 출처가 확인된 일봉 CSV도 가져올 수 있다. [전략 재생 및 CSV 사용법](frontier-analytics/README.md#자체-모의-전략-재생-비교)

### 서비스 토큰 교체

로컬 Compose가 실행 중일 때 `make rotate-token SERVICE=analytics`를 실행한다. 대상은 `core`, `analytics`, `memory` 중 하나다. 운영 오버레이는 `ROTATION_MODE=prod`를 추가한다. `make`가 없는 환경에서는 `python infra/scripts/rotate_service_token.py analytics --mode local`을 쓴다. 프로젝트나 환경 파일을 따로 지정해 기동했다면 같은 `--project-name`과 `--env-file`을 사용한다.

스크립트는 해당 토큰을 읽는 컨테이너를 찾아 작업 중 잠시 멈춘 후 재생성한다. 기동 후 `/ready`, 새 토큰 허용, 기존 토큰 거부, 호출자에서 대상 API까지의 인증을 확인한다. 검증 실패 시 이전 환경 파일과 실행 상태로 복구한다. `core` 토큰을 교체하면 기존 CEO 로그인은 다시 해야 한다. 외부에서 직접 API를 호출하는 곳에는 교체 후 `.env`의 새 토큰을 반영한다. [Docker Compose 환경 반영](https://docs.docker.com/reference/cli/docker/compose/up/)

자동 복구에 실패하면 `.env.token-rotation.bak`가 남는다. 교체 중 다른 환경 파일 수정이 없었음을 확인한 뒤 원본 `.env`를 백업 파일로 되돌리고, 위와 동일한 Compose 프로젝트에서 출력에 표시된 **교체 서비스**만 `up -d --no-deps --force-recreate --wait`로 다시 시작한다. **중지 상태로 갱신**에 표시된 서비스는 `up --no-start --no-deps --force-recreate`로 구성만 복구한다. 백업 파일에는 기존 비밀값이 있으므로 외부로 보내지 않는다.

검증된 DB 백업을 Restic에 보관하려면 저장소와 비밀번호 파일을 설정한 뒤 `make backup-archive BACKUP=backups/<UTC시각>`을 실행한다. Mac과 Windows에서 `bash infra/scripts/archive_backup.sh backups/<UTC시각>`으로도 실행할 수 있다. `RESTIC_REPOSITORY` 또는 `RESTIC_REPOSITORY_FILE`, `RESTIC_PASSWORD_FILE`의 로컬 경로는 절대 경로를 사용한다. 저장소 초기화가 필요한 경우 정한 위치에 `restic init`을 실행한다.

백업 파일을 먼저 검증하려면 `restic restore <스냅샷 ID> --verify --target <새 디렉터리>`로 받은 다음 `make restore-verify BACKUP=<복구한 백업 디렉터리>`를 실행한다. Restic 보관 대상은 세 DB 덤프, 역할 파일과 manifest다. [Restic 복원 문서](https://restic.readthedocs.io/en/stable/050_restore.html)

### DBeaver에서 로컬 DB 조회

로컬 Compose로 PostgreSQL을 올린 뒤 `bash infra/scripts/setup_dbeaver.sh`를 실행한다. DBeaver의 PostgreSQL 연결 주소는 `127.0.0.1:55430`, 사용자는 `frontier_dbeaver`, 비밀번호는 최상위 `.env`의 `DBEAVER_DB_PASSWORD`다. 볼 자료에 따라 데이터베이스를 `frontier_analytics`(공시·재무·모의투자), `frontier_memory`(검색용 자료·기억), `frontier_core`(업무·판단)로 지정한다. 기존 Memory 서비스 계정으로 연결할 때는 사용자 `frontier_memory`와 `.env`의 `MEMORY_DB_PASSWORD`를 쓴다. 포트는 로컬 오버레이가 루프백에만 바인딩한다. [Docker 포트 공개 범위](https://docs.docker.com/engine/network/port-publishing/)

### 덤프로 새 서버에 이전

1. 최종 이전 시점에는 원본에서 API와 작업자를 멈추고 쓰기 권한으로 연결한 DB 클라이언트를 닫는다. 서버가 복구될 때까지 원본을 그대로 둔다. 덤프는 `bash infra/scripts/backup.sh --quiescent`로 만든다. 이 옵션은 실행 중인 앱과 작업자를 덤프·행 수 기록이 끝날 때까지 멈췄다가 원래 실행 중이던 서비스만 다시 켠다. 원본을 이미 중지해 두면 앱은 멈춘 상태를 유지한다. 복구할 코드 버전도 준비한다. `git_dirty=true`면 해당 미커밋 변경까지 서버에 있어야 한다.
2. `backups/<UTC시각>/` 전체를 서버의 저장소로 옮긴다. DB별 custom dump, `roles.sql`, `manifest.json`이 한 묶음이다. `.env`는 별도 보안 경로에서 관리한다. 서버의 `bash infra/scripts/bootstrap.sh`는 누락된 내부 자격 증명을 생성한다. [PostgreSQL 17 덤프 형식](https://www.postgresql.org/docs/17/app-pgdump.html)
3. 서버에서 `export COMPOSE_FILE=compose.yaml:compose.prod.yaml`을 설정하고 `docker compose up -d --build --wait postgres`로 빈 볼륨의 PostgreSQL만 기동한다. 초기화가 서비스 DB와 로그인 계정을 만든다. `frontier_execution.dump`가 있는 경우 `docker compose --profile execution up --no-deps execution-db-init`을 먼저 실행한다. `roles.sql`은 역할 점검용이며 새 Compose에 일괄 실행하면 기본 역할이 충돌할 수 있다.
4. `bash infra/scripts/restore.sh backups/<UTC시각> --fresh`를 실행한다. 앱이 실행 중이거나 대상 DB에 테이블이 있는 경우 시작 전에 중단한다. 체크섬을 확인한 뒤 DB마다 한 트랜잭션으로 복원하고 행 수를 대조한다. 이 명령은 기존 DB의 장애 복구에 쓰는 `make restore`와 용도가 다르다. [PostgreSQL 17 복원](https://www.postgresql.org/docs/17/app-pgrestore.html)
5. Memory가 ONNX를 사용했다면 앱을 켜기 전에 `docker compose run --rm --no-deps memory python -m frontier_memory.embeddings.download`로 모델을 준비한다. 덤프의 `embedding_model_manifest`가 있으면 내려받은 파일의 해시와 대조한다. 파일이 달라졌으면 원본 모델 파일을 옮기거나 memory README의 재임베딩을 진행한다. 이후 `docker compose up -d --build --wait`로 앱을 올려 `/ready`, 공시·재무 조회, 문서 검색, 모의 계좌·업무를 확인한다. 원본과 새 서버에서 작업자가 동시에 돌지 않게 한다.

## Git
단일 저장소(monorepo): `https://github.com/mind0ry/frontier-stock` (main). 세 앱은 하위 디렉터리이며 코드 import·DB 공유 없이 독립성을 유지한다.
커밋·푸시는 사용자가 요청할 때 에이전트가 규칙(AGENTS.md "Git 커밋 규칙")에 맞춰 수행한다. 사용자가 해야 할 일은 `docs/USER_ACTIONS.md`.

## 개발
Claude Code 또는 Codex에 docs/MASTER_PROMPT.md 및 docs/ARCHITECTURE.md를 읽게 한다. 기술 스택은 docs/TECH_STACK.md, 파일별 역할은 docs/PROJECT_STRUCTURE.md. 현재 상태와 이어서 할 일은 docs/HANDOFF.md. 통합 Compose는 API 3개 + worker 3개(core-worker, analytics-outbox, analytics-worker) + migrate 3개 + web + postgres. SEC 공시·재무는 실제 연결을 확인했으며 KIS·OpenDART·경제지표는 키 연결 검증이 남아 있다. AI는 MockProvider를 쓰고 주문은 자체 모의투자로 처리한다. 각 앱의 compose는 단독 개발용으로 통합 실행과 동시에 같은 포트를 사용하지 않는다.

## Codex / Claude Code 교대 개발
진행 현황의 시작점은 `docs/PROGRESS.md`(작업 잠금, 현재 스냅샷, 체크리스트, 세션 로그)다. 두 도구 모두 AGENTS.md를 공통 원본으로 사용한다. CLAUDE.md는 이를 import한다. 시작 시 NEXT_TASK/HANDOFF/PROGRESS를 확인하고 종료 시 갱신한다. 최상위는 docs/ 아래, 앱은 각 루트에 있다. 동시에 같은 작업 트리를 수정하지 않는다.

공통 시작 프롬프트: `AGENTS.md와 지정된 문서를 읽고 현재 코드 및 변경 사항을 확인한 뒤 NEXT_TASK의 작업을 이어서 수행해. 테스트 결과와 인수인계를 기록해.`
