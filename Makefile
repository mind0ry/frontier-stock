# 통합 운영 명령 모음 (기동·백업·복원·서비스 토큰 교체). Windows는 README의 동등 명령 사용.
COMPOSE = docker compose -f compose.yaml -f compose.local.yaml
ROTATION_MODE ?= local
.PHONY: bootstrap up down status logs backup backup-archive restore restore-verify rotate-token prod
bootstrap:
	bash infra/scripts/bootstrap.sh
up: bootstrap
	$(COMPOSE) up -d --build
down:
	$(COMPOSE) down
status:
	$(COMPOSE) ps
logs:
	$(COMPOSE) logs -f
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
prod: bootstrap
	docker compose -f compose.yaml -f compose.prod.yaml up -d --build
