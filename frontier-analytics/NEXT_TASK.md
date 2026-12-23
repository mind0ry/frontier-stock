# 다음 작업

상태: 대기. 후보:
1. **국내·미국 자료 확대**(상위 NEXT_TASK 0순위). 국내 30종목과 미국 8종목의 공시·재무를 적재했다. 국내 주요계정 우선 모드는 `include_share_counts=false`, 공시 저장 전용 모드는 `publish_events=false`다.
2. 규칙 전략 비교는 `/api/v1/replay/strategy-comparisons`에서 실행한다. 사용 권한을 확인한 일봉 CSV로 실제 자료 체결을 검증한다. AI 포함 비교는 core `/replay-comparisons`로 실행한다. 범위와 완료 조건은 `../docs/NEXT_TASK.md` 1순위 참조.

analytics 전체 193개와 합성 데이터 재생 E2E는 2026-12-23 Mac에서 통과했다.
