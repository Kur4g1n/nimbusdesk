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

[[ $NIMBUS_PORT =~ ^[0-9]{1,5}$ && $PROVIDER =~ ^openai$ ]] || exit 2
sudo -n docker build --target runtime -t "$APP_IMAGE" .
dc() {
    sudo -n --preserve-env=APP_IMAGE,NIMBUS_HOSTNAME,NIMBUS_PORT,CONFIG,DB_PASSWORD,ALICE,ANTON,BORIS,OLGA,PROVIDER,ALLOW_PAID,LLM_BASE_URL,LLM_PATH,LLM_MODEL,LLM_API,LLM_AUTH,LLM_STREAM,LLM_EXTRA_JSON,LLM_TOKEN_FIELD,LLM_MAX_TOKENS,LLM_API_KEY,CURRENCY_RATE docker compose --env-file /dev/null -p nimbus3 -f compose.yaml -f compose.https.yaml "$@"
}
dc run --rm -T --no-deps app python -m backend.rag.index verify --sha256 "$INDEX_SHA256" <"$INDEX_FILE"
dc up -d --wait db
dc run --rm -T --no-deps app python -m backend.rag.index import --sha256 "$INDEX_SHA256" <"$INDEX_FILE"
dc up -d --wait --no-deps domain app
for attempt in {1..15}; do
    if dc exec -T app python -m backend.health; then
        dc up -d --no-deps edge
        for check in {1..30}; do
            if curl --silent --fail --resolve "$NIMBUS_HOSTNAME:443:127.0.0.1" "https://$NIMBUS_HOSTNAME/" | grep -q NimbusDesk; then
                exit 0
            fi
            sleep 3
        done
        echo 'HTTPS readiness failed' >&2
        exit 1
    fi
    sleep 2
done
echo 'Health check failed. Inspect the VM before rollback.' >&2
exit 1
