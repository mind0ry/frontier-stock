# 다음 작업

상태: 대기. 방식: 기능 개발 우선, 실행 못 한 테스트는 `docs/PROGRESS.md` §3에 등록.
**Mac 세션이라면** 먼저 `docs/PROGRESS.md` §3 테스트 대기 목록(T1~T20)을 처리한다. 특히 T9·T12(통합 테스트), T15~T17(서비스 간 흐름).

## 1순위 — 서비스 간 내부 인증 (R8 해소)
범위: core·analytics·memory 공통 + 최상위 compose·bootstrap.
1. 서비스별 내부 토큰(예: `INTERNAL_API_TOKEN_CORE` 등)을 bootstrap.sh가 `.env`에 무작위 생성.
2. 각 서비스에 요청 헤더 `Authorization: Bearer <token>` 검사 의존성 추가. `/health`·`/ready`·`/metrics` 제외. 호출자 식별(`X-Caller-Service`)을 로그·감사에 남긴다.
3. 클라이언트(core→memory, core→analytics, analytics outbox→core)가 토큰을 보낸다.
4. 로컬 개발 편의: `AUTH_DISABLED=true`(local 기본값 false 유지 권장) 옵션, 운영 오버레이에서는 강제.
5. 테스트: 토큰 없음/틀림 401, 맞음 200. 계약 파일 갱신.

## 2순위 — 학습 루프 시작: 업무 결과 → 기억 후보
core worker가 업무를 성공 처리하면 결과 요약을 memory `POST /candidates`(namespace `employee:<id>`, kind episodic, mode는 데이터 출처에 따라 dev/paper)로 등록. 검증(verified 승격)은 risk-manager 업무 또는 CEO 승인으로만. outbox 방식(core 쪽 outbox 테이블)으로 memory 장애에 대비.

## 3순위 — analytics replay·워크포워드
가상 시계로 과거 구간의 일봉·이벤트를 시점 순으로 재생하는 replay 실행(run_id·mode=replay), 학습 구간/검증 구간 분리 백테스트, 다종목 백테스트.

## 사용자 확인이 필요한 작업 (확인 전 착수 금지)
- 실제 데이터 공급자 (KIS Open API 등): API 키·이용 조건.
- 실제 AI 공급자: 비용·자동화 허용 조건.
- Telegram: 봇 토큰·허용 사용자 ID.
- Git 원격 저장소 URL.

## 완료 조건 (공통)
기능·테스트 코드 작성, Windows에서 가능한 단위·계약 테스트 결과 기록, DB·Docker 검증은 테스트 대기 목록 등록, 문서(PROGRESS·STRUCTURE·DECISIONS) 갱신. 실제 주문·유료 호출 없음.
