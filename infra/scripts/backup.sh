#!/bin/bash
# 세 서비스 DB를 pg_dump(custom 포맷)로 backups/<UTC시각>/에 백업. DB 전용, 파일 백업 미포함.
# 세 서비스 DB를 pg_dump(custom 포맷)로 backups/<UTC시각>/에 백업. DB 전용, 파일 백업 미포함.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
out="backups/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$out"
for db in frontier_core frontier_analytics frontier_memory; do
  docker compose exec -T postgres pg_dump -U postgres -Fc "$db" > "$out/$db.dump"
done
printf 'DB-only backup: %s\n' "$out"
