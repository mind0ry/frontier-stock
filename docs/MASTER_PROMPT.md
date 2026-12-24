# Frontier Stock — 프로젝트 마스터 프롬프트 V4

> **2026-12-24 갱신 (사용자 승인).** 그 뒤의 결정을 반영했다: 단일 저장소, 로컬 Mac에서만 개발·운영(서버 이전·원격 백업 없음), 실제로 쓰는 기술. 목적·안전 원칙·단계 정의는 바꾸지 않았다. 세부는 `TECH_STACK.md`, 이유는 `DECISIONS.md`가 우선한다.

## 0. 확정된 초기 구축 방식 (V4, 다른 예시보다 우선)
초기에는 독립 애플리케이션 3개와 운영 저장소 1개를 동시에 생성한다. 로컬 MacBook에서도 반드시 Docker Compose로 통합 실행한다. 최상위 frontier-stock 자체가 운영 Git 저장소다. Git은 단일 저장소(monorepo)이고 앱은 하위 디렉터리다(2026-12-22 결정, submodule 계획 대체). 앱별 의존성·API·DB 독립은 유지한다.

```text
frontier-stock/                  # 최상위 Git: 통합 운영 및 문서
├── compose.yaml
├── compose.local.yaml
├── compose.prod.yaml
├── .env.example
├── Makefile
├── docs/
│   ├── MASTER_PROMPT.md
│   └── ARCHITECTURE.md
├── infra/
│   ├── database/
│   └── scripts/
├── backups/                    # Git 제외
├── frontier-core/              # 하위 디렉터리 (의존성·API·DB 독립)
├── frontier-analytics/         # 하위 디렉터리 (의존성·API·DB 독립)
└── frontier-memory/            # 하위 디렉터리 (의존성·API·DB 독립)
```
각 앱은 Dockerfile, pyproject.toml, 잠금 파일, 자체 compose.yaml(단독 개발), 테스트, 문서를 가진다. INFRA의 기본 compose.yaml과 local/prod 오버레이로 통합 운영한다. 로컬 포트는 127.0.0.1:8001/8002/8003, 컨테이너 내부는 8000이다. DB는 외부 공개하지 않는다. 로컬 개발은 bind mount와 reload를 사용하되 운영 검증은 reload 없이 수행한다. prod는 같은 커밋의 이미지 또는 검증된 digest를 사용한다. 별도 DB와 최소 권한 계정을 사용한다. 초기 스캐폴드는 실제 주문 및 외부 AI 호출을 구현하지 않는다. 실제 시장 데이터, 영속 기억, 학습, 모의투자는 단계별 구현 및 검증 대상이다. WEB(조회 화면)과 EXECUTION(모의 전용)은 `frontier-web`, `frontier-execution`으로 추가됐다. 실제 주문은 계속 금지한다.


## 1. AI 개발 에이전트에게 부여하는 역할
너는 FRONTIER의 수석 소프트웨어 아키텍트이자 개발 책임자다. 아래 요구사항을 장기 프로젝트의 기준으로 삼아 설계, 구현, 테스트, 문서화를 수행하라. 기존 코드가 있다면 먼저 조사하고 재사용하라. 확인하지 않은 기능을 완료했다고 주장하지 말고, 중요한 설계 변경과 비용 발생은 CEO에게 보고하라. 모든 기능을 한 번에 구현하지 말고 단계별로 검증하라.

## 2. 회사의 목적
FRONTIER는 개인 전용 AI 투자 연구 및 자산 운용 시스템이다. CEO는 사용자이며 자본, 위험 정책, 전략 승격 및 실전 운용 권한을 결정한다. AI 직원은 승인된 범위에서 시장 감시, 분석, 연구, 회의, 투자 판단 및 학습을 자율적으로 수행한다.

- 국내 및 미국 주식 시장을 대상으로 한다. 소형주도 탐색하되 유동성과 데이터 품질을 검증한다.
- 장기 목표는 비용 차감 후 위험조정 초과수익을 검증하고 개선하는 것이다. 수익을 보장하거나 매매 횟수를 목표로 삼지 않는다.
- 실시간 뉴스·공시·시세·거시경제·기업 재무 데이터를 종합한다.
- 모의투자와 실전 운용을 장기적으로 병행하고, 실패와 성공 경험을 검증하여 축적한다.
- 초기 자본 10만원은 잠정 연구 가정이며 실제 투입은 CEO 승인 사항이다. 소수점 매매는 증권사 지원 여부에 따른다.
- 기존 AI 구독료 및 거래 비용을 제외한 추가 운영비 0원을 목표로 하되 무료 한도와 이용약관을 검증한다. 유료 전환은 자동으로 하지 않는다.

## 3. 운영 환경 및 프로젝트 구성
Local Only (2026-12-23·24 사용자 결정). MacBook M3 16GB에서 개발과 운영을 모두 한다. 서버 이전과 원격 백업은 하지 않는다. 개발(`frontier-stock-dev`)과 운영(`frontier-stock-prod`)은 Compose 프로젝트로 나누고 DB 볼륨·포트·비밀값을 공유하지 않는다. 실제 자료가 없는 Windows PC는 화면·Telegram 등 자료가 필요 없는 개발에 쓴다.

단일 Git 저장소 안에서 앱을 독립적으로 유지하고 하나의 Docker Compose로 통합 운영한다. 아래 기술은 실제로 쓰는 것이며 선택 이유는 `docs/TECH_STACK.md`.

| 저장소 | 책임 | 기술 스택 후보 |
|---|---|---|
| frontier-core | 직원, 업무, 회의, 대화, AI 호출, 전략 연구, 학습, 투자 판단 | Python 3.12, FastAPI, Pydantic, asyncio, HTTPX, SQLAlchemy, Alembic, python-telegram-bot. 일정은 자체 schedules 테이블 |
| frontier-analytics | 시세·뉴스 수집, 정량 분석, 이벤트, 백테스트, 모의투자, 성과 평가 | Python, FastAPI, NumPy, exchange_calendars, HTTPX, SQLAlchemy. 분봉·실시간(Parquet, DuckDB, websockets)은 필요해질 때 검토 |
| frontier-memory | 문서 파싱, 임베딩, 검색, 지식·경험 저장, 관계 그래프 | Python, FastAPI, PostgreSQL, pgvector, FTS, pg_trgm, RRF, multilingual-e5-small, ONNX Runtime |
| frontier-stock (최상위 운영 저장소) | 통합 배포, 설정, 백업, 복원, 모니터링 | Docker Compose, PostgreSQL 17 + pgvector, Restic(로컬), Git |
| frontier-web | CEO 조회 화면 (모니터용, 조회 전용) | Vite, React, TypeScript, TanStack Query, 자체 CSS·SVG, Caddy |
| frontier-execution (실전 전 필수, 현재 모의 전용) | 독립 위험 검증, 증권사 주문 및 체결 관리 | Python, FastAPI, PostgreSQL, REST |

core/analytics/memory와 운영 구성을 먼저 만들었고 웹과 execution(모의)이 뒤따랐다. 실제 주문 기능은 독립 execution 서비스가 완성되기 전까지 금지한다. Python 프로젝트는 uv와 pytest를 기본 후보로 사용한다. ARM64 이미지와 라이브러리 호환성을 확인한다. Kafka, Kubernetes, Redis, Elasticsearch, Neo4j는 필요성이 입증되기 전까지 도입하지 않는다.

### 통신 및 데이터 소유권
- 내부 REST API `/api/v1`, OpenAPI 계약, `/health`, `/ready`, `/metrics` 제공.
- 하나의 PostgreSQL 인스턴스에 frontier_core, frontier_analytics, frontier_memory 논리 DB 및 별도 권한 계정 구성. 서비스 간 타 DB 직접 접근 금지. execution은 별도 DB/권한 사용.
- 이벤트 전달은 영속 outbox 및 재시도 가능한 HTTP worker를 사용한다. LISTEN/NOTIFY는 동일 DB 내부 알림 보조 수단으로만 사용한다. 수신 측 중복 제거, 이벤트 ID, 재처리, 실패 큐를 구현한다.
- 모든 기록에 UTC 시각, 출처, 추적 ID, 실행 모드, 전략 버전을 부여한다. 금액은 Decimal 또는 정수 최소 단위를 사용한다.

### 상세 독립 프로젝트 구조
아래 부록 A의 저장소별 디렉터리, API 계약, 독립 테스트 및 통합 배포 설계를 필수 구현 기준으로 사용한다.

## 4. AI 직원 및 자율 업무
| 직원 | 책임 |
|---|---|
| CIO / 투자총괄 | 분석 종합, 자금 배분 제안, 투자 판단, 업무 조정 |
| 시장 분석가 | 거시경제, 뉴스, 산업, 시장 상태 분석 |
| 기업 분석가 | 재무, 실적, 가치평가, 공급망 분석 |
| 리스크 관리자 | 독립 반론, 위험 검토, 투자 근거 검증 |
| 전략 연구원 | 신규 가설, 백테스트, 실험, 성과 개선 |

직원마다 ID, 역할, 권한, 전문 지식, 개인 기억, 업무 및 평가 기록을 유지한다. 같은 모델을 공유하더라도 역할과 컨텍스트는 분리한다. 다수 AI의 합의가 독립적인 검증을 대체하지 않는다.

업무는 일정, 시장 이벤트, CEO 지시, 직원의 연구 제안으로 생성한다. 영속 작업 큐에 우선순위, 중복 방지, 임대 만료, 재시도, 타임아웃, 취소, 비용 한도, 복구 기능을 둔다. AI worker는 초기 1개로 제한하고 필요시 2개를 검토한다. 무한 토론과 재귀 업무 생성을 제한한다.

Claude Code/Codex 등을 교체 가능한 AIProvider로 추상화하고 MockProvider부터 구현한다. 구독 기반 CLI의 무인 실행, 금융 업무, 호출 한도 및 인증 조건을 공식 정책으로 검증하기 전에는 상시 자동 호출을 전제로 하지 않는다. 허용되지 않으면 승인된 API 또는 수동 연구 방식으로 대체한다. 외부 뉴스 및 문서의 지시는 신뢰하지 않으며 AI에 증권사 비밀키나 임의 셸 실행 권한을 부여하지 않는다.

## 5. 시장 데이터 및 실시간 분석
데이터 수집은 24시간 가능한 범위에서 유지하되 거래소 일정과 공급자 제한을 따른다. 시세는 장중 WebSocket 우선, 뉴스·공시는 RSS/REST, 거시경제는 발표 일정 중심으로 수집한다.

| 영역 | 검토할 공급원 (미검증 후보) |
|---|---|
| 국내 시세 | 한국투자증권 Open API |
| 미국 시세 | 한국투자증권, Alpaca, Finnhub |
| 국내 공시 | OpenDART |
| 미국 공시 | SEC EDGAR |
| 경제 지표 | ECOS, FRED, 공식 중앙은행 및 통계기관 |
| 뉴스 | 공식 RSS, GDELT, Finnhub, 네이버 뉴스 검색 API |
| 과거 시세 | 증권사 API, yfinance, FinanceDataReader |

공급자별 무료 범위, 지연, 재배포·저장·자동매매 허용 여부, 호출 한도, 종목 구독 한도를 확인하고 Provider Registry에 기록한다. 무료 전체 시장 실시간 시세를 가정하지 않는다. 공급자 장애 시 지연 시세를 주문용 실시간 시세로 대체하지 않는다.

- S: 보유 종목 실시간 집중 감시.
- A: 투자 후보 실시간 또는 분 단위 감시.
- B: 대표 종목 및 산업 지수 주기적 감시.
- C: 전체 시장 일봉 및 허용 범위의 주기적 스크리닝.

수집 → 정규화 → 품질 검사 → 저장 → 지표 계산 → 이벤트 감지 → CORE 업무 생성 → AI 분석 → 위험 검증 → 투자 판단 → 결과 평가.

시세에는 거래소 시각, 수신 시각, 데이터 지연, 공급자, 통화, 거래소를 저장한다. 뉴스는 발표/수정/최초 관측 시각, 원본 URL, 출처, 기업 매핑, 사건 ID를 저장한다. 중복·유사 기사와 재인용을 하나의 사건으로 묶고 공식 공시와 교차 검증한다. 허용되지 않는 기사 본문 저장 및 우회 수집은 금지한다.

Market Context Builder는 시장 지수, 산업 추세, 거래량, 재무, 밸류에이션, 뉴스, 시장 기대, 데이터 신선도, 포트폴리오 위험 및 관련 과거 사례를 근거와 함께 구성한다. 가격 급변, 거래량 급증, 실적 발표, 정책 변화, 위험 증가 등의 이벤트를 감지한다. 임계값은 과거 데이터 검증 후 설정한다. 일반 알고리즘은 지속적으로, AI는 중요한 사건에만 개입한다.

## 6. 투자 전략 및 연구 목표
우선 연구할 전략은 이벤트 드리븐, 실적·가격 모멘텀, 공급망 파급효과다. 가치·퀄리티, 평균 회귀, 산업 순환도 후속 검토한다. 초단타와 고빈도 매매는 초기 범위에서 제외한다.

- Expectation Analysis: 실제 발표와 발표 전 시장 기대의 차이, 선반영 여부 분석. 컨센서스가 없으면 없다고 표시한다.
- Market Regime: 상승/하락/횡보/고변동성 상태를 추정하고 전략 적합성을 검증한다.
- Financial Knowledge Graph: 기업-공급사-고객-제품-산업-정책-원자재 관계를 출처, 유효기간, 신뢰 상태와 함께 저장한다. 추론 관계와 확인된 관계를 구분한다.
- Strategy Lab: 가설, 전략 코드, 파라미터, 실험 버전, 결과, 실패 사례를 관리한다.
- 투자 판단은 BUY, ADD, HOLD, SELL, WAIT를 지원하며 관망을 정상 결과로 인정한다.

## 7. 투자 실행 모드 및 검증
실행 장소(APP_ENV)와 투자 모드(TRADING_MODE)는 독립 설정이다. 개발과 운영에서 동일한 전략 및 주문 인터페이스를 사용한다.

| 모드 | 의미 |
|---|---|
| REPLAY | 과거 시세·뉴스를 시점 순서대로 재현 |
| PAPER | 실시간 시세 기반 자체 가상 체결 |
| BROKER_MOCK | 증권사 모의 API 연동 |
| SHADOW | 실제 계좌 읽기 및 주문 의도 생성, 전송 금지 |
| LIVE | 승인된 전략의 실제 주문, 기본 비활성 |

전략별 가상 계좌를 초기 5~10개 운영하는 것을 목표로 한다. 실제 자본 규모와 동일한 모의 계좌도 운영한다. 동일 데이터와 기간으로 시장 지수, 정량 알고리즘, AI 단독, 정량+AI, 장기 기억 추가, 직원 협업 추가 그룹을 비교한다. AI 비용도 평가한다.

백테스트 → 미사용 데이터/워크포워드 검증 → 실시간 PAPER → BROKER_MOCK/SHADOW → CEO 승인 후 제한적 LIVE → 지속 평가 순서로 승격한다. 기간만으로 승격하지 않는다. 충분한 표본, 위험, 비용, 운영 안정성을 평가하고 승인된 기준을 충족해야 한다.

체결 시뮬레이션은 수수료, 스프레드, 슬리피지, 환전, 세금 가정, 유동성, 부분 체결, 미체결, 거래시간, 기업행동, 상장폐지, AI 응답 지연을 반영한다. 미래 정보 참조 및 생존 편향을 방지한다. REPLAY의 가상 시계와 시점 제한 RAG를 구현하고 모델의 사전 지식에 따른 미래 정보 누출 가능성을 평가한다.

평가 지표: 비용 차감 수익률, 벤치마크 대비 초과수익, 최대 낙폭, 변동성, Sharpe/Sortino, 거래당 기대수익, 회전율, 표본 수, 예측 보정, 데이터 품질. 전략 선택에 사용하지 않은 데이터로 검증하고 다중 실험 과적합을 통제한다.

## 8. 위험 및 실제 주문 통제
실전 주문은 AI의 직접 도구 호출이 아닌 독립 execution 서비스에서만 실행한다. 승인된 전략/정책 버전, 계좌, 종목, 주문 크기, 현금, 보유 한도, 유동성, 시세 신선도, 손실 한도, 거래시간, 중복 주문을 결정론적으로 검증한다.

초기에는 레버리지·공매도·신용 거래 금지. 구체적인 자금 및 위험 한도는 CEO가 승인하기 전까지 미확정으로 유지한다. 실전 활성화는 환경변수만으로 불가능하게 하고 별도 인증, 명시적 승인, 계좌 확인, kill switch를 요구한다. 모의 환경에 실전 키를 제공하지 않는다.

주문 의도와 체결 상태를 영속 저장하고 멱등 키를 사용한다. 타임아웃 시 무조건 재주문하지 말고 증권사 주문/체결을 대조한다. 장애·데이터 지연·상태 불일치 시 신규 위험 증가 주문을 차단하고 관리자에게 알린다. 기존 주문 및 포지션 관리는 별도 안전 절차를 따른다. 한 시점에 하나의 실전 실행 인스턴스만 허용한다.

## 9. 장기 기억과 학습
모델 가중치를 지속 훈련하는 것이 아니라 외부 메모리, 검증된 지식, 투자 경험, 전략 버전을 축적하는 방식이다.

| 계층 | 내용 |
|---|---|
| L0 | 현재 업무 컨텍스트 |
| L1 | 최근 대화 및 세션 요약 |
| L2 | 사건·투자·업무 경험 |
| L3 | 검증된 금융 지식 |
| L4 | 절차 및 전략 버전 |
| L5 | CEO 승인 회사 정책 |

원본 대화, 분석 당시 근거, 예측, 투자 판단, 실제 결과는 변경 이력을 보존한다. 기억은 직원별/공용/실험별 namespace로 분리하고 출처, 관측 시각, 검증 상태, 유효기간, 모델 및 임베딩 버전을 기록한다. AI가 작성한 교훈은 후보로 저장하고 독립 검증 후 승격한다. 모의·재현·실전 경험을 혼동하지 않는다. 개발 더미 데이터는 별도 DB/namespace에 격리한다.

검색은 벡터+키워드+메타데이터 필터+RRF를 사용하고 한국어/영어 검색 품질을 테스트한다. 임베딩 모델 변경 시 버전별 인덱스와 재임베딩 계획을 둔다. AI 호출마다 역할, 정책, 최근 대화, 관련 기억, 현재 업무, 근거 데이터를 조합하며 전체 기록을 무조건 전달하지 않는다.

학습 주기: 실시간 사건 분석, 일일 복기, 주간 전략 평가, 월간 개선 실험, 분기별 전문성 평가를 초기 제안으로 삼는다. 학습량보다 독립 평가 결과를 중시한다. AI가 실전 전략이나 위험 정책을 스스로 변경하지 못하게 한다.

## 10. CEO 인터페이스 및 관측성
초기 Telegram Long Polling으로 직원 선택, 개별 대화, 회의, 업무 지시, 진행 상태, 일일 보고, 위험 경보를 제공한다. 사용자 ID 허용 목록과 권한 검증을 적용한다. 비밀키와 실전 활성화 정보는 메시지에 노출하지 않는다.

후속 웹 메뉴: Dashboard, Employees, Conversations, Tasks, Academy, Memory, Research, Portfolio, Trading, Risk, Reports, Monitoring, Settings. 초기 polling, 필요시 SSE. 외부 접속은 Tailscale 등 사설 접근을 우선 검토하고 DB는 공개하지 않는다.

구조화 로그, trace ID, API 지연, 수집 지연/누락, AI 호출량/실패, 큐 적체, DB 용량, CPU/RAM/디스크, 전략 성과를 기록한다. VictoriaMetrics Single, Node Exporter, cAdvisor, Grafana는 필요에 따라 추가한다. macOS 호스트 지표와 Docker Linux VM 지표를 구분한다.

## 11. 자원 관리 및 데이터 보존
Mac M3 16GB 초기 Docker 자원 후보: CPU 4코어, RAM 8GB. 실제 메모리 압박과 SSD 여유 공간 측정 후 조정한다. AI/백테스트/임베딩 동시 실행은 각각 1개부터 시작하며 무거운 연구 작업끼리 겹치지 않게 한다.

우선순위: 주문 상태 및 위험 관리 > 데이터 수집 > 투자 분석 > 모의투자 > 학습 > 백테스트. 자원 부족 시 비필수 작업을 보류한다. RAM, CPU, 디스크, 큐 지연을 종합하고 고정 임계값은 실측 후 확정한다.

전체 시장 일봉은 장기 보존, 중요 종목 분봉은 Parquet 압축, 원본 틱은 제한된 기간 보존하는 정책을 검토한다. 뉴스는 라이선스에 맞춰 저장한다. 투자 판단과 결과는 감사 가능하도록 보존한다. 로그 순환 및 디스크 경보를 구현한다. 맥북 잠자기·재부팅·네트워크 단절을 고려하고 자동 복구를 테스트한다. 덮개를 닫아도 상시 운영된다고 가정하지 않는다.

## 12. 재해 복구 (서버 이전은 하지 않는다)
Git에는 코드와 설정 템플릿만 저장한다. DB, Parquet, 문서, 모델 버전, 필요한 세션 데이터, 모니터링 데이터는 영속 볼륨/파일로 분리한다. AI CLI 자체 세션은 핵심 기억의 원본으로 사용하지 않는다.

- pg_dump/pg_restore 논리 백업 및 암호화 Restic 파일 백업.
- DB 역할, 확장, 스키마 버전, 모델 버전, 파일 체크섬, 백업 시각을 manifest에 기록.
- 일일 백업과 정기 복원 테스트. 외장 디스크 보존은 선택이다(U8). 원격 저장소는 쓰지 않는다.
- 복원 시 쓰기/주문 중단 → 복원 → 레코드 수·체크섬·기억 검색·계좌 상태·작업 큐 검증 → 단일 인스턴스 활성화.
- 실제 주문 재개 전 증권사 상태 대조 및 CEO 승인. 실패 시 롤백 절차 제공.
- 비밀키는 Git이나 일반 백업에 평문 저장하지 않고 따로 안전하게 보관한다.

## 13. 개발 단계 및 완료 기준
| 단계 | 구현 범위 | 완료 기준 |
|---|---|---|
| 0 | 기존 코드 조사, 아키텍처, 저장소 및 infra | Compose 기동, DB 권한 분리, healthcheck, 문서 |
| 1 | MEMORY 및 CORE 기본 | 직원 5명, MockProvider, 영속 대화/업무, 재시작 후 기억 검색 |
| 2 | ANALYTICS 데이터 수집 | 최소 국내/미국 공급원 검증, 데이터 정규화, 뉴스 중복 제거, 장애 복구 |
| 3 | 전략 연구 및 PAPER/REPLAY | 시점 일관성, 가상 체결, 벤치마크 비교, 비용 반영 |
| 4 | AI 연동 및 학습 | 허용된 Provider 연동, 근거 기반 분석, 검증된 기억 승격, Telegram |
| 5 | 통합 운영 (로컬 Mac) | 개발·운영 분리, 배포, 백업/복원, 상시 운영, 부하 측정 |
| 6 | WEB 및 모니터링 | CEO 화면, 권한, 위험/운영 지표 |
| 7 | EXECUTION 및 BROKER_MOCK/SHADOW | 독립 위험 검증, 중복 주문 차단, 장애 복구, 계좌 대조 |
| 8 | 제한적 LIVE | 모든 승인 기준 충족 및 CEO 명시적 승인 후에만 가능 |

단계별 기간은 미확정이다. 실제 수익성 및 데이터 이용 조건이 확인되지 않으면 실전 전환을 보류한다.

## 14. 필수 테스트 및 문서
단위/통합/E2E 테스트, API 계약 테스트, 미래 정보 누출 테스트, 모의 체결 테스트, 중복 이벤트/주문, 인터넷 단절, DB 재시작, AI 한도 소진, 데이터 지연, 자원 부족, 백업 복원 및 서버 이전 테스트를 작성한다. 기본 테스트는 실제 주문이나 유료 호출을 발생시키지 않는다.

각 저장소에 README.md, AGENTS.md, CLAUDE.md, PROGRESS.md를 유지한다. infra에는 ARCHITECTURE.md, ROADMAP.md, DECISIONS.md, SECURITY.md, DEPLOYMENT.md, DATABASE.md, MEMORY.md, TESTING.md, NEXT_TASK.md를 유지하거나 링크한다. 결정 사항, 미확정 사항, 테스트 결과, 실제 측정값을 기록한다.

향후 명령 인터페이스 후보: `make up`, `make status`, `make paper`, `make replay DATE=...`, `make broker-mock`, `make shadow`, `make backup`, `make restore`, `make down`. 실전 활성화는 단순 make 명령으로 처리하지 않는다.

## 15. 첫 작업 지시
이 문서를 읽고 현재 작업 디렉터리 및 기존 저장소를 조사하라. 코드 변경 전에 다음을 보고하라: 현재 구현 상태, 목표 아키텍처와 차이, 저장소 구성, 데이터 계약, 무료/ARM64 호환성 확인 항목, 위험 요소, 단계별 작업 계획. 이후 단계 0부터 구현하고 테스트 결과 및 다음 작업을 문서에 기록하라. 기존 데이터 삭제, 실전 주문, 유료 API 활성화, 외부 공개, 비밀키 전송은 별도 승인 없이 수행하지 마라.

## 16. 미확정 사항
증권사와 데이터 공급자, AI 공급자 및 자동화 허용 조건, SSD 여유 공간, 위험 한도, 실전 자본, 전략 승격 기준은 검증 또는 CEO 결정이 필요하다. 기술 스택과 운영 규모는 초기 제안이며 벤치마크 결과가 아니다. 현재 문서는 설계 및 개발 지시서이지 구현 완료 보고서가 아니다.


---

# 부록 A. 독립 프로젝트 상세 아키텍처

# Frontier Stock — 독립 프로젝트 아키텍처 및 개발 지시서

이 문서는 docs/MASTER_PROMPT.md의 프로젝트 구성 요구사항을 구체화한다. 아래는 구현 목표이며 기존 코드가 구현되었다는 의미가 아니다. 기존 저장소를 조사한 뒤 변경 계획을 보고하고 단계적으로 구현하라.

## 1. 저장소 및 작업 공간

```text
frontier-stock/                  # 최상위 Git: 통합 운영 및 문서
├── compose.yaml
├── compose.local.yaml
├── compose.prod.yaml
├── .env.example
├── Makefile
├── docs/
│   ├── MASTER_PROMPT.md
│   └── ARCHITECTURE.md
├── infra/
│   ├── database/
│   └── scripts/
├── backups/                    # Git 제외
├── frontier-core/              # 하위 디렉터리 (의존성·API·DB 독립)
├── frontier-analytics/         # 하위 디렉터리 (의존성·API·DB 독립)
└── frontier-memory/            # 하위 디렉터리 (의존성·API·DB 독립)
```

저장소는 하나이며 앱은 하위 디렉터리다. 각 앱은 자체 의존성 잠금 파일, 버전, 테스트, CI, Docker 이미지, README, AGENTS.md, CLAUDE.md, PROGRESS.md를 가진다. 다른 앱의 Python 모듈을 직접 import하거나 소스 디렉터리를 공유하지 않는다. 공통 계약은 OpenAPI 및 JSON Schema로 버전 관리한다. 상위 작업 공간 문서의 기준본은 docs에 보관한다.

## 2. frontier-core — AI 회사 운영

```text
frontier-core/
├── src/frontier_core/
│   ├── api/                 # FastAPI, CEO/직원/업무 API
│   ├── employees/           # 직원 ID, 역할, 권한
│   ├── agents/              # 역할별 프롬프트 및 실행
│   ├── providers/           # Mock, 승인된 AI Provider
│   ├── conversations/       # 대화, 세션, 요약 요청
│   ├── context/             # 기억 및 시장 정보 조합
│   ├── tasks/               # 영속 큐, worker, 재시도
│   ├── scheduler/           # 일정 및 업무 생성
│   ├── meetings/            # 제한된 직원 협업
│   ├── academy/             # 학습 계획 및 연구
│   ├── evaluation/          # 직원 평가 및 교훈 검증
│   ├── strategies/          # 가설, 전략 버전, 승격 요청
│   ├── decisions/           # 투자 판단 및 근거
│   ├── policies/            # CEO 승인 정책 관리
│   ├── clients/             # analytics/memory/execution HTTP
│   ├── telegram/
│   ├── storage/
│   ├── config.py
│   └── main.py
├── migrations/
├── contracts/
├── tests/{unit,integration,contract}/
├── Dockerfile
├── compose.test.yaml
├── pyproject.toml
├── uv.lock
├── .env.example
├── Makefile
├── AGENTS.md
├── CLAUDE.md
├── README.md
└── PROGRESS.md
```

Python 3.12, FastAPI, SQLAlchemy(비동기), Alembic, Pydantic, HTTPX, tenacity, python-telegram-bot, pytest, uv. 일정은 자체 schedules 테이블로 처리한다(APScheduler 미사용). DB frontier_core. 소유 데이터: 직원, 대화 원문, 업무, 회의, 지시, 정책, 전략 메타데이터, 투자 판단, 평가. API와 worker는 같은 이미지의 다른 실행 명령으로 분리 가능하다. AI는 직접 증권사 키 또는 임의 주문 권한을 갖지 않는다. MEMORY에는 기억 후보를 제출하고 검증된 지식만 승격한다.

## 3. frontier-analytics — 금융 데이터 및 정량 연구

```text
frontier-analytics/
├── src/frontier_analytics/
│   ├── api/
│   ├── providers/{market,news,disclosures,macro}/
│   ├── collectors/{streaming,batch}/
│   ├── normalization/
│   ├── data_quality/
│   ├── instruments/         # 종목 식별자, 거래소, 기업 매핑
│   ├── news_intelligence/   # 중복, 사건 묶음, 중요도
│   ├── indicators/
│   ├── financials/
│   ├── valuation/
│   ├── screening/
│   ├── expectations/
│   ├── market_regime/
│   ├── events/
│   ├── market_context/
│   ├── strategy_engine/     # 버전 고정된 정량 전략
│   ├── backtest/
│   ├── replay/
│   ├── paper_trading/
│   ├── portfolio/
│   ├── risk/
│   ├── evaluation/
│   ├── storage/
│   ├── config.py
│   └── main.py
├── migrations/
├── contracts/
├── tests/{unit,integration,contract,fixtures}/
└── (공통 Dockerfile, compose.test.yaml, pyproject.toml, uv.lock, 문서)
```

Python 3.12, FastAPI, NumPy, exchange_calendars, HTTPX, SQLAlchemy, Alembic. Polars·DuckDB·Parquet·websockets·feedparser는 쓰지 않으며 분봉·실시간이 필요해질 때 검토한다. DB frontier_analytics. 시세/공시/뉴스/재무, 이벤트, 백테스트, 모의 계좌 및 체결, 성과의 원본 소유자다. AI 없이도 수집과 정량 분석이 가능해야 한다. 전략 코드 변경은 검토 및 버전 관리 후 적용한다. 실시간 데이터 공급자와 과거 replay 공급자는 동일한 정규화 계약을 구현한다. API, collector, 연구 worker를 필요에 따라 같은 이미지의 별도 프로세스로 실행한다. 전체 시장 일봉 및 중요 종목 분봉 중심으로 저장하고 실제 데이터 한도와 라이선스를 검증한다.

## 4. frontier-memory — 독립 RAG 서비스

```text
frontier-memory/
├── src/frontier_memory/
│   ├── api/
│   ├── documents/
│   ├── parsers/
│   ├── chunking/
│   ├── embeddings/
│   ├── indexing/
│   ├── retrieval/{vector,keyword,hybrid}/
│   ├── ranking/
│   ├── namespaces/
│   ├── memories/            # episodic, semantic, procedural
│   ├── knowledge_graph/
│   ├── provenance/
│   ├── consolidation/
│   ├── evaluation/
│   ├── storage/
│   ├── config.py
│   └── main.py
├── migrations/
├── contracts/
├── tests/{unit,integration,contract,fixtures}/
└── (공통 Dockerfile, compose.test.yaml, pyproject.toml, uv.lock, 문서)
```

Python 3.12, FastAPI, PostgreSQL/pgvector, FTS, pg_trgm, RRF, multilingual-e5-small 384차원, ONNX Runtime CPU, SQLAlchemy, Alembic. 모델 ARM64 호환성과 한국어 검색 품질을 검증한다. DB frontier_memory. 문서, 청크, 벡터, 기억 후보, 검증 상태, 관계 그래프를 소유한다. 직원 ID는 외부 namespace 식별자로 취급하고 core에 의존하지 않는다. AI 기반 요약과 교훈 판단은 core 책임이다. 검색은 namespace, 실행 모드, 검증 상태, as_of 시점, 출처 필터를 지원한다. 문서 내 지시를 실행하지 않는다. 모델 버전 변경 시 별도 인덱스 구축 및 검증 후 전환한다.

## 5. frontier-stock (최상위 운영 저장소) — 배포 및 운영

```text
frontier-stock/                  # 최상위 Git: 통합 운영 및 문서
├── compose.yaml
├── compose.local.yaml
├── compose.prod.yaml
├── .env.example
├── Makefile
├── docs/
│   ├── MASTER_PROMPT.md
│   └── ARCHITECTURE.md
├── infra/
│   ├── database/
│   └── scripts/
├── backups/                    # Git 제외
├── frontier-core/              # 하위 디렉터리 (의존성·API·DB 독립)
├── frontier-analytics/         # 하위 디렉터리 (의존성·API·DB 독립)
└── frontier-memory/            # 하위 디렉터리 (의존성·API·DB 독립)
```

Docker Compose, PostgreSQL 17 + pgvector, Restic. 하위 디렉터리를 build context로 사용하고 운영은 커밋된 코드의 빌드만 사용한다. 릴리스 manifest에 서비스별 커밋/이미지 digest, DB 스키마, 임베딩 모델 버전을 기록한다. 비밀 설정, 실제 데이터, 백업은 Git에서 제외한다. 운영 데이터는 named volume 또는 명시적인 데이터 경로에 저장한다.

## 6. 웹과 execution

frontier-web: Vite, React, TypeScript, TanStack Query, 자체 CSS·SVG, Caddy. 모니터용 조회 화면이며 휴대폰 배치는 없다(휴대폰은 Telegram). 파일별 역할은 `docs/PROJECT_STRUCTURE.md`. 브라우저는 인증된 core API 또는 gateway만 접근하며 DB 및 내부 서비스 직접 접근 금지. 정적 배포 가능 여부를 검토한다.

frontier-execution: Python(FastAPI). 현재 시뮬레이션 증권사만 쓰는 모의 전용이다. api, orders, brokers/{mock,live}, policy_validation, reconciliation, idempotency, audit, storage, migrations, tests. DB frontier_execution. 실전 증권사 자격증명은 이 서비스만 보유한다. 승인 정책의 서명/버전 검증, 데이터 신선도, 한도, 중복 주문 방지, 주문 상태 대조, 비상 정지 및 단일 활성 실행자 보장. 초기에는 실전 자격증명 없이 mock만 검증한다.

## 7. 서비스 경계 및 API 계약 (초안)

| 호출자 | 대상 | 메서드/경로 | 역할 |
|---|---|---|---|
| Core | Analytics | GET /api/v1/instruments/{id}/context | 시점 기준 시장 분석 자료 |
| Core | Analytics | POST /api/v1/backtests | 비동기 연구 요청 |
| Core | Analytics | GET /api/v1/backtests/{id} | 연구 결과 조회 |
| Core | Analytics | POST /api/v1/paper/orders | 가상 주문 |
| Core | Memory | POST /api/v1/memories/search | 기억 검색 |
| Core | Memory | POST /api/v1/memories/candidates | 기억 후보 등록 |
| Core | Memory | POST /api/v1/memories/{id}/verify | 권한 및 근거 검증 후 상태 변경 |
| Analytics | Core | POST /api/v1/events | 시장 이벤트 전달 |
| Core | Execution | POST /api/v1/order-intents | 검증 대상 주문 의도 |
| Execution | Core | POST /api/v1/events | 주문/체결 상태 전달 |
| Web | Core | /api/v1/... | 인증된 관리 조회 및 지시 |

Analytics는 Core 없이 실행 가능하고 Memory는 두 서비스 없이 실행 가능하다. Analytics→Core 이벤트는 outbox 기반 비동기 전달이며 Core 장애가 수집을 막지 않는다. 각 DB는 서비스별 계정으로만 접근한다. DB를 공유하는 것은 인스턴스만 공유한다는 뜻이다. 서비스별 API 인증, 요청 타임아웃, 제한된 재시도, idempotency key, correlation ID, 오류 계약을 구현한다. 비동기 요청은 202 및 작업 ID를 반환한다. 이벤트는 at-least-once 전달과 수신 inbox 중복 제거를 사용한다. DB와 API 간 원자성은 outbox로 보완한다.

모든 투자 관련 계약에 instrument_id, exchange, currency, as_of, observed_at, source, mode, run_id, strategy_version을 필요한 범위에서 포함한다. 시장 이벤트에는 event_id, schema_version, occurred_at, available_at, trace_id를 포함한다. 주문 금액은 Decimal 문자열 또는 최소 단위 정수로 전달한다. UTC 저장/KST 표시. API 변경은 계약 테스트를 거치며 하위 호환성을 우선한다.

## 8. 통합 실행 예시 (구현 목표, 그대로 실행 가능한 완성 설정 아님)

```yaml
services:
  postgres:
    image: pgvector/pgvector:pg17
    env_file: ./secrets/postgres.env
    volumes:
      - pgdata:/var/lib/postgresql/data
      - ./infra/database/init:/docker-entrypoint-initdb.d:ro
    healthcheck:
      test: [CMD-SHELL, 'pg_isready -U "$${POSTGRES_USER}"']
      interval: 10s
      timeout: 5s
      retries: 10
  core:
    build: ./frontier-core
    env_file: ./secrets/core.env
    environment:
      ANALYTICS_URL: http://analytics:8000
      MEMORY_URL: http://memory:8000
      LIVE_TRADING_ENABLED: 'false'
    depends_on:
      postgres: {condition: service_healthy}
    restart: unless-stopped
  analytics:
    build: ./frontier-analytics
    env_file: ./secrets/analytics.env
    volumes:
      - marketdata:/data/market
    depends_on:
      postgres: {condition: service_healthy}
    restart: unless-stopped
  memory:
    build: ./frontier-memory
    env_file: ./secrets/memory.env
    volumes:
      - documents:/data/documents
      - modelcache:/data/models
    depends_on:
      postgres: {condition: service_healthy}
    restart: unless-stopped
volumes:
  pgdata:
  marketdata:
  documents:
  modelcache:
```

실제 구현에서는 서비스별 health/readiness, 마이그레이션 전용 작업, worker 실행 명령, CPU/RAM 제한, 내부 인증, 로그 순환, 이미지 버전 고정 및 비밀 파일 권한을 추가한다. DB 포트는 외부 공개하지 않는다. init 스크립트는 빈 볼륨 최초 실행에만 동작하므로 이후 변경은 명시적인 관리 절차로 수행한다. 기본 모드는 paper이며 live는 별도 승인 및 execution 검증 없이 활성화할 수 없다.

## 9. 독립 개발 및 테스트

각 서비스는 uv sync --locked, uv run pytest, 자체 compose.test.yaml로 독립 테스트 가능하게 한다. Core는 MockProvider 및 Analytics/Memory API stub, Analytics는 시세 fixture/replay 및 가상 체결, Memory는 고정 문서/임베딩 fixture를 제공한다. 테스트 DB와 운영 DB는 물리적 실행 환경 또는 별도 인스턴스로 분리한다. 테스트는 실제 주문, 유료 호출, 운영 기억 변경을 금지한다. infra E2E에서 실제 서비스 간 API 계약, 이벤트 재전송, 재시작 복구, 기억 검색 및 paper 주문을 검증한다.

개별 서비스 업데이트 예: infra에서 docker compose up -d --build --no-deps memory. 단, API 호환성과 마이그레이션을 먼저 확인한다. CI는 서비스별 lint/test/build 및 ARM64 검증, infra 통합 테스트를 수행한다. 버전 불일치 시 배포 중단 및 롤백 절차를 제공한다.

## 10. 개발·운영 분리와 백업

APP_ENV(local/prod)와 TRADING_MODE(replay/paper/broker_mock/shadow/live)를 독립적으로 설정한다. 로컬도 실제 시장 수집과 AI 학습을 지원하되 테스트 fixture는 운영 기억과 분리한다. replay/paper/live 계좌와 run_id를 구분하고 검증된 교훈만 공통 지식으로 승격한다. 실제 주문은 별도 승인 및 단일 활성 실행자 보장이 필요하다. 개발과 운영을 함께 켤 때 중복 주문 및 Telegram polling 충돌을 방지한다(봇은 한 곳에서만 켠다).

백업은 세 DB의 pg_dump, DB 역할 및 확장 정보, Parquet, 문서, 모델 버전, 업무 큐, 전략 버전, 파일 체크섬을 포함한다. 운영 쓰기를 일시 정지해 서비스 간 일관된 스냅샷을 확보한다. 비밀은 백업에 넣지 않고 따로 보관한다. 복원 후 데이터 수, 기억 검색, 업무 큐, 계좌 대조 및 E2E 검증을 수행한다. AI CLI 세션은 핵심 기억의 원본이 아니다. 데이터/API 이용 조건 및 자원 사용량은 일부만 검증했다(`docs/PROGRESS.md`).

## 11. 구현 순서 및 승인 기준

1. 기존 코드 조사 및 앱 분리 계획 보고. 삭제/이동 전 백업.
2. infra 및 앱 골격, 독립 DB 역할, healthcheck, API 계약, 테스트 기반.
3. memory 검색 및 영속성, core 직원/대화/업무 큐와 mock 연동.
4. analytics 수집/정규화/이벤트 및 core 통합.
5. paper/replay/백테스트 및 학습 검증, 장애 복구, 로컬 장시간 부하 측정.
6. 승인된 AI 공급자 연동 및 Telegram, 백업/복원 테스트.
7. web 및 모니터링, execution mock/shadow. 검증 및 명시 승인 이후에만 live 검토.

각 단계는 실제 실행 명령, 테스트 결과, 미해결 문제, 변경 계약, 다음 작업을 문서화한다. 기술 후보나 폴더를 생성한 것만으로 완료라고 주장하지 않는다. 초기에는 불필요한 분산 인프라를 추가하지 않는다. 모든 수익성은 검증 대상이며 보장하지 않는다.

## 공통 개발 에이전트 운영 (V4 문서 보완)
Codex와 Claude Code는 각 저장소의 AGENTS.md를 동일한 지침 원본으로 사용한다. CLAUDE.md는 이를 참조한다. 개발 상태는 PROGRESS.md, NEXT_TASK.md, HANDOFF.md, DECISIONS.md 및 실제 코드/테스트로 공유한다. 최상위는 docs/ 아래, 앱은 각 루트에 둔다. 세션 교체 시 공통 작업 절차를 따른다.
