#!/bin/bash
# .env(운영) 준비. `bootstrap.sh .env.dev`는 개발용 파일을 따로 만든다: DB 비밀번호 5개와 서비스 내부 API 토큰 4개, Grafana·CEO 화면 비밀번호 중 없는 키만 무작위 생성해 추가한다(권한 600). 기존 값은 바꾸지 않는다.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
file="${1:-.env}"
case "$file" in .env|.env.dev) ;; *) echo "usage: bootstrap.sh [.env|.env.dev]" >&2; exit 2 ;; esac
touch "$file"
chmod 600 "$file" 2>/dev/null || true
# 마지막 줄에 줄바꿈이 없으면 새 항목이 그 값 뒤에 붙으므로 먼저 줄을 바꾼다
if [ -s "$file" ] && [ -n "$(tail -c1 "$file")" ]; then echo >> "$file"; fi
for key in POSTGRES_PASSWORD CORE_DB_PASSWORD ANALYTICS_DB_PASSWORD MEMORY_DB_PASSWORD \
           CORE_API_TOKEN ANALYTICS_API_TOKEN MEMORY_API_TOKEN GRAFANA_ADMIN_PASSWORD CEO_PASSWORD \
           EXECUTION_DB_PASSWORD EXECUTION_API_TOKEN; do
  if ! grep -q "^${key}=" "$file"; then
    printf '%s=%s\n' "$key" "$(openssl rand -hex 24)" >> "$file"
    echo "generated ${key}"
  fi
done
