# frontier-web

CEO가 보는 조회 전용 화면(React 정적 파일 + Caddy). core API(`/api/v1`)만 호출하며 주문·승인·설정 변경 기능은 없다.

```bash
npm ci
npm run mock   # 터미널 1: 가짜 데이터 서버 (비밀번호 mock)
npm run dev    # 터미널 2: http://127.0.0.1:5173
npm test && npm run build
```

통합 실행에서는 http://127.0.0.1:8080, 비밀번호는 최상위 `.env`의 `CEO_PASSWORD`.
8001 포트를 이미 쓰고 있으면 `MOCK_PORT=8011 npm run mock`, `CORE_URL=http://127.0.0.1:8011 npm run dev`.
상태: 가짜 데이터로 브라우저 확인 완료. 통합 실행 확인은 대기(최상위 `docs/PROGRESS.md` T43).
