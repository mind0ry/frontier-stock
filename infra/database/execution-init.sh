#!/bin/bash
# frontier_execution DB와 로그인 계정을 준비하는 1회성 작업(execution 프로필). 이미 쓰던 postgres 볼륨에도 추가할 수 있게 여러 번 실행해도 안전하다.
set -euo pipefail
[ -n "${EXECUTION_DB_PASSWORD:-}" ] || { echo 'EXECUTION_DB_PASSWORD가 없습니다. infra/scripts/bootstrap.sh를 먼저 실행하세요.' >&2; exit 1; }
export PGPASSWORD="$POSTGRES_PASSWORD"
psql -X -v ON_ERROR_STOP=1 -h postgres -U postgres -d postgres -v pw="$EXECUTION_DB_PASSWORD" <<'SQL'
SELECT 'CREATE ROLE frontier_execution LOGIN' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'frontier_execution') \gexec
ALTER ROLE frontier_execution PASSWORD :'pw';
SELECT 'CREATE DATABASE frontier_execution OWNER frontier_execution'
 WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'frontier_execution') \gexec
REVOKE CONNECT ON DATABASE frontier_execution FROM PUBLIC;
SQL
