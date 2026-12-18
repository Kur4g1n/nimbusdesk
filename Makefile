.DEFAULT_GOAL := help
.PHONY: help install lint format check py-install py-lint py-format web-install web-check web-format web-test web-dev
help:
	@echo 'install | lint | format | check | up | seed | health | test | faults | down'
	@echo 'web-install | web-dev | web-check | web-format | web-test | cli ARGS="..."'
	@echo 'dev | eval | personal | judge | load | summary | gate | rollback | demo-up | demo-down'

SRC = backend experiments tests deploy
PY = docker run --rm $(foreach d,$(SRC),-v "$(CURDIR)/$(d):/app/$(d)") nimbus-dev uv run --frozen --no-sync
WEB = docker run --rm -v "$(CURDIR)/frontend:/web" -v nimbus-web-dev:/web/node_modules -w /web node:22-alpine@sha256:83d923b3c7447fd998cbada9d918d67f64efc7375a104f4ce681f0e8cd496400
install: py-install web-install
lint: py-lint web-check
format: py-format web-format
check: lint web-test gate
py-install:
	docker build --target dev -t nimbus-dev .
py-lint: py-install
	$(PY) black --check $(SRC)
	$(PY) ruff check $(SRC)
py-format: py-install
	$(PY) ruff check --fix $(SRC)
	$(PY) black $(SRC)
web-install:
	$(WEB) npm ci --ignore-scripts --no-audit --no-fund
web-check: web-install
	$(WEB) node_modules/.bin/biome check .
web-format: web-install
	$(WEB) node_modules/.bin/biome check --write .
web-test:
	$(WEB) node --test
web-dev:
	NIMBUS_HOSTNAME=http://:8080 $(DC) -f compose.yaml -f compose.https.yaml run --rm --no-deps -p 127.0.0.1:8080:8080 edge

DC := $(shell command -v docker-compose || echo docker compose)
CONFIG ?= baseline
CONCURRENCY ?= 4
export CONFIG
APP_IMAGE ?= nimbus3-app
export APP_IMAGE
UV = uv run --frozen --no-sync python
RUN = $(DC) exec -T -e CONFIG=$(CONFIG) app $(UV)
.PHONY: cli traces
cli:
	$(RUN) -m backend.cli $(ARGS)
traces:
	$(RUN) -m experiments.show reports/baseline-eval.jsonl reports/candidate-eval.jsonl
.PHONY: up health seed test eval dev load down clean build switch
.env: | build
	@set -e; umask 077; tmp=$$(mktemp .env.XXXXXX); docker run --rm "$(APP_IMAGE)" $(UV) -c 'import secrets; [print(n+"="+secrets.token_hex(24)) for n in "DB_PASSWORD ALICE ANTON OLGA BORIS".split()]' > "$$tmp"; mv -n "$$tmp" .env
build:
	docker build --target runtime -t "$(APP_IMAGE)" .
up: .env build
	$(DC) up -d --wait
switch:
	$(DC) up -d --no-deps app
seed:
	$(RUN) -m backend.api seed
health:
	$(RUN) -m backend.health --probe
test:
	$(RUN) tools/validate_data.py
	$(RUN) -m unittest discover -s tests -t . -v
eval dev:
	$(RUN) -m experiments.bench $@
load:
	$(RUN) -m experiments.bench load $(CONCURRENCY)
down:
	$(DC) down
clean:
	$(DC) down -v
.PHONY: rollback summary gate verify judge personal
judge personal:
	$(RUN) -m experiments.$@
rollback:
	$(RUN) -m experiments.rollback
summary:
	$(RUN) -m experiments.summary
gate: test summary
	$(RUN) -m experiments.gate
verify: test
	$(RUN) -m backend.health

INDEX_FILE ?= .private/knowledge.ragidx
export INDEX_FILE INDEX_SHA256
.PHONY: index-build index-export index-verify index-import
index-build index-export:
	@set -eu; umask 077; mkdir -p "$$(dirname "$$INDEX_FILE")"; \
	tmp=$$(mktemp "$$INDEX_FILE.XXXXXX"); trap 'rm -f "$$tmp"' EXIT; \
	$(RUN) -m backend.rag.index $(@:index-%=%) >"$$tmp"; mv "$$tmp" "$$INDEX_FILE"
index-verify index-import:
	@set -eu; : "$${INDEX_SHA256:?Provide trusted INDEX_SHA256}"; \
	$(RUN) -m backend.rag.index $(@:index-%=%) --sha256 "$$INDEX_SHA256" <"$$INDEX_FILE"

.PHONY: faults
faults:
	$(RUN) -m unittest -v tests.test_faults

DEMO_PROJECT ?= nimbusdemo
DEMO = NIMBUS_PORT=19765 $(DC) -p $(DEMO_PROJECT) -f compose.yaml -f compose.demo.yaml
.PHONY: demo-up demo-stop-domain demo-start-domain demo-down
demo-up: .env build
	$(DEMO) up -d --wait
	$(DEMO) exec -T app $(UV) -m backend.api seed
demo-stop-domain:
	$(DEMO) stop domain
demo-start-domain:
	$(DEMO) start domain
demo-down:
	$(DEMO) down
.PHONY: demo-receipts demo-revision demo-rollback
demo-receipts demo-revision demo-rollback:
	$(DEMO) exec -T app $(UV) -m experiments.demo $(@:demo-%=%)
