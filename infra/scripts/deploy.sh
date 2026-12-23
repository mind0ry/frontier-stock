#!/bin/bash
# 운영 배포: 커밋된 코드인지 확인 → 이미지 빌드 → 실행 중이면 DB 백업 → 새 이미지로 교체하고 준비 상태 확인.
# 사용: bash infra/scripts/deploy.sh   DB 볼륨은 그대로 두고 마이그레이션만 적용한다.
set -euo pipefail
cd "$(dirname "$0")/../.."
compose=(docker compose -f compose.yaml -f compose.prod.yaml)

# 이미지에 들어가는 파일이 커밋과 다르면 무엇이 운영 중인지 나중에 알 수 없다
changed="$(git status --porcelain -- compose.yaml compose.prod.yaml infra/database frontier-core frontier-analytics frontier-memory frontier-web frontier-execution)"
if [ -n "$changed" ]; then
  printf '커밋하지 않은 변경이 있어 배포하지 않습니다:\n%s\n' "$changed" >&2
  exit 1
fi
bash infra/scripts/bootstrap.sh
"${compose[@]}" build
if [ -n "$(docker compose ps -q --status running postgres)" ]; then
  bash infra/scripts/backup.sh
fi
"${compose[@]}" up -d --no-build --wait --wait-timeout 180
echo "배포 완료: $(git rev-parse --short HEAD)"
