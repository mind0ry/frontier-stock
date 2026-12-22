# 사용자(CEO)가 해야 할 일

> AI 에이전트가 대신할 수 없거나, 사용자 승인·계정·비밀정보가 필요한 일 목록. 에이전트는 여기 있는 항목을 **임의로 진행하지 않고** 다른 작업을 계속한다.
> 완료하면 상태를 바꾸고 날짜를 적어 두면 다음 에이전트가 이어서 진행한다. 비밀값(키·토큰)은 이 파일에 쓰지 말고 `.env`에만 넣는다.

## 지금 할 일 (순서대로)

1. ✅ **커밋·푸시** — 2026-12-22 완료. 맥에서는 `git pull`로 받는다. `.env`는 Git에 올라가지 않으므로 PC마다 따로 만든다.
2. ✅ **`.env` 만들기** — 이 Windows PC는 완료(2026-12-22). 맥에서는 다시 해야 한다: 최상위 폴더에서 Git Bash로 `bash infra/scripts/bootstrap.sh`를 실행한다. DB 비밀번호와 화면 비밀번호가 자동으로 채워진다.
   `.env.example`을 복사해서 만들지 않는다(예시 비밀번호가 그대로 남는다).
3. **키 추가** — 만들어진 `.env` 맨 아래에 다음 줄을 붙이고 값을 채운다. 키를 채팅에 붙여 넣지 않는다.

   ```
   # 필수 (한국투자증권, OpenDART)
   KIS_APP_KEY=
   KIS_APP_SECRET=
   KIS_ENV=paper
   OPENDART_API_KEY=
   # 선택 (무료): 경제지표
   ECOS_API_KEY=
   FRED_API_KEY=
   # 선택: 미국 공시·재무. 적은 이름과 이메일이 SEC로 전송된다
   SEC_USER_AGENT=
   ```

   `KIS_ENV`는 모의투자 키면 `paper`, 실전 키면 `real`. 어느 쪽이든 시세 조회에만 쓴다.
   발급: 한국투자증권 https://apiportal.koreainvestment.com · OpenDART https://opendart.fss.or.kr · 한국은행 https://ecos.bok.or.kr/api · FRED https://fred.stlouisfed.org
4. **연결 점검 요청** — 키를 넣은 뒤 Docker Desktop이 켜진 상태에서 에이전트에게 "키 넣었어, 연결 점검해줘"라고 말한다.

나머지(U4~U8)는 급하지 않지만, **AI 직원이 실제로 분석하려면 U4 결정이 필요하다.** 지금 답변은 시험용 문장이다.

## 전체 목록

| # | 할 일 | 왜 필요한가 | 완료 후 에이전트가 할 일 | 상태 |
|---|---|---|---|---|
| U1 | Git 원격 저장소 연결 | 맥↔윈도우 작업 동기화 | — | ✅ 2026-12-22 (단일 저장소 `mind0ry/frontier-stock`) |
| U2 | **테스트 대기 목록 실행** (`docs/PROGRESS.md` §3, 맥·윈도우 모두 가능) — Docker Desktop 실행, uv 설치(`brew install uv` / `winget install astral-sh.uv`) 후 에이전트에게 "테스트 대기 목록 실행해줘" 요청 | 지금까지 구현은 DB·Docker 미검증 (검증 기준 진행률 약 2%) | 실행·실패 원인 수정·결과 기록 | ✅ 2026-12-22 Windows에서 실행. 키·화면·ARM64 항목만 남음 |
| U3 | **실제 데이터 API 키 입력** (어댑터 준비됨). ① 한국투자증권 Open API 앱키·시크릿 ② OpenDART 인증키(무료). 최상위 `.env`에 `KIS_APP_KEY`, `KIS_APP_SECRET`, `KIS_ENV`(모의투자 키면 paper, 실전 키면 real), `OPENDART_API_KEY`를 적는다. 키를 채팅에 붙여 넣지 않는다 | 현재 합성 데이터만 있어 분석·백테스트 결과에 의미가 없음 | 연결 점검(T35) → 실제 일봉·공시 수집 → 이용 약관 확인·기록 | 대기 (2026-12-22 저녁 입력 예정) |
| U3-1 | (선택) **미국 공시용 연락처**. SEC는 키 대신 호출자의 영문 이름과 이메일을 요구한다. 최상위 `.env`에 `SEC_USER_AGENT=Hong Gildong hong@example.com` 형식으로 적는다. 적은 값은 요청할 때마다 SEC로 전송된다 | 비워 두면 미국 공시·재무만 수집하지 않음 | 미국 공시·재무 수집(T40, T41) | 대기 |
| U3-2 | (선택) **경제지표 키** (둘 다 무료). 한국은행 ECOS(https://ecos.bok.or.kr/api) → `ECOS_API_KEY`, 미국 FRED(https://fred.stlouisfed.org → My Account → API Keys) → `FRED_API_KEY` | 비워 두면 해당 지표만 수집하지 않음 | 금리·환율·물가·고용 수집(T42) | 대기 |
| U4 | **실제 AI 공급자 승인** — 사용할 공급자(Anthropic API / OpenAI API / CLI 방식)와 월 비용 한도 결정 | 현재 AI 직원 응답은 전부 MockProvider(가짜). 유료 호출은 승인 필수 | 공급자 어댑터 구현, 토큰·비용 한도 연동 | 대기 |
| U5 | **Telegram 봇 생성** — BotFather로 봇 토큰 발급, 본인 Telegram 사용자 ID 확인 | CEO 인터페이스 (MASTER_PROMPT §10) | python-telegram-bot long polling 구현, 허용 사용자 제한 | 대기 |
| U6 | **위험 한도·초기 자본 결정** — 모의 계좌 초기 자본(현재 가정 10만원), 종목당·일일 손실 한도 등 | 위험 정책은 CEO 승인 사항 (MASTER_PROMPT §8) | `risk.paper` 정책 활성화(기능 준비됨, 1회 매수 금액 한도), 손실 한도 등 추가 규칙 구현 (paper에만 적용) | 대기 |
| U7 | (선택) Oracle Cloud ARM 서버 확보 | 서버 이전 단계(Phase 5) | 배포·백업·복원 절차 구현·검증 | 대기 |
| U8 | (선택) 백업 저장 위치 결정 — 외장 디스크 또는 무료 원격 저장소 | Restic 백업 (Phase 5) | 백업 스크립트 확장 | 대기 |

## 커밋·푸시
- 커밋은 사용자가 요청할 때만 에이전트가 한다 ("커밋해줘"). 푸시도 요청 시에만 한다.
