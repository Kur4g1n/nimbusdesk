#!/usr/bin/env bash
set -euo pipefail

if [[ $INDEX_MODE == sync ]]; then
    export INDEX_FILE="$PWD/knowledge.ragidx"
fi
for name in APP_IMAGE CONFIG INDEX_FILE INDEX_SHA256 DB_PASSWORD ALICE ANTON BORIS OLGA; do
    [[ -n ${!name:-} ]] || { echo "Missing $name" >&2; exit 2; }
done
[[ $CONFIG == baseline || $CONFIG == candidate ]] || exit 2
[[ $INDEX_FILE == /* && -f $INDEX_FILE && -r $INDEX_FILE && $INDEX_SHA256 =~ ^[a-f0-9]{64}$ ]] ||
    { echo 'Expected readable absolute index path and lowercase SHA-256' >&2; exit 2; }

[[ $NIMBUS_PORT =~ ^[0-9]{1,5}$ && $PROVIDER =~ ^(local|openai|openrouter)$ ]] || exit 2
docker build -t "$APP_IMAGE" .
dc() { docker compose --env-file /dev/null -p nimbus3 -f compose.yaml "$@"; }
dc run --rm -T --no-deps app python rag_index.py verify --sha256 "$INDEX_SHA256" <"$INDEX_FILE"
dc up -d --wait db
if [[ $PROVIDER == local ]]; then
    dc up -d --wait model
    dc exec -T model ollama show qwen2.5:0.5b >/dev/null || dc exec -T model ollama pull qwen2.5:0.5b
fi
dc run --rm -T --no-deps app python rag_index.py import --sha256 "$INDEX_SHA256" <"$INDEX_FILE"
dc up -d --wait --no-deps domain app
for attempt in {1..15}; do
    if dc exec -T app python client.py health; then exit 0; fi
    sleep 2
done
echo 'Health check failed. Inspect the VM before rollback.' >&2
exit 1
