# WatchStore : point d'entrée unique. `make help` liste les commandes.
# Prérequis : Docker avec Compose v2.20+ (pour `include`), make, openssl. Windows : WSL 2 ou Git Bash.
# Sections : installation (init, config) · démarrage par couches (up, up-stream, up-lake, up-obs, up-all, down, reset)
#   · exploitation (ps, logs, build, restart, shell, seed, backup-check) · ajout d'un service (new-service,
#   db-add-schema) · démonstrations (demo*, chaos-*, check-counts, lake-job, restore-lake) · tests (test, hooks, test-e2e).
# Appelle : scripts/*.sh, infra/postgres/add-schema.sh, tools/chaos/*.sh, docker compose (compose.yaml + profils
#   stream, lake, obs, demo, backup). Variables lues dans .env (ports pour make urls, clés pour make test-e2e).
SHELL := /bin/bash
# Lu par make pour ses propres $(VAR) ; pas d'export global : Compose lit .env lui-même, et un export
# transmettrait les guillemets littéraux (ex. PG_SERVICE_SCHEMAS) qui priment sur .env.
-include .env
# Docker Desktop (Linux) dont le DNS interne échoue sur pecl.php.net : si un builder « watchstore-dns »
# a été créé (buildkitd.toml avec [dns] nameservers = ["1.1.1.1", "8.8.8.8"]), les builds l'utilisent.
ifneq ($(shell docker buildx inspect watchstore-dns >/dev/null 2>&1 && echo yes),)
export BUILDX_BUILDER := watchstore-dns
endif
DC := docker compose
ALL := --profile stream --profile lake --profile obs --profile demo --profile backup
# Le profil lake suppose stream (lake-ingest attend kafka-init) : toujours les deux ensemble.
LAKE := --profile stream --profile lake

.PHONY: help
help: ## Liste les commandes
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(firstword $(MAKEFILE_LIST)) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- installation
init: ## Crée .env (secrets aléatoires) et les clés JWT, une seule fois
	@bash scripts/init-env.sh
config: init ## Vérifie toute la configuration sans rien démarrer
	@$(DC) $(ALL) config --quiet && echo "configuration valide"

# ---------------------------------------------------------------- démarrage par couches
up: init ## Socle : bases, outils d'admin, gateway, logs, 7 services, front, données de démo
	$(DC) up -d --build
	@$(MAKE) --no-print-directory urls
up-stream: init ## Socle + Kafka, Debezium, Flink (alertes temps réel)
	$(DC) --profile stream up -d --build
up-lake: init ## Socle + streaming + lake (ingestion continue, jobs batch) et cron
	$(DC) $(LAKE) up -d --build
up-obs: init ## Socle + Prometheus, Grafana, traces
	$(DC) --profile obs up -d --build
up-all: init ## TOUT : socle, streaming, lake, observabilité
	$(DC) --profile stream --profile lake --profile obs up -d --build
	@$(MAKE) --no-print-directory urls
down: ## Arrête tout (les données sont conservées)
	$(DC) $(ALL) down
reset: ## Arrête tout et EFFACE les données (relance les scripts d'initialisation au prochain démarrage)
	$(DC) $(ALL) down -v

ps: ## État des conteneurs
	$(DC) $(ALL) ps -a
logs: ## Logs d'un service : make logs s=orders (sans s : tous)
	$(DC) $(ALL) logs -f --tail=100 $(s)
build: ## Reconstruit une image : make build s=orders
	$(DC) $(ALL) build $(s)
restart: ## Reconstruit et relance un service après modification du code : make restart s=orders
	$(DC) up -d --build --no-deps $(s)
shell: ## Terminal dans un conteneur : make shell s=orders
	$(DC) exec $(s) sh
seed: ## Rejoue les données de démonstration (idempotent)
	$(DC) up --no-deps seed-auth seed-catalog
backup-check: ## Sauvegarde PostgreSQL + MongoDB vers MinIO, restauration dans une base jetable et comptages
	$(DC) --profile backup run --rm --build backup

# ---------------------------------------------------------------- ajout d'un service
new-service: ## make new-service NAME=search LANG=python ROUTE=/v1/search [DB=nodb]
	@bash scripts/new-service.sh $(NAME) $(LANG) $(ROUTE) $(or $(DB),db)
db-add-schema: ## Schéma d'un nouveau service sur une base existante : make db-add-schema NAME=search
	@bash infra/postgres/add-schema.sh $(NAME)

# ---------------------------------------------------------------- démonstrations de soutenance
demo: ## Trafic simulé par les vraies API (Ctrl+C pour arrêter)
	$(DC) --profile stream --profile demo run --rm traffic-generator python generate.py --rate 2
demo-rupture: ## Rafale de ventes sur une série limitée : alerte de rupture en direct
	$(DC) --profile stream --profile demo run --rm traffic-generator python generate.py --rate 3 --burst WS-000001
demo-refus: ## Paiements refusés (carte 0000) : Saga, stock rendu
	$(DC) --profile stream --profile demo run --rm traffic-generator python generate.py --rate 1 --declined
chaos-stock: ## Service Stock arrêté 60 s : circuit breaker ouvert, statut dégradé dans Grafana
	bash tools/chaos/stop_service.sh inventory 60
chaos-flink: ## Arrêt brutal du TaskManager Flink : reprise depuis le checkpoint
	bash tools/chaos/kill_flink_taskmanager.sh
check-counts: ## Comptages Kafka et PostgreSQL après une reprise (exactly-once)
	$(DC) --profile stream --profile demo run --rm traffic-generator python compare_counts.py
lake-job: ## Lance un job du lake : make lake-job j="staging.py orders --date 2026-11-02"
	$(DC) $(LAKE) exec lake-batch ./run-job.sh $(j)
restore-lake: ## Retour à une version Delta : make restore-lake VERSION=12
	$(DC) $(LAKE) exec lake-batch ./run-job.sh time_travel_demo.py $(VERSION)

# ---------------------------------------------------------------- tests (sur la machine, hors conteneurs)
test: ## Tests unitaires Python (services) et contrats
	@for s in auth orders payments logs; do (cd services/$$s && JWT_PUBLIC_KEY_PATH=/dev/null pytest -q) || exit 1; done
	python tools/ci/validate_contracts.py
hooks: ## Installe les vérifications avant commit (pre-commit : gitleaks, ruff, contrats, compose)
	@command -v pre-commit >/dev/null || { echo "pre-commit absent : pipx install pre-commit (ou uv tool install pre-commit)"; exit 1; }
	pre-commit install
test-e2e: ## Parcours de bout en bout sur la pile lancée (401, 403, Saga, idempotence)
	SVC_WEB_API_KEY=$(SVC_WEB_API_KEY) DEMO_PASSWORD=$(DEMO_PASSWORD) pytest -q tests/e2e

urls: ## Adresses utiles
	@echo "Application        http://localhost:$(GATEWAY_PORT)   (admin@watchstore.local / DEMO_PASSWORD du .env)"
	@echo "Contrats (Swagger) http://localhost:$(SWAGGER_PORT)"
	@echo "pgAdmin            http://localhost:$(PGADMIN_PORT)"
	@echo "Mongo Express      http://localhost:$(MONGO_EXPRESS_PORT)"
	@echo "MinIO (Silo)       http://localhost:$(MINIO_CONSOLE_PORT)"
	@echo "Traefik            http://localhost:$(TRAEFIK_DASHBOARD_PORT)"
	@echo "Grafana     (obs)  http://localhost:$(GRAFANA_PORT)"
	@echo "Jaeger      (obs)  http://localhost:$(JAEGER_PORT)"
	@echo "Flink    (stream)  http://localhost:$(FLINK_UI_PORT)"
