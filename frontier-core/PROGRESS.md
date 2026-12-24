# 진행 상황

> 상위 작업 공간이 있으면 전체 현황·테스트 대기 목록은 `../docs/PROGRESS.md`가 원본이다.

## 현재 상태 (2026-12-22) — 진행률 약 74%
- 구현됨(검증 대기): 직원 5명, 대화(MockProvider·memory 컨텍스트), 업무 큐(SKIP LOCKED 임대·재시도·취소·깊이·토큰 한도)·worker·정기 일정, 이벤트 수신(중복 제거)→업무, 투자 판단(제안→독립 검토→analytics 모의 주문), analytics·memory 클라이언트.
- 구현됨(검증 대기): 내부 토큰 인증, 학습 루프 1단계(성공 업무 결과 → memory 기억 후보 outbox).
- 마이그레이션 0001~0004, uv.lock, compose(migrate·worker·test-db 55433), 계약 파일, JSON 로그·/metrics.
- 구현됨(검증 대기): Telegram 봇(`frontier_core.telegram`, 상위 T49), 대화·회의 자료 첨부, 회의의 업무 큐 실행(마이그레이션 0014).
- 미구현: 실제 AI 공급자(승인 필요).

- 구현됨(검증 대기): 기억 후보 검증 업무·승인/거절, 업무 실행 시 기억 컨텍스트, replay 업무(run_mode·as_of).
- 구현됨(검증 대기): 제한된 직원 회의, CEO 승인 정책·risk.paper 한도(마이그레이션 0005~0006).
- 구현됨(검증 대기): 업무 참고 자료(문서·지식 그래프), 투자 판단 사후 평가(마이그레이션 0007).

## 테스트
- 2026-12-24 Claude Code (Windows, 임시 PostgreSQL 16): 대화·회의 자료, Telegram 질문·지시·회의, 회의 업무 큐. 통합 포함 173 passed.
- 2026-12-24 Claude Code (Windows): Telegram 조회 봇. 101 passed, 55 skipped(통합, Docker 꺼짐).
- 2026-12-23 Claude Code (Mac): AI 포함 재생 비교(마이그레이션 0013). 통합 포함 138 passed.
- 2026-12-23 Claude Code: AI 답변 → 판단 제안, 판단 계좌 연결, 복기, 교훈 재확인(마이그레이션 0012). 통합 포함 131 passed.
- 2026-12-23 Claude Code: 과거 재생 판단(마이그레이션 0011), 비교 결과에 AI 토큰 사용량. 통합 포함 117 passed.
- 2026-12-23 Claude Code: 다음 장 시가를 기다리는 모의 주문을 `submitted`로 두고 worker가 결과 확인, 판단 지연 시간 기록. 통합 포함 116 passed.
- 2026-12-23 Claude Code: 판단의 execution 모드(주문 전송·결과 이벤트·계좌 차단 업무), 마이그레이션 0010.
- 2026-12-22 Windows Docker, 통합 포함: 92 passed. 위의 "검증 대기"는 이 확인 이전 표기이며 남은 항목은 상위 PROGRESS §3.
- Windows 임시 venv: `pytest -q` → 72 passed, 20 skipped(통합). ruff 통과. alembic 오프라인 SQL 정상.
- 대기: 통합 포함 92개 전체, 인증·학습 루프(T21~T22), worker·이벤트·판단 E2E → 상위 PROGRESS §3 T9~T11, T15~T18.

## 이력
- 2026-12-23 Claude Code: 정기 업무 휴장일 건너뛰기(마이그레이션 0009, analytics 거래일 조회). 통합 포함 99 passed.
- 2026-12-23 Claude Code: 임대를 잃은 시도의 저장 차단 회귀 테스트 3건, 강제 종료 복구 확인. 통합 포함 96 passed.
- 2026-12-22 Claude Code: 업무 프롬프트에 시세·재무·경제지표 첨부, CEO 조회 전용 로그인과 조회 대행 API.
- 2026-12-22 Claude Code: 판단 평가에 시장 대비 초과 수익률 추가(마이그레이션 0008).
- 2026-12-22 Claude Code: 판단 평가에 액면분할 반영, 업무 큐·memory outbox 지표.
- 2026-12-22 Claude Code: 공시·뉴스 이벤트 수신과 업무 생성(제목은 참고자료 구역으로 분리).
- 2026-12-22 Claude Code: 업무 참고 자료(문서·지식 그래프), 투자 판단 사후 평가(마이그레이션 0007).
- 2026-12-22 Claude Code: 제한된 직원 회의, CEO 승인 정책·risk.paper 한도(마이그레이션 0005~0006).
- 2026-12-22 Claude Code: 학습 루프 2단계·문서·replay 관련 기능 추가.
- 2026-12-22 Claude Code: 내부 인증, 학습 루프 1단계.
- 2026-12-22 Claude Code: 1-F 업무 큐·worker·일정, 이벤트 수신, 투자 판단, analytics 클라이언트.
- 2026-12-22 Claude Code: 1-E 직원·대화·MockProvider, memory 연동, 관측성.
- 초기: API 및 모듈 골격 생성.
