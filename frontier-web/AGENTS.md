# frontier-web 지침

최상위 `../AGENTS.md`의 공통 지침을 따른다. 진행 기록은 최상위 `docs/`에 남긴다.

- core API만 호출한다. analytics·memory를 직접 부르지 않는다. 응답 타입의 원본은 `../frontier-core/contracts/openapi-v1.json`.
- 브라우저 세션은 조회 전용이다. 쓰기 기능을 넣으려면 인증 설계를 먼저 바꾼다(`../docs/DECISIONS.md`).
- 뉴스 제목 등 외부 글은 텍스트로만 그리고, 링크는 `safeUrl`을 거친다.
- 합성 데이터에는 표시(`Synthetic`)를 붙인다. 완료 전 `npm test`와 `npm run build`를 실행한다.
