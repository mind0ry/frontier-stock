# frontier-web

CEO가 보는 조회 전용 화면(React 정적 파일 + Caddy). core API(`/api/v1`)만 호출하며 주문·승인·설정 변경 기능은 없다.

```bash
npm ci
npm run mock   # 터미널 1: 가짜 데이터 서버 (비밀번호 mock)
npm run dev    # 터미널 2: http://127.0.0.1:5173
npm test && npm run build
```

화면: 개요, 모의투자(가상 자금), 실계좌(실제 돈, 현재 미연결), 전략 비교, 투자 판단, 직원 업무, 회의록, 학습, 뉴스·공시, 수집 현황. 계좌는 국내·미국으로 나뉜다. 기본은 어두운 모드이며 메뉴에서 바꾼다. `LIVE=1 npm run mock`은 실계좌가 연결된 상태를 흉내 낸다.

통합 실행에서는 http://127.0.0.1:8080, 비밀번호는 최상위 `.env`의 `CEO_PASSWORD`.
8001 포트를 이미 쓰고 있으면 `MOCK_PORT=8011 npm run mock`, `CORE_URL=http://127.0.0.1:8011 npm run dev`.
상태: 가짜 데이터로 브라우저 확인 완료. 통합 실행 확인은 대기(최상위 `docs/PROGRESS.md` T43).
