# 통합 운영 명령 모음 (bootstrap/up/down/status/logs/backup/restore/restore-verify/prod). Windows는 README의 동등 명령 사용.
COMPOSE = docker compose -f compose.yaml -f compose.local.yaml
.PHONY: bootstrap up down status logs backup restore restore-verify prod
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
# 사용: make restore BACKUP=backups/<시각>  (확인 문구 RESTORE 입력 필요)
restore:
	bash infra/scripts/restore.sh $(BACKUP)
restore-verify:
	bash infra/scripts/restore.sh $(BACKUP) --verify-only
prod: bootstrap
	docker compose -f compose.yaml -f compose.prod.yaml up -d --build
