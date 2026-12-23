# 작업 인수인계

- 2026-12-23 Claude Code (Mac): `src/frontier_core/replay/`에 AI 포함 재생 비교를 추가했다. 한 단계씩 진행하며 끊겨도 이어진다. 판단 계좌 연결은 재생 실행별로 나뉜다. 결정과 한계는 상위 `../docs/DECISIONS.md`.
- 2026-12-22 Claude Code (Windows): 기능 확장(검증 대기). 파일별 역할은 `../docs/PROJECT_STRUCTURE.md`, 결정은 상위 `../docs/DECISIONS.md`, 진행·테스트 대기는 `../docs/PROGRESS.md`.
- 주의: alembic 설정은 `pyproject.toml [tool.alembic]`(alembic.ini 금지). API 변경 시 `python -m frontier_core.export_openapi`로 계약 갱신 + DECISIONS 기록. `observability.py`(세 앱)·`errors.py`(core·analytics)는 같은 구조의 복사본이므로 수정 시 함께 맞춘다.
- 검증: 단위·계약 테스트 통과. 통합 테스트도 통과(2026-12-22 Windows Docker). 실행 방법은 `../docs/HANDOFF.md` §3.
- 다음: NEXT_TASK.md 참조.
