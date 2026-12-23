#!/bin/bash
# 통합 환경 복원: 백업 체크섬 검증 → 사용자 확인("RESTORE" 입력) → 앱·worker 중지 → 서비스별 DB pg_restore(--clean) → 행 수 대조 → 서비스 재시작.
# 사용: bash infra/scripts/restore.sh backups/<시각> [--fresh|--yes|--verify-only]
# 주의: 현재 DB 내용을 백업 시점으로 덮어쓴다(되돌릴 수 없음). 실행 전 현재 상태를 backup.sh로 한 번 더 백업할 것.
set -euo pipefail
cd "$(dirname "$0")/../.."

dir="${1:-}"
shift || true
YES=0
VERIFY_ONLY=0
FRESH=0
for arg in "$@"; do
  case "$arg" in
    --yes) YES=1 ;;
    --verify-only) VERIFY_ONLY=1 ;;
    --fresh) FRESH=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done
[ -n "$dir" ] && [ -f "$dir/manifest.json" ] || { echo "usage: restore.sh backups/<시각> [--fresh|--yes|--verify-only]" >&2; exit 2; }
[ "$((YES + VERIFY_ONLY + FRESH))" -le 1 ] || { echo "choose one restore option" >&2; exit 2; }

DBS=(frontier_core frontier_analytics frontier_memory)
APPS=(core core-worker analytics analytics-outbox analytics-worker memory execution execution-worker execution-outbox)

# 실제로 실행되는 python을 고른다 (Windows의 python3는 스토어 안내 스텁일 수 있다).
PYTHON=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c "import json" >/dev/null 2>&1; then
    PYTHON="$candidate"
    break
  fi
done
[ -n "$PYTHON" ] || { echo "python is required" >&2; exit 2; }

json_get() {  # json_get <python 식> : manifest.json에서 값 추출 (m = manifest dict)
  "$PYTHON" - "$dir/manifest.json" "$1" <<'PY'
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
print(eval(sys.argv[2], {"m": m}))
PY
}

# execution DB는 백업에 들어 있을 때만 복원한다
if [ "$(json_get "'frontier_execution' in m['databases']" | tr -d '\r')" = True ]; then
  DBS+=(frontier_execution)
fi

echo "== 체크섬 검증: $dir"
for db in "${DBS[@]}"; do
  expected="$(json_get "m['databases']['$db']['sha256']")"
  actual="$(sha256sum "$dir/$db.dump" | cut -d' ' -f1)"
  [ "$expected" = "$actual" ] || { echo "checksum mismatch: $db" >&2; exit 1; }
  echo "  $db OK (alembic $(json_get "m['databases']['$db']['alembic_version']"))"
done
expected="$(json_get "m['roles_sha256']")"
actual="$(sha256sum "$dir/roles.sql" | cut -d' ' -f1)"
[ "$expected" = "$actual" ] || { echo "checksum mismatch: roles.sql" >&2; exit 1; }
echo "  roles.sql OK"
echo "  백업 시각: $(json_get "m['created_at']"), git: $(json_get "m['git_commit']")"
[ "$VERIFY_ONLY" = 1 ] && { echo "verify-only: 복원하지 않음"; exit 0; }

if [ "$YES" != 1 ] && [ "$FRESH" != 1 ]; then
  echo "현재 DB(${DBS[*]})를 이 백업으로 덮어씁니다. 계속하려면 RESTORE 를 입력하세요:"
  read -r answer
  [ "$answer" = "RESTORE" ] || { echo "취소됨"; exit 1; }
fi

if [[ " ${DBS[*]} " == *" frontier_execution "* ]]; then
  exists="$(docker compose exec -T postgres psql -U postgres -Atc "SELECT 1 FROM pg_database WHERE datname = 'frontier_execution'" | tr -d '\r')"
  [ "$exists" = 1 ] || { echo "frontier_execution DB가 없습니다. 먼저 'docker compose --profile execution up -d'로 준비하세요." >&2; exit 1; }
fi

RUNNING=()
services="$(docker compose --profile execution ps --status running --services | tr -d '\r')"
for app in "${APPS[@]}"; do
  if grep -qxF "$app" <<< "$services"; then
    RUNNING+=("$app")
  fi
done

restore_options=(--single-transaction)
if [ "$FRESH" = 1 ]; then
  # 서버 이전에서는 PostgreSQL만 먼저 올리고 모든 DB가 비었는지 확인한 뒤 복원을 시작한다.
  [ "${#RUNNING[@]}" = 0 ] || { echo "fresh restore requires all app services to be stopped" >&2; exit 1; }
  for db in "${DBS[@]}"; do
    tables="$(docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d "$db" -Atc \
      "SELECT count(*) FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema')" | tr -d '\r')"
    [ "$tables" = 0 ] || { echo "fresh restore refused: $db already has tables" >&2; exit 1; }
  done
else
  restore_options+=(--clean --if-exists)
  echo "== 앱·worker 중지 (postgres는 유지)"
  if [ "${#RUNNING[@]}" -gt 0 ]; then
    docker compose --profile execution stop "${RUNNING[@]}" >/dev/null
  fi
fi

for db in "${DBS[@]}"; do
  echo "== 복원: $db"
  docker compose exec -T postgres pg_restore -U postgres "${restore_options[@]}" -d "$db" < "$dir/$db.dump"
done

echo "== 행 수 대조"
mismatch=0
for db in "${DBS[@]}"; do
  expected="$(json_get "'\\n'.join(f'{t} {n}' for t, n in sorted(m['databases']['$db']['row_counts'].items()))" | tr -d '\r')"
  actual="$(docker compose exec -T postgres psql -U postgres -d "$db" -Atc "SELECT format('%s %s', tablename, (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I', tablename), false, true, '')))[1]::text) FROM pg_tables WHERE schemaname = 'public'" | tr -d '\r')"
  # 백업에 있던 테이블만 비교한다
  while read -r table count; do
    [ -n "$table" ] || continue
    if ! grep -qxF "$table $count" <<< "$actual"; then
      echo "  MISMATCH $db.$table expected=$count actual=$(awk -v t="$table" '$1 == t {print $2}' <<< "$actual")"
      mismatch=1
    fi
  done <<< "$expected"
done
[ "$mismatch" = 0 ] && echo "  모든 테이블 행 수 일치"

[ "$mismatch" = 0 ] || { echo "행 수 불일치가 있습니다. 서비스 사용 전에 원인을 확인하세요." >&2; exit 1; }
if [ "${#RUNNING[@]}" -gt 0 ]; then
  echo "== 이전에 실행 중이던 서비스 재시작"
  docker compose --profile execution start "${RUNNING[@]}" >/dev/null
fi
echo "복원 완료. 다음 확인: make status, 기억 검색·업무 큐·모의 계좌 조회 (docs/PROGRESS.md 테스트 대기 T24)"
