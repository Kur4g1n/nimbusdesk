#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ ${GITHUB_EVENT_NAME:-} == workflow_dispatch && ${GITHUB_REF:-} == refs/heads/main ]] || exit 2
host=${NIMBUS_VM_IP:-$NIMBUS_HOSTNAME}
dir=$NIMBUS_DEPLOY_DIR
[[ $host =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ && $NIMBUS_SSH_PORT =~ ^[0-9]+$ &&
   $dir =~ ^[a-zA-Z0-9][a-zA-Z0-9_-]*$ && $NIMBUS_SSH_USER =~ ^[a-z_][a-z0-9_-]*$ ]] || exit 2
[[ $NIMBUS_HOST_KEY =~ ^ssh-ed25519[[:space:]][A-Za-z0-9+/=]+$ ]] ||
    { echo 'Set verified NIMBUS_HOST_KEY (ssh-ed25519 and base64 public key)'; exit 2; }
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
printf '%s\n' "$NIMBUS_SSH_KEY" > "$tmp/key"
unset NIMBUS_SSH_KEY
printf 'nimbus-target %s\n' "$NIMBUS_HOST_KEY" > "$tmp/known_hosts"
remote() {
    ssh -T -i "$tmp/key" -p "$NIMBUS_SSH_PORT" -o BatchMode=yes -o IdentitiesOnly=yes \
        -o HostKeyAlias=nimbus-target -o StrictHostKeyChecking=yes -o ConnectTimeout=15 \
        -o UserKnownHostsFile="$tmp/known_hosts" "$NIMBUS_SSH_USER@$host" "$@"
}
release="$dir/releases/$GITHUB_SHA-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
remote "umask 077; mkdir -p $release"
if [[ $INDEX_MODE == sync ]]; then
    remote "if test -f $dir/cache.json; then cat $dir/cache.json; fi" > "$tmp/cache.json"
    INDEX_SHA256=$(python3 -m deploy.runner_index "$tmp")
    export INDEX_SHA256
    remote "umask 077; cat > $release/knowledge.ragidx" < "$tmp/knowledge.ragidx"
    remote "umask 077; cat > $release/cache.json" < "$tmp/cache.json"
elif [[ $INDEX_MODE != import ]]; then exit 2; fi
git archive HEAD Dockerfile pyproject.toml uv.lock .dockerignore compose.yaml compose.https.yaml config.json backend data experiments tests tools frontend/public deploy |
    remote "umask 077; tar -xf - -C $release"
# Send JSON values through stdin only, never through ssh arguments.
python3 - <<'PY' | remote "cd $release && python3 deploy/receive.py"
import os, json
keys = """CONFIG INDEX_MODE INDEX_FILE INDEX_SHA256 NIMBUS_HOSTNAME NIMBUS_PORT DB_PASSWORD
ALICE ANTON BORIS OLGA PROVIDER ALLOW_PAID LLM_BASE_URL LLM_PATH LLM_MODEL LLM_API LLM_AUTH
LLM_STREAM LLM_EXTRA_JSON LLM_TOKEN_FIELD LLM_MAX_TOKENS CURRENCY_RATE""".split()
keys.append('LLM_API_KEY')
env={k:os.environ[k] for k in keys}
env['APP_IMAGE']='nimbus3-app:'+os.environ['GITHUB_SHA']
print(json.dumps(env))
PY
if [[ $INDEX_MODE == sync ]]; then
    remote "mv $release/cache.json $dir/cache.json"
fi
