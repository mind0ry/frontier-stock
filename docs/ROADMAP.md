# 로드맵

단계 정의와 완료 기준의 원본은 `docs/MASTER_PROMPT.md` §13이다. 이 문서는 이를 실행 가능한 작업 단위로 쪼갠 계획이며, 진행 체크는 `docs/PROGRESS.md`에서 한다. 각 작업은 한 세션에서 끝낼 수 있는 크기를 목표로 하고, 끝나면 `NEXT_TASK.md`에 다음 작업 하나를 지정한다.

## Phase 0 — 통합 환경 및 기반 (구현 대부분 완료, Docker 검증·Git 남음)
완료 기준: Compose 기동, DB 권한 분리, healthcheck, 문서.
1. **0-A Docker 기동 검증**: bootstrap → build/up → 3개 API `/health` `/ready` → postgres healthy.
2. **0-B DB 격리/영속성**: 서비스 계정별 타 DB 접속 거부, `vector` 확장, `down`→`up` 데이터 유지, `backup.sh` 동작.
3. **0-C 의존성 재현성** (세 앱 완료): 앱별 `uv lock` → `uv.lock` 커밋, Dockerfile을 `uv sync --locked` 기반으로 변경(이미지 재빌드 검증).
4. **0-D Git 구성**: 앱별 git init/원격/push → 최상위 submodule 연결 (사용자 원격 URL 필요).
5. **0-E 공통 기반(앱별)** (세 앱 완료, 내부 인증만 남음): `/metrics`, 구조화 로그·correlation ID 미들웨어, 설정 모듈(`config.py`, Pydantic Settings), Alembic 초기화, `tests/{unit,integration,contract}` 구조. 앱 하나씩 진행.

## Phase 1 — MEMORY 및 CORE 기본 (코드 대부분 완료: 1-A~F, 1-G 코드 / 검증 대기)
완료 기준: 직원 5명, MockProvider, 영속 대화/업무, 재시작 후 기억 검색.
1. **1-A 계약 v1 초안**: memory `POST /api/v1/memories/search`, `/candidates`, `/{id}/verify`의 OpenAPI/JSON Schema를 `frontier-memory/contracts/`에 작성, 상위 DECISIONS에 버전 기록.
2. **1-B memory 저장소**: documents/chunks/memories 스키마(namespace, 출처, 검증 상태, as_of, 모델 버전), Alembic 마이그레이션.
3. **1-C memory 검색**: 키워드(한글 bigram FTS + pg_trgm) + 벡터(개발용 HashEmbedder) → RRF 하이브리드. 한국어 검색 테스트.
4. **1-D 임베딩 모델**: multilingual-e5-small ONNX CPU 로딩, 384차원, 모델 버전별 인덱스 (ARM64 호환성은 서버/맥에서 별도 확인).
5. **1-E core 직원/대화**: 직원 5명(CIO, 시장 분석가, 기업 분석가, 리스크 관리자, 전략 연구원), 대화 영속 저장, AIProvider 추상화 + MockProvider.
6. **1-F core 업무 큐** (구현): tasks 테이블 + 자체 SKIP LOCKED worker(우선순위, 중복 방지, 재시도, 취소, 임대 만료 복구, 토큰 한도), schedules.
7. **1-G core→memory 연동**: HTTP 클라이언트(타임아웃, 제한 재시도, idempotency key), 계약 테스트, Docker 통합 테스트로 "재시작 후 기억 검색" 검증.

## Phase 2 — ANALYTICS 데이터 수집 (기반·이벤트·outbox 구현, 실제 공급자 남음)
완료 기준: 최소 국내/미국 공급원 검증, 정규화, 뉴스 중복 제거, 장애 복구.
1. 공급자 Provider Registry(무료 한도, 지연, 저장/재배포 허용, 호출 한도) 조사·기록 — 유료 도입은 사용자 승인.
2. instruments(종목 식별자) 및 시세 정규화 계약, replay 공급자와 동일 인터페이스.
3. 일봉 배치 수집(국내 1, 미국 1) + 데이터 품질 검사.
4. 뉴스/공시 수집, 중복·사건 묶음.
5. 이벤트 감지 → outbox → core `POST /api/v1/events` (at-least-once, inbox 중복 제거).

## Phase 3 — 전략 연구 및 PAPER/REPLAY (공시 반응 규칙 구현, 재생 실행 묶음 구현, 실제 시세 비교 남음)
시점 일관성(가상 시계, 미래 정보 누출 테스트), 가상 체결(비용·슬리피지), 벤치마크 비교, 백테스트 비동기 API(202 + 작업 ID).

## Phase 4 — AI 연동 및 학습 (투자 판단·복기·교훈 재확인을 mock AI로 구현, 실제 AI·Telegram 남음)
허용된 AI Provider 연동(이용 조건 검증 후, 사용자 승인), 근거 기반 분석, 기억 후보 → 검증 → 승격, Telegram(허용 목록).

## Phase 5 — 통합 운영 (로컬 Mac)
개발·운영 분리, 배포, 상시 운영, 부하 측정, 백업/복원 자동화. 서버 이전과 원격 백업은 하지 않는다(DECISIONS 2026-12-23).

## Phase 6 — WEB 및 모니터링 / Phase 7 — EXECUTION mock/shadow / Phase 8 — 제한적 LIVE
단일 저장소의 하위 디렉터리 `frontier-execution`(DECISIONS 2026-12-23). DB·계정·토큰은 분리. 실전 주문은 EXECUTION 검증 + 사용자 명시 승인 전까지 금지.
