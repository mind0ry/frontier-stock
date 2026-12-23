# 작업 인수인계

- 2026-12-23 Claude Code (Mac): AI 포함 재생 비교의 준비 API, 규칙 신호 조회, context의 `data_source`를 추가했다(DB 변경 없음). 통합 포함 193개 통과.
- 2026-12-23 Codex (Mac): `/api/v1/replay/strategy-comparisons`와 `frontier_analytics.import_prices`를 추가했다. 작업 재시도는 계좌와 날짜별 주문을 재사용한다. 주문·평가와 기업행동은 지정한 시세 출처에 맞추고, 연구용 CSV는 출처를 명시한 백테스트·재생에서만 사용한다. OpenDART 주요계정 우선 수집과 뉴스 저장 전용 선택지도 추가했다.
- 2026-12-23 Codex (Mac): `capital_raise_pause` v1과 OpenDART 날짜 구간 수집 추가. 파일별 역할은 `../docs/PROJECT_STRUCTURE.md`, 결정은 상위 `../docs/DECISIONS.md`, 진행·테스트 대기는 `../docs/PROGRESS.md`.
- 주의: alembic 설정은 `pyproject.toml [tool.alembic]`(alembic.ini 금지). API 변경 시 `python -m frontier_analytics.export_openapi`로 계약 갱신 + DECISIONS 기록. `observability.py`(세 앱)·`errors.py`(core·analytics)는 같은 구조의 복사본이므로 수정 시 함께 맞춘다.
- 검증: Mac Docker PostgreSQL에서 단위·통합·계약 184개와 과거 재생 E2E 통과. 실제 OpenDART 공시 378건·재무 64건을 저장하고 엑셀세라퓨틱스·지슨의 원공시·정정 연결과 삼성전자·SK하이닉스의 공식 재무·주식 수 일치를 확인했다. 자회사·종속회사 증자 공시는 모회사 주식의 매매 신호에서 제외했다. 실제 일봉을 합친 전략 검증은 상위 T48.
- 다음: NEXT_TASK.md 참조.
