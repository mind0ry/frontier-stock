# 모니터링

`compose.monitoring.yaml`이 쓰는 설정이다. 켜지 않아도 서비스는 그대로 동작한다.

```bash
bash infra/scripts/bootstrap.sh   # .env에 GRAFANA_ADMIN_PASSWORD 생성
docker compose -f compose.yaml -f compose.local.yaml -f compose.monitoring.yaml up -d
```

Grafana: http://127.0.0.1:3000 (사용자 `admin`, 비밀번호는 `.env`의 `GRAFANA_ADMIN_PASSWORD`) → 대시보드 "Frontier 운영 현황".

| 파일 | 역할 |
|---|---|
| `scrape.yaml` | 지표 수집 대상 |
| `alerts.yaml` | 경고 규칙 (화면 표시만, 알림 전송은 Telegram 연동 후) |
| `grafana/datasources/`, `grafana/dashboards/` | Grafana 자동 설정과 대시보드 |

macOS·Windows에서는 서버 자원이 Docker 가상 머신 기준으로 표시된다.
