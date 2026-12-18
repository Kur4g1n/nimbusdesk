#!/bin/sh
set -eu
dc() {
    if command -v docker-compose >/dev/null; then docker-compose "$@"; else docker compose "$@"; fi
}
dialog="rollout-$(date +%s)"
for cfg in baseline candidate baseline; do
    make switch CONFIG="$cfg"
    for attempt in 1 2 3 4 5; do
        if dc exec -T app python client.py health >/dev/null 2>&1; then break; fi
        sleep 1
    done
    dc exec -T app python client.py anton "$dialog" message 'Проверь T101'
done
dc exec -T app python - "$dialog" <<'PY'
from storage import db
import sys
with db() as d:
    rows=d.execute("select id,trace from requests where owner='live/anton' and s=%s order by ts",(sys.argv[1],)).fetchall()
    for rid,t in rows:
        print(rid,t['config'],t['state'],len(t['history']),t['answer'])
    assert [t['config'] for _,t in rows]==['baseline','candidate','baseline']
    assert [len(t['history']) for _,t in rows]==[0,1,2]
    assert all(t['state']=='done' and 'in_progress' in t['answer'] for _,t in rows)
PY
