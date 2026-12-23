# 운영·개발 명령 모음. 운영(up/deploy/…)과 개발(dev…)은 프로젝트·DB·포트가 다르다. Windows는 README의 동등 명령 사용.
OPS = docker compose -f compose.yaml -f compose.prod.yaml
DEV = docker compose --env-file .env.dev -f compose.yaml -f compose.local.yaml
ROTATION_MODE ?= prod
.PHONY: deploy up down status logs dev dev-down dev-restart dev-status dev-logs mac-install mac-status mac-uninstall backup backup-archive restore restore-verify rotate-token
# ---- 운영: 실제 데이터 ----
# 커밋된 코드를 빌드해 운영에 반영한다 (배포 전 DB 백업)
deploy:
	bash infra/scripts/deploy.sh
# 이미 배포한 이미지를 켠다
up:
	$(OPS) up -d --no-build
down:
	$(OPS) down
status:
	$(OPS) ps
logs:
	$(OPS) logs -f
# ---- 개발: 별도 DB, 작업 중인 코드 ----
dev:
	bash infra/scripts/bootstrap.sh .env.dev
	$(DEV) up -d --build
dev-down:
	$(DEV) down
dev-restart:
	$(DEV) restart core-worker analytics-outbox analytics-worker
dev-status:
	$(DEV) ps
dev-logs:
	$(DEV) logs -f
# ---- Mac 상시 운영: 잠자기 방지, 5분마다 점검, 매일 백업 ----
mac-install:
	python3 infra/scripts/mac_service.py install
mac-status:
	python3 infra/scripts/mac_service.py status
mac-uninstall:
	python3 infra/scripts/mac_service.py uninstall
# ---- 백업·복원·토큰: 운영 대상 ----
backup:
	bash infra/scripts/backup.sh
backup-archive:
	bash infra/scripts/archive_backup.sh "$(BACKUP)"
# 사용: make restore BACKUP=backups/<시각>  (확인 문구 RESTORE 입력 필요)
restore:
	bash infra/scripts/restore.sh $(BACKUP)
restore-verify:
	bash infra/scripts/restore.sh $(BACKUP) --verify-only
rotate-token:
	python3 infra/scripts/rotate_service_token.py "$(SERVICE)" --mode "$(ROTATION_MODE)"
