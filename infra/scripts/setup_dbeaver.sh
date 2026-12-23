#!/bin/bash
# 로컬 PostgreSQL에 대화형 조회 계정을 만든다. 비밀번호는 .env에만 남기고 psql의 \password로 적용한다.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077

[ -f .env ] || { echo "먼저 bash infra/scripts/bootstrap.sh를 실행하세요." >&2; exit 1; }
compose=(docker compose -f compose.yaml -f compose.local.yaml)
port="$("${compose[@]}" port postgres 5432)"
[ "$port" = "127.0.0.1:55430" ] || { echo "로컬 Compose에서 127.0.0.1:55430을 먼저 여세요." >&2; exit 1; }

password="$(sed -n 's/^DBEAVER_DB_PASSWORD=//p' .env | tr -d '\r')"
if [ -z "$password" ]; then
  password="$(openssl rand -hex 24)"
  chmod 600 .env
  if grep -q '^DBEAVER_DB_PASSWORD=' .env; then
    echo ".env에서 빈 DBEAVER_DB_PASSWORD 줄을 지우고 다시 실행하세요." >&2
    exit 1
  fi
  printf '\nDBEAVER_DB_PASSWORD=%s\n' "$password" >> .env
fi
[[ "$password" =~ ^[[:xdigit:]]{48}$ ]] || { echo "DBEAVER_DB_PASSWORD 형식을 확인하세요." >&2; exit 1; }

"${compose[@]}" exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d postgres <<'SQL'
SELECT 'CREATE ROLE frontier_dbeaver NOLOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'frontier_dbeaver') \gexec
GRANT pg_read_all_data TO frontier_dbeaver;
GRANT CONNECT ON DATABASE frontier_core, frontier_analytics, frontier_memory TO frontier_dbeaver;
ALTER ROLE frontier_dbeaver SET default_transaction_read_only = on;
SQL
printf '%s\n%s\n' "$password" "$password" |
  "${compose[@]}" exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d postgres -c '\password frontier_dbeaver'
"${compose[@]}" exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d postgres -c 'ALTER ROLE frontier_dbeaver LOGIN'
echo "DBeaver: 127.0.0.1:55430, 사용자 frontier_dbeaver, 비밀번호는 .env의 DBEAVER_DB_PASSWORD"
