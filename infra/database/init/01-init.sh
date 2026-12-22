#!/bin/bash
# postgres 최초 기동(빈 볼륨) 시 1회 실행. 서비스별 DB·로그인 계정 생성, PUBLIC 접속 차단, memory DB에 vector 확장 설치.
# postgres 최초 기동(빈 볼륨) 시 1회 실행. 서비스별 DB·로그인 계정 생성, PUBLIC 접속 차단, memory DB에 vector 확장 설치.
set -euo pipefail
for svc in core analytics memory; do
  var="${svc^^}_DB_PASSWORD"
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres -v role="frontier_$svc" -v pw="${!var}" <<'SQL'
CREATE ROLE :"role" LOGIN PASSWORD :'pw';
CREATE DATABASE :"role" OWNER :"role";
REVOKE CONNECT ON DATABASE :"role" FROM PUBLIC;
SQL
done
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname frontier_memory -c 'CREATE EXTENSION IF NOT EXISTS vector;'
