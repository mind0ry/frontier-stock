#!/bin/bash
# 통합 환경 백업: 쓰기 worker 일시 정지 → 서비스별 DB pg_dump(custom) + DB 역할(비밀번호 제외) → manifest.json(스키마 버전·행 수·체크섬·git 커밋·모델 정보) → worker 재개.
# 사용: bash infra/scripts/backup.sh [--quiescent|--no-pause]   결과: backups/<UTC시각>/
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077

DBS=(frontier_core frontier_analytics frontier_memory)
WORKERS=(core-worker analytics-outbox analytics-worker)
# execution은 선택 프로필이다. DB가 있으면 백업하고 worker는 실행 중일 때만 멈췄다 켠다.
exists="$(docker compose exec -T postgres psql -U postgres -Atc "SELECT 1 FROM pg_database WHERE datname = 'frontier_execution'" | tr -d '\r')"
[ "$exists" = 1 ] && DBS+=(frontier_execution)
for worker in execution-worker execution-outbox; do
  [ -n "$(docker compose --profile execution ps -q --status running "$worker")" ] && WORKERS+=("$worker")
done
WRITE_MODE=workers
case "${1:-}" in
  "") ;;
  --no-pause) WRITE_MODE=online ;;
  --quiescent) WRITE_MODE=quiescent ;;
  *) echo "usage: backup.sh [--quiescent|--no-pause]" >&2; exit 2 ;;
esac
[ "$#" -le 1 ] || { echo "backup.sh accepts one option" >&2; exit 2; }

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
out="backups/${stamp}"
mkdir -p backups
mkdir "$out"
model_manifest="$(docker compose exec -T memory cat /data/models/multilingual-e5-small/manifest.json 2>/dev/null | tr -d '\r\n' || true)"

psql_q() {  # psql_q <db> <sql> : 결과를 따옴표 없는 한 줄씩 출력
  docker compose exec -T postgres psql -U postgres -d "$1" -Atc "$2"
}

RESUME=()
resume_services() {
  if [ "${#RESUME[@]}" -gt 0 ]; then
    docker compose --profile execution start "${RESUME[@]}" >/dev/null
  fi
}
trap resume_services EXIT

if [ "$WRITE_MODE" != online ]; then
  running="$(docker compose --profile execution ps --status running --services | tr -d '\r')"
  candidates=("${WORKERS[@]}")
  if [ "$WRITE_MODE" = quiescent ]; then
    candidates=(core analytics memory execution "${candidates[@]}")
  fi
  for service in "${candidates[@]}"; do
    if grep -qxF "$service" <<< "$running"; then
      RESUME+=("$service")
    fi
  done
  if [ "${#RESUME[@]}" -gt 0 ]; then
    docker compose --profile execution stop "${RESUME[@]}" >/dev/null
  fi
fi

docker compose exec -T postgres pg_dumpall -U postgres --roles-only --no-role-passwords > "$out/roles.sql"
for db in "${DBS[@]}"; do
  docker compose exec -T postgres pg_dump -U postgres -Fc "$db" > "$out/$db.dump"
done
# manifest 작성
{
  echo "{"
  echo "  \"created_at\": \"${stamp}\","
  echo "  \"git_commit\": \"$(git rev-parse HEAD 2>/dev/null || echo unknown)\","
  echo "  \"git_dirty\": $( [ -n "$(git status --porcelain 2>/dev/null)" ] && echo true || echo false ),"
  echo "  \"paused_workers\": $( [ "$WRITE_MODE" != online ] && echo true || echo false ),"
  echo "  \"write_mode\": \"${WRITE_MODE}\","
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
    # 테이블마다 접속하지 않고 한 번의 조회로 모든 행 수를 센다
    counts="$(psql_q "$db" "SELECT string_agg(format('\"%s\": %s', tablename, (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I', tablename), false, true, '')))[1]::text), ', ' ORDER BY tablename) FROM pg_tables WHERE schemaname = 'public'" | tr -d '\r')"
    printf '%s' "$counts"
    printf '}}'
  done
  echo ""
  echo "  },"
  echo "  \"roles_sha256\": \"$(sha256sum "$out/roles.sql" | cut -d' ' -f1)\","
  echo "  \"embedding_model_manifest\": ${model_manifest:-null}"
  echo "}"
} > "$out/manifest.json"

resume_services
trap - EXIT

printf 'backup written: %s\n' "$out"
printf 'note: .env(비밀값)는 백업에 포함하지 않는다. 별도의 안전한 경로로 옮길 것.\n'
