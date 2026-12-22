#!/bin/bash
# 통합 환경 복원: 백업 체크섬 검증 → 사용자 확인("RESTORE" 입력) → 앱·worker 중지 → 세 DB pg_restore(--clean) → 행 수 대조 → 서비스 재시작.
# 사용: bash infra/scripts/restore.sh backups/<시각> [--yes] [--verify-only]
# 주의: 현재 DB 내용을 백업 시점으로 덮어쓴다(되돌릴 수 없음). 실행 전 현재 상태를 backup.sh로 한 번 더 백업할 것.
set -euo pipefail
cd "$(dirname "$0")/../.."

dir="${1:-}"
shift || true
YES=0
VERIFY_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --yes) YES=1 ;;
    --verify-only) VERIFY_ONLY=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done
[ -n "$dir" ] && [ -f "$dir/manifest.json" ] || { echo "usage: restore.sh backups/<시각> [--yes] [--verify-only]" >&2; exit 2; }

DBS=(frontier_core frontier_analytics frontier_memory)
APPS=(core core-worker analytics analytics-outbox analytics-worker memory)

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

if [ "$YES" != 1 ]; then
  echo "현재 DB(${DBS[*]})를 이 백업으로 덮어씁니다. 계속하려면 RESTORE 를 입력하세요:"
  read -r answer
  [ "$answer" = "RESTORE" ] || { echo "취소됨"; exit 1; }
fi

echo "== 앱·worker 중지 (postgres는 유지)"
docker compose stop "${APPS[@]}" >/dev/null 2>&1 || true

for db in "${DBS[@]}"; do
  echo "== 복원: $db"
  docker compose exec -T postgres pg_restore -U postgres --clean --if-exists --single-transaction -d "$db" < "$dir/$db.dump"
done

echo "== 행 수 대조"
mismatch=0
for db in "${DBS[@]}"; do
  for table in $(json_get "' '.join(m['databases']['$db']['row_counts'])"); do
    expected="$(json_get "m['databases']['$db']['row_counts']['$table']")"
    actual="$(docker compose exec -T postgres psql -U postgres -d "$db" -Atc "SELECT count(*) FROM \"$table\"" | tr -d '\r')"
    if [ "$expected" != "$actual" ]; then
      echo "  MISMATCH $db.$table expected=$expected actual=$actual"
      mismatch=1
    fi
  done
done
[ "$mismatch" = 0 ] && echo "  모든 테이블 행 수 일치"

echo "== 서비스 재시작 (make up 권장: migrate 작업 포함)"
docker compose start "${APPS[@]}" >/dev/null 2>&1 || true
[ "$mismatch" = 0 ] || { echo "행 수 불일치가 있습니다. 서비스 사용 전에 원인을 확인하세요." >&2; exit 1; }
echo "복원 완료. 다음 확인: make status, 기억 검색·업무 큐·모의 계좌 조회 (docs/PROGRESS.md 테스트 대기 T24)"
