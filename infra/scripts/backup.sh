#!/bin/bash
# 통합 환경 백업: 쓰기 worker 일시 정지 → 세 서비스 DB pg_dump(custom) + DB 역할(비밀번호 제외) → manifest.json(스키마 버전·행 수·체크섬·git 커밋·모델 정보) → worker 재개.
# 사용: bash infra/scripts/backup.sh [--no-pause]   결과: backups/<UTC시각>/   (Restic 보관은 archive_backup.sh)
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077

DBS=(frontier_core frontier_analytics frontier_memory)
WORKERS=(core-worker analytics-outbox analytics-worker)
PAUSE=1
[ "${1:-}" = "--no-pause" ] && PAUSE=0

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
out="backups/${stamp}"
mkdir -p backups
mkdir "$out"

psql_q() {  # psql_q <db> <sql> : 결과를 따옴표 없는 한 줄씩 출력
  docker compose exec -T postgres psql -U postgres -d "$1" -Atc "$2"
}

resume_workers() {
  if [ "$PAUSE" = 1 ]; then
    docker compose start "${WORKERS[@]}" >/dev/null 2>&1 || true
  fi
}
trap resume_workers EXIT

if [ "$PAUSE" = 1 ]; then
  # 업무 실행·이벤트 전달을 멈춰 서비스 간 일관성을 높인다 (API 쓰기는 계속 가능하므로 완전한 정지는 아니다).
  docker compose stop "${WORKERS[@]}" >/dev/null 2>&1 || true
fi

docker compose exec -T postgres pg_dumpall -U postgres --roles-only --no-role-passwords > "$out/roles.sql"
for db in "${DBS[@]}"; do
  docker compose exec -T postgres pg_dump -U postgres -Fc "$db" > "$out/$db.dump"
done
resume_workers
trap - EXIT

# manifest 작성
{
  echo "{"
  echo "  \"created_at\": \"${stamp}\","
  echo "  \"git_commit\": \"$(git rev-parse HEAD 2>/dev/null || echo unknown)\","
  echo "  \"git_dirty\": $( [ -n "$(git status --porcelain 2>/dev/null)" ] && echo true || echo false ),"
  echo "  \"paused_workers\": $( [ "$PAUSE" = 1 ] && echo true || echo false ),"
  echo "  \"postgres_version\": \"$(psql_q postgres 'SHOW server_version' | tr -d '\r')\","
  echo "  \"databases\": {"
  first_db=1
  for db in "${DBS[@]}"; do
    [ $first_db = 1 ] || echo ","
    first_db=0
    version="$(psql_q "$db" 'SELECT version_num FROM alembic_version' 2>/dev/null | tr -d '\r' || true)"
    extensions="$(psql_q "$db" "SELECT string_agg(extname || '=' || extversion, ',') FROM pg_extension" | tr -d '\r')"
    sha="$(sha256sum "$out/$db.dump" | cut -d' ' -f1)"
    printf '    "%s": {"file": "%s.dump", "sha256": "%s", "alembic_version": "%s", "extensions": "%s", "row_counts": {' \
      "$db" "$db" "$sha" "$version" "$extensions"
    first_table=1
    for table in $(psql_q "$db" "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename" | tr -d '\r'); do
      count="$(psql_q "$db" "SELECT count(*) FROM \"$table\"" | tr -d '\r')"
      [ $first_table = 1 ] || printf ', '
      first_table=0
      printf '"%s": %s' "$table" "$count"
    done
    printf '}}'
  done
  echo ""
  echo "  },"
  echo "  \"roles_sha256\": \"$(sha256sum "$out/roles.sql" | cut -d' ' -f1)\","
  model_manifest="$(docker compose exec -T memory cat /data/models/multilingual-e5-small/manifest.json 2>/dev/null | tr -d '\r\n' || true)"
  echo "  \"embedding_model_manifest\": ${model_manifest:-null}"
  echo "}"
} > "$out/manifest.json"

printf 'backup written: %s\n' "$out"
printf 'note: .env(비밀값)는 백업에 포함하지 않는다. 별도의 안전한 경로로 옮길 것.\n'
