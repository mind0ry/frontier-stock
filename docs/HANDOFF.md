# 작업 인수인계

> 직전 세션 → 다음 세션 전달용 요약. 상세 이력은 `docs/PROGRESS.md` 세션 로그.

## 2026-12-22 — Claude Code (Windows) — 업무 큐·이벤트 흐름·투자 판단, 백테스트·모의투자, ONNX 임베딩
- 목표: 진행률 최대화 (구현 기준 16% → 약 29%).
- 변경: core(업무 큐·worker·일정·이벤트 수신·투자 판단·analytics 클라이언트), analytics(지표·이벤트 감지·outbox·publisher·Market Context·백테스트·모의투자), memory(ONNX 임베딩·다운로드·재임베딩), compose(core-worker, analytics-outbox, 모델 볼륨). 파일별 역할은 `docs/PROJECT_STRUCTURE.md`.
- 테스트: core 35 / analytics 31 / memory 24 passed (통합 30개는 DB 없어 skip), ruff·alembic SQL·compose 설정 OK.
- 미완료/장애: Docker·DB·서비스 간 흐름·모델 다운로드 미검증 (T1~T20). Git 미초기화.
- 주의:
  - 업무 큐는 procrastinate가 아니라 자체 구현(`tasks/service.py`의 SKIP LOCKED SQL). TECH_STACK 갱신됨.
  - 이벤트 계약 원본은 `frontier-analytics/contracts/events/market-event-v1.schema.json`. 바꾸면 core `events/schemas.py`와 계약 테스트를 함께 맞춘다.
  - 투자 판단은 DB 제약으로 `mode='paper'`만 가능. 실전 경로를 추가하지 않는다.
  - JSON 파일을 셸 heredoc으로 쓰면 `\d` 같은 이스케이프가 깨질 수 있다 → Edit/Write 도구 사용.
- 다음 작업: `docs/NEXT_TASK.md` (1순위 내부 인증). Mac이면 테스트 대기 목록 먼저.
- 관련 커밋: 없음 (Git 미초기화). 운영 영향: 없음.

## 갱신 형식
작업 ID/날짜, 목표, 변경 파일, 테스트 명령과 결과, 미완료 및 장애, 다음 작업, 관련 커밋(있을 때), 운영 영향. 최근 1~2개만 유지한다(전체 이력은 PROGRESS 세션 로그).
