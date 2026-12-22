#!/bin/bash
# .env가 없을 때 DB 비밀번호 4개를 무작위 생성해 .env(권한 600)로 저장.
# .env가 없을 때 DB 비밀번호 4개를 무작위 생성해 .env(권한 600)로 저장.
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ ! -f .env ]; then
  umask 077
  for key in POSTGRES_PASSWORD CORE_DB_PASSWORD ANALYTICS_DB_PASSWORD MEMORY_DB_PASSWORD; do
    printf '%s=%s\n' "$key" "$(openssl rand -hex 24)"
  done > .env
fi
