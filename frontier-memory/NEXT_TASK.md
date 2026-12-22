# 다음 작업

상태: 대기. 후보:
1. **(Mac) 검증**: 통합 테스트(상위 PROGRESS §3 T6), ONNX 모델 다운로드·검색 품질(T14, T8). 문제 없으면 기본 `EMBEDDING_BACKEND`를 onnx로 바꾸는 결정을 DECISIONS에 기록.
2. **문서 수집**: documents/chunks 테이블, PDF(pypdf)·HTML(trafilatura) 파서, 청크 분할, 문서 검색(namespace·출처·as_of), 문서 내 지시 무시 원칙.
3. **기억 통합(consolidation)**: 중복·유사 기억 묶기, superseded 처리 보조.
4. 내부 인증(상위 NEXT_TASK 1순위)과 함께 진행.

완료 조건: 기능 코드·테스트 작성, 실행 못 한 테스트는 상위 테스트 대기 목록에 등록.
