# frontier-web

CEO가 보는 화면(React 정적 파일 + Caddy). core API(`/api/v1`)만 호출한다. "제어" 화면에서만 바꿀 수 있고(알림, 자동 일정, 작업 실행, 모의 계좌, 출금 예정·입출금) 주문·승인·위험 정책 기능은 없다.

```bash
npm ci
npm run mock   # 터미널 1: 가짜 데이터 서버 (비밀번호 mock)
npm run dev    # 터미널 2: http://127.0.0.1:5173
npm test && npm run build
```

메뉴: 개요, 모의투자(가상 자금), 계좌 비교, 조건 연구, 뉴스·공시, 수집, 설정. 실계좌는 연결된 뒤, 투자 판단·직원 업무·회의록·학습은 실제 AI가 연결된 뒤 메뉴에 나온다. 계좌는 국내·미국으로 나뉜다. 기본은 어두운 모드이며 메뉴에서 바꾼다. `LIVE=1 npm run mock`은 실계좌가 연결된 상태를 흉내 낸다.

통합 실행에서는 http://127.0.0.1:8080, 비밀번호는 최상위 `.env`의 `CEO_PASSWORD`.
8001 포트를 이미 쓰고 있으면 `MOCK_PORT=8011 npm run mock`, `CORE_URL=http://127.0.0.1:8011 npm run dev`.
상태: 가짜 데이터로 브라우저 확인 완료. 통합 실행 확인은 대기(최상위 `docs/PROGRESS.md` T43).
