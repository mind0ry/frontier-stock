# 진행 상황

> 상위 작업 공간이 있으면 전체 현황·테스트 대기 목록은 `../docs/PROGRESS.md`가 원본이다.

## 현재 상태 (2026-12-22) — 진행률 약 65%
- 구현됨(검증 대기): 기억 API v1 — 후보 등록(멱등), 단건 조회, 상태 전이(이력 보존), 하이브리드 검색(한글 bigram FTS + trigram + HashEmbedder 벡터, RRF, namespace/status/kind/mode/source/as_of 필터).
- 구현됨: Alembic 0001 마이그레이션, uv.lock + uv Dockerfile, compose `migrate`·`test-db`(test 프로필), 계약 `contracts/openapi-v1.json`.
- 구현됨(모델 검증 대기): multilingual-e5-small ONNX 임베더, 모델 다운로드(manifest), 재임베딩 스크립트, 모델 볼륨. JSON 로그·/metrics.
- 구현됨: 내부 토큰 인증.
- 시점별 기억 상태 조회(`point_in_time`) 구현·통합 테스트 통과 (2026-12-23).

- 구현됨(검증 대기): 기억 목록 조회, 문서 수집(텍스트·HTML·PDF, 청크·색인·임베딩, 중복 방지)·청크 검색.
- 구현됨(검증 대기): 지식 그래프(마이그레이션 0003).
- 구현됨(검증 대기): 기억 통합(유사 묶음 제안·병합), 그래프 mentions.

## 테스트
- 2026-12-22 Windows Docker, 통합 포함: 52 passed. 위의 "검증 대기"는 이 확인 이전 표기이며 남은 항목은 상위 PROGRESS §3.
- Windows 임시 venv: `python -m pytest -q` → 36 passed, 15 skipped(통합). `ruff check` 통과. `alembic upgrade head --sql` 정상.
- 대기: 통합 포함 51개 전체, 이미지 ARM64 빌드, 한국어 검색 품질, ONNX 모델 → 상위 PROGRESS §3 T6~T8, T14.

## 이력
- 2026-12-23 Claude Code: ONNX 임베딩을 한 문장씩 추론해 속도 개선, 실제 한국어 PDF 등록·검색 확인. 통합·모델 포함 54 passed.
- 2026-12-22 Claude Code: 기억 통합(유사 묶음 제안·병합), 그래프 mentions.
- 2026-12-22 Claude Code: 지식 그래프(마이그레이션 0003).
- 2026-12-23 Claude Code: 문서 지연 임베딩(`defer_embedding`, `pending_chunks`), 마이그레이션 0004.
- 2026-12-22 Claude Code: 학습 루프 2단계·문서·replay 관련 기능 추가.
- 2026-12-22 Claude Code: 내부 인증.
- 2026-12-22 Claude Code: ONNX 임베딩·다운로드·재임베딩, 관측성.
- 2026-12-22 Claude Code: 기억 API v1 구현, 파일별 한국어 주석.
- 초기: API 및 모듈 골격 생성.
