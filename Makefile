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
	$(DC) exec -T model ollama show qwen2.5:0.5b >/dev/null || $(DC) exec -T model ollama pull qwen2.5:0.5b
switch:
	$(DC) up -d --no-deps app
seed:
	$(RUN) app.py seed
health:
	$(RUN) client.py health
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
.PHONY: rollback summary gate verify
rollback:
	sh tools/rollback.sh
summary:
	python3 tools/summary.py
gate: test summary
	python3 tools/gate.py
verify: test
	$(RUN) client.py health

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
