# 사용자(CEO)가 해야 할 일

> AI 에이전트가 대신할 수 없거나, 사용자 승인·계정·비밀정보가 필요한 일 목록. 에이전트는 여기 있는 항목을 **임의로 진행하지 않고** 다른 작업을 계속한다.
> 완료하면 상태를 바꾸고 날짜를 적어 두면 다음 에이전트가 이어서 진행한다. 비밀값(키·토큰)은 이 파일에 쓰지 말고 `.env`에만 넣는다.

## 지금 할 일 (2026-12-23 기준, 순서대로)

방향: **실제 시세·공시 수집과 규칙 매매를 먼저 시작하고, AI 모델 결제는 미룬다.** 아래 설정을 끝내면 AI 비용 없이 실제 시세로 모의투자를 시작할 수 있다. 이전 Windows 작업은 원격 `main`에 올라가 Mac에서도 확인했다.

| 순서 | 할 일 | 끝나면 에이전트에게 할 말 |
|---|---|---|
| **0 (가장 먼저)** | **공공데이터포털 인증키 발급 (무료, 증권 계좌 불필요, 자동 승인).** [data.go.kr](https://www.data.go.kr) 가입·로그인 → [주식시세정보](https://www.data.go.kr/data/15094808/openapi.do)와 [증권상품시세정보](https://www.data.go.kr/data/15094806/openapi.do)에서 각각 **활용신청** → 마이페이지의 일반 인증키를 `.env`의 `DATA_GO_KR_API_KEY`에 입력. 국내 전 종목의 2020년 이후 일봉을 받는다 | "공공데이터 키 넣었어" |
| 1 | **KIS 모의투자 키는 발급 가능해지면 진행.** 사용자가 계좌 개설 후 20영업일 제한으로 발급 대기 중이라고 알려왔다. 발급 후 `.env`의 `KIS_APP_KEY`, `KIS_APP_SECRET`에 입력하고 `KIS_ENV=paper` 유지 | "KIS 키 넣었어" |
| 2 | **OpenDART 키 입력 완료.** 2026-12-23 Mac에서 금융감독원 API 연결을 확인했다 | — |
| 3 | **실행 환경 업데이트 허락.** Windows PC에 떠 있는 프로그램은 이전 코드다. 에이전트가 백업한 뒤 기존 DB를 보존하며 새 코드로 바꾼다 | "백업하고 최신 코드로 다시 띄워줘" |
| 4 | **관심 종목과 모의 자본 결정.** 종목은 30개까지. 정하지 않으면 에이전트가 국내 대형주 목록을 제안한다. 모의 자본은 1주 가격보다 충분히 커야 한다(예: 계좌당 1억 원) | "종목은 ○○, 자본은 ○○으로 해줘" 또는 "제안해줘" |
| 5 | **정기 수집 켜기 허락.** 에이전트가 보여 주는 시간표를 확인한다 | "시간표대로 켜줘" |

선택: `ECOS_API_KEY`·`FRED_API_KEY`(무료, 금리·환율), `SEC_USER_AGENT`(미국 공시), `NEWS_RSS_FEEDS`(이용 조건을 확인한 RSS 주소). RSS는 지나간 뉴스를 다시 받을 수 없어 일찍 넣을수록 자료가 많이 쌓인다.

수집은 PC와 Docker가 켜져 있을 때만 된다. 키 값은 채팅에 붙이지 말고 `.env`에만 넣는다.

### 나중에 할 일: AI 모델 결제 (U4)
- **2026-12-23 사용자 결정: 개발이 끝나면 Claude API를 쓴다.** 연결 시점, 모델, 월 한도는 아직 정하지 않았다. 결제와 키 입력 전에는 실제 호출을 켜지 않는다.
- 지금은 결제하지 않는다. 규칙 매매 기록이 쌓인 뒤 정한다.
- 결제한다면 클로드 **API**를 쓴다. 개인 구독(Pro·Max) 로그인을 프로그램에 연결하지 않는다. 소비자 약관이 증권 거래 용도와 허용되지 않은 자동 접속을 금지한다.
- 정할 것: 모델, 월 한도. 결제 전에 에이전트가 상업용 약관과 사용 정책의 금융 조항을 먼저 확인한다.

## `.env`에 넣을 값

프로젝트 최상위 `frontier-stock/.env`에 있는 항목을 채운다. 파일이 없으면 최상위에서 `bash infra/scripts/bootstrap.sh`를 실행한다. DB 비밀번호, 내부 서비스 토큰, `CEO_PASSWORD`, `GRAFANA_ADMIN_PASSWORD`는 이 명령이 생성하므로 발급받을 필요가 없다. 켜져 있거나 기존 DB 볼륨이 있는 환경에서는 DB 비밀번호를 임의로 바꾸지 않는다. 키와 토큰은 로컬 `.env`에만 저장한다.

| 우선순위 | 필요한 값 | 발급 방법 |
|---|---|---|
| 1 | `KIS_APP_KEY`, `KIS_APP_SECRET`, `KIS_ENV` | 한국투자증권에서 상시 모의투자 계좌를 만든 뒤 `트레이딩 → Open API → KIS Developers → 서비스 신청하기`에서 모의투자 계좌를 선택한다. 발급받은 App Key와 App Secret을 넣고 `KIS_ENV=paper`로 설정한다. 실전 계좌용으로 발급받은 키는 `real`과 짝이 맞으며 프로젝트에서는 시세 조회에만 사용한다. [KIS Developers](https://apiportal.koreainvestment.com/) |
| 1 | `OPENDART_API_KEY` | OpenDART **인증키 신청**에서 개인회원으로 신청하고 이메일 또는 **인증키 관리**에서 확인한다. [금융감독원 인증키 신청](https://opendart.fss.or.kr/uss/umt/EgovMberInsertView.do) |
| 1 | `DATA_GO_KR_API_KEY` | 위 "지금 할 일" 0번. 두 서비스를 모두 신청해야 한다. 승인 직후에는 잠시 등록되지 않은 키로 나올 수 있다 |
| 선택 | `ECOS_API_KEY` | 한국은행 ECOS Open API에 로그인하고 **인증키 신청**에서 발급받는다. [한국은행 ECOS Open API](https://ecos.bok.or.kr/api/) |
| 선택 | `FRED_API_KEY` | FRED 계정 로그인 후 **API Keys**에서 새 키를 요청한다. 사용 목적은 실제 개인 경제지표 조회 용도에 맞게 작성한다. [FRED API 키 안내](https://fred.stlouisfed.org/docs/api/api_key.html) |
| 확인 완료 | `SEC_USER_AGENT` | 영문 이름과 연락 이메일을 넣는 항목이다. 현재 Mac의 SEC 연결은 2026-12-22에 확인했다. [SEC API 안내](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) |
| 선택 | `NEWS_RSS_FEEDS` | 구독할 공식 RSS가 있을 때 `이름=RSS URL` 형식으로 넣는다. 별도 키 없이 비워 둘 수 있다. |

키를 넣은 뒤 `frontier-analytics`에서 `PYTHONPATH=src uv run --locked python -m frontier_analytics.check_providers --env-file ../.env --provider kis`로 연결을 점검한다. 마지막 인자를 `opendart`, `ecos`, `fred`, `sec_edgar`로 바꾸면 해당 공급자만 확인한다. 키 값 대신 어떤 공급자를 설정했는지만 알려주면 에이전트가 검증할 수 있다.

## 단타를 시작하려면

KIS 키(위 표의 `KIS_APP_KEY`, `KIS_APP_SECRET`)가 들어와야 1분 시세를 받을 수 있다. 키를 넣은 뒤 화면 "설정"에서 만든 계좌의 단타 몫이 가상 자금으로 돌기 시작한다. 지난 날의 1분 시세는 받을 수 없어서 연결한 날부터 쌓이고, 60거래일쯤 쌓여야 규칙이 통하는지 판단할 수 있다. 실제 돈으로 단타를 하는 것은 그 뒤에 따로 결정한다.

## 화면에서 바꿀 수 있는 것

화면의 "설정"에서 Telegram 알림 종류, 모의 계좌 만들기와 투자방식 비율, 출금 예정·입출금 기록을, "수집"에서 자동 수집 일정 켜고 끄기와 수집·연구 지금 실행을 할 수 있다. 실제 주문, 투자 판단 승인, 위험 한도는 화면에서 바꿀 수 없다. 바꾼 것은 "설정" 아래 기록에 남는다. 실계좌 메뉴는 실계좌가 연결되면, 투자 판단·직원 업무·회의록·학습 메뉴는 실제 AI가 연결되면 저절로 나온다.

## Telegram 봇 준비

1. Telegram에서 공식 [@BotFather](https://t.me/BotFather)에 `/newbot`을 보내고 표시 이름과 `bot`으로 끝나는 새 사용자명을 정한다. BotFather가 발급한 토큰을 최상위 `.env`의 `TELEGRAM_BOT_TOKEN`에 넣는다. [Telegram 봇 생성 안내](https://core.telegram.org/bots/features#botfather)
2. 생성한 봇과의 **개인 대화**에서 **Start**를 누르거나 `/start`를 보낸다. 봇을 만들기 위해 BotFather에 보낸 명령과 별개다.
3. 프로젝트 최상위에서 `python3 infra/scripts/check_telegram.py`를 실행한다. 출력된 `TELEGRAM_ALLOWED_USER_ID=숫자`의 값을 같은 `.env` 항목에 넣는다. Windows에서는 `python infra/scripts/check_telegram.py`를 사용한다. 이 도구는 봇 정보와 보낸 사람의 숫자 ID를 확인한다. [Telegram Bot API](https://core.telegram.org/bots/api#getupdates)
4. 봇을 켜려면 같은 `.env`에 `COMPOSE_PROFILES=telegram`을 추가하고(모의 주문도 쓰면 `telegram,execution`), 매일 요약을 받고 싶으면 `TELEGRAM_REPORT_TIME=19:00`처럼 한국 시각을 적는다. 코드를 커밋한 뒤 `make deploy`로 켠다. 봇 하나는 운영과 개발 중 한 곳에서만 켠다.
5. 글을 그냥 보내면 직원에게 하는 질문이 된다. "기업 분석가, 삼성전자 어때?"처럼 이름을 붙이면 그 직원이 답한다. 명령: `/task`(업무 지시), `/meeting`(회의), `/results`(최근 결과), `/new`(새 대화), `/status`, `/accounts`, `/holdings`(보유 종목과 이번에 고른 종목), `/withdraw 금액 계좌이름`(출금 예정 금액: 그만큼은 사지 않고, 모자라면 팔아서 마련. `/withdraw 0 계좌이름`으로 해제. 실제로 출금한 뒤에는 "출금했어", 돈을 더 넣었으면 "50만원 입금했어"), `/decisions`, `/report`, `/week`(한 주 요약, 토요일에는 매일 요약 대신 자동으로 온다). 보유 종목에 중요 공시가 나오거나 시세가 2거래일 넘게 밀리면 봇이 먼저 알린다. 주문과 승인은 할 수 없다. 실제 AI를 연결하기 전에는 시험용 답이 온다. 질문, 계좌 이름, 평가액, 판단 내용이 Telegram 서버를 거친다.

U4~U8은 급하지 않다. U4를 정하기 전까지 AI 직원의 답변은 시험용 가짜다.

## 전체 목록

| # | 할 일 | 왜 필요한가 | 완료 후 에이전트가 할 일 | 상태 |
|---|---|---|---|---|
| U1 | Git 원격 저장소 연결 | 맥↔윈도우 작업 동기화 | — | ✅ 2026-12-22 (단일 저장소 `mind0ry/frontier-stock`) |
| U2 | **남은 테스트 항목** (`docs/PROGRESS.md` §3) | 실제 공급자·브라우저·운영 검증 | 실행·실패 원인 수정·결과 기록 | Docker 통합 및 ARM64 빌드 확인 |
| U3 | **KIS 키 입력. OpenDART는 완료** | KIS 일봉 조회 및 OpenDART 국내 공시·재무 수집 | OpenDART 저장 검증을 먼저 하고, KIS 키 발급 후 실제 일봉을 확인한다 | OpenDART 연결 확인(2026-12-23, Mac). KIS는 계좌 개설 제한 해제 대기 |
| U3-1 | (선택) **미국 공시용 연락처**. SEC는 키 대신 호출자의 영문 이름과 이메일을 요구한다. 최상위 `.env`에 `SEC_USER_AGENT=Hong Gildong hong@example.com` 형식으로 적는다. 적은 값은 요청할 때마다 SEC로 전송된다 | 비워 두면 미국 공시·재무만 수집하지 않음 | 미국 공시·재무 수집 | ✅ 2026-12-22 Mac에서 입력 및 SEC 실제 공시·재무 확인 |
| U3-2 | (선택) **경제지표 키** (둘 다 무료). 한국은행 ECOS(https://ecos.bok.or.kr/api) → `ECOS_API_KEY`, 미국 FRED(https://fred.stlouisfed.org → My Account → API Keys) → `FRED_API_KEY` | 비워 두면 해당 지표만 수집하지 않음 | 금리·환율·물가·고용 수집(T42) | 대기 |
| U4 | **실제 AI 공급자 승인** — 사용할 공급자(Anthropic API / OpenAI API / CLI 방식)와 월 비용 한도 결정 | 현재 AI 직원 응답은 전부 MockProvider(가짜). 유료 호출은 승인 필수 | 공급자 어댑터 구현, 토큰·비용 한도 연동 | 보류. 쓴다면 Claude API(2026-12-23). 모델·월 한도·약관 확인이 남음 |
| U5 | **Telegram 봇 생성** — BotFather 토큰 발급과 본인 Telegram 사용자 ID 확인 | CEO 인터페이스 (MASTER_PROMPT §10) | 봇은 구현됨. 켠 뒤 T49 확인 | 토큰 연결 확인. 개인 대화의 `/start`와 숫자 사용자 ID 확인 대기 |
| U6 | **위험 한도·초기 자본 결정** — 모의 계좌 초기 자본(현재 가정 10만원), 종목당·일일 손실 한도 등. 모의 주문(execution)에는 1회 매수의 거래량 대비 비율과 총손실 한도도 정할 수 있다(선택) | 위험 정책은 CEO 승인 사항 (MASTER_PROMPT §8) | `risk.paper` 정책 활성화(기능 준비됨, 1회 매수 금액 한도), 손실 한도 등 추가 규칙 구현 (paper에만 적용) | 대기 |
| U7 | Mac 상시 운영 켜기: 터미널에서 `make mac-install` 실행, 데스크탑 폴더 접근 창이 뜨면 허용. Docker Desktop 설정의 로그인 시 시작은 선택 | 정기 수집을 켜기 전 | 도구 구현, 1회 점검·백업 확인 | 대기 |
| U8 | (선택) 백업을 외장 디스크에도 둘지 결정. 원격 저장소는 쓰지 않기로 함 | Restic 백업 (Phase 5) | 목적지에서 백업·복구 검증(T45) | 대기. 임시 로컬 저장소 테스트 완료 |

## 커밋·푸시
- 커밋은 사용자가 요청할 때만 에이전트가 한다 ("커밋해줘"). 푸시도 요청 시에만 한다.
