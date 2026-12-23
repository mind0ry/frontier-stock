#!/bin/bash
# 검증이 끝난 Frontier Stock DB 백업의 구성 파일을 Restic 저장소에 보관한다.
# 사용: bash infra/scripts/archive_backup.sh backups/<UTC시각>
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."

if [ "$#" -ne 1 ] || [ ! -d "$1" ]; then
  echo '사용법: bash infra/scripts/archive_backup.sh backups/<UTC시각>' >&2
  exit 2
fi

dir="$(cd -- "$1" && pwd -P)"
files=(manifest.json roles.sql frontier_core.dump frontier_analytics.dump frontier_memory.dump)
# execution을 켜 둔 환경의 백업에만 있다
[ -e "$dir/frontier_execution.dump" ] && files+=(frontier_execution.dump)
for file in "${files[@]}"; do
  if [ ! -f "$dir/$file" ] || [ -L "$dir/$file" ]; then
    printf '백업 구성 파일 확인 실패: %s\n' "$file" >&2
    exit 1
  fi
done
bash infra/scripts/restore.sh "$dir" --verify-only

command -v restic >/dev/null || { echo 'Restic 실행 파일이 필요합니다.' >&2; exit 2; }
if [ -z "${RESTIC_REPOSITORY:-}${RESTIC_REPOSITORY_FILE:-}" ]; then
  echo 'RESTIC_REPOSITORY 또는 RESTIC_REPOSITORY_FILE을 지정하세요.' >&2
  exit 2
fi

tag="backup-${dir##*/}"
cd -- "$dir"
exec restic backup --skip-if-unchanged --tag frontier-stock --tag "$tag" -- "${files[@]}"
