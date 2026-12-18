.DEFAULT_GOAL := help
.PHONY: help install lint format web-check web-dev
help:
	@echo 'make install | lint | format | up | seed | health | test | faults | web-dev | down'
install: web-check
	uv sync --frozen --python 3.12
lint: web-check
	uv run --frozen ruff check .
	uv run --frozen ruff format --check .
format:
	uv run --frozen ruff format .
web-check:
	node --check tools/web/chat.js
web-dev: web-check
	NIMBUS_HOSTNAME=http://:8080 $(DC) -f compose.yaml -f compose.https.yaml run --rm --no-deps -p 127.0.0.1:8080:8080 edge

DC := $(shell command -v docker-compose || echo docker compose)
CONFIG ?= baseline
CONCURRENCY ?= 4
export CONFIG
RUN = $(DC) exec -T -e CONFIG=$(CONFIG) app python
.PHONY: up health seed test eval dev load down clean build switch
.env:
	@umask 077; python3 -c 'import secrets; [print(n+"="+secrets.token_hex(24)) for n in "DB_PASSWORD ALICE ANTON OLGA BORIS".split()]' > .env
build:
	docker build -t nimbus3-app .
up: .env build
	$(DC) up -d --wait
switch:
	$(DC) up -d --no-deps app
seed:
	$(RUN) app.py seed
health:
	$(RUN) health.py --probe
test:
	$(RUN) tools/validate_data.py
	$(RUN) -m unittest -v
eval dev:
	$(RUN) bench.py $@
load:
	$(RUN) bench.py load $(CONCURRENCY)
down:
	$(DC) down
clean:
	$(DC) down -v
.PHONY: rollback summary gate verify judge personal
judge personal:
	$(RUN) -m tools.$@
rollback:
	$(RUN) rollback.py
summary:
	python3 tools/summary.py
gate: test summary
	python3 tools/gate.py
verify: test
	$(RUN) health.py

INDEX_FILE ?= .private/knowledge.ragidx
export INDEX_FILE INDEX_SHA256
.PHONY: index-build index-export index-verify index-import
index-build index-export:
	@set -eu; umask 077; mkdir -p "$$(dirname "$$INDEX_FILE")"; \
	tmp=$$(mktemp "$$INDEX_FILE.XXXXXX"); trap 'rm -f "$$tmp"' EXIT; \
	$(RUN) rag_index.py $(@:index-%=%) >"$$tmp"; mv "$$tmp" "$$INDEX_FILE"
index-verify index-import:
	@set -eu; : "$${INDEX_SHA256:?Provide trusted INDEX_SHA256}"; \
	$(RUN) rag_index.py $(@:index-%=%) --sha256 "$$INDEX_SHA256" <"$$INDEX_FILE"

.PHONY: faults
faults:
	$(RUN) -m unittest -v $(addprefix test_service.Contracts.test_,model_retries partial faults schema plan lost_same_key lost_new_key limit)

DEMO = NIMBUS_PORT=19765 $(DC) -p nimbusdemo -f compose.yaml -f compose.demo.yaml
.PHONY: demo-up demo-stop-domain demo-start-domain demo-down
demo-up: .env build
	$(DEMO) up -d --wait
	$(DEMO) exec -T app python app.py seed
demo-stop-domain:
	$(DEMO) stop domain
demo-start-domain:
	$(DEMO) start domain
demo-down:
	$(DEMO) down
.PHONY: demo-receipts demo-revision demo-rollback
demo-receipts demo-revision demo-rollback:
	$(DEMO) exec -T app python demo.py $(@:demo-%=%)
