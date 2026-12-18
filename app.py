import json
import os
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from agent import now, remaining, run
from domain import Handler
from storage import C, J, db, digest, init, seed, uid

CONFIG = os.getenv("CONFIG", "baseline")
assert CONFIG in ("baseline", "candidate")
SLOTS = threading.BoundedSemaphore(C["parallel"])
VERSION = digest(
    b"".join(
        p.read_bytes()
        for p in map(
            Path,
            [
                "app.py",
                "agent.py",
                "domain.py",
                "storage.py",
                "embedding.py",
                "provider.py",
                "transport.py",
                "bench.py",
            ],
        )
    )
    + Path("config.json").read_bytes()
    + Path("data/service_state.json").read_bytes()
)
FIELDS = {
    "message": ["text"],
    "confirm_proposal": ["proposal"],
    "remember": ["memory_key", "value"],
    "update_memory": ["memory_key", "value"],
    "delete_memory": ["memory_key"],
}


class API(Handler):
    def event(self, name, data):
        self.wfile.write(
            ("event: " + name + "\ndata: " + json.dumps(data, ensure_ascii=False) + "\n\n").encode()
        )
        self.wfile.flush()

    def process(self, d, u, b):
        start = now()
        space = os.getenv("SPACE", "live")
        owner = space + "/" + u
        if self.path == "/session":
            return self.reply({"user": u})
        if self.path == "/traces":
            rows = d.execute(
                "select id,state,trace from requests where owner=%s order by ts desc limit 50",
                (owner,),
            )
            return self.reply(rows.fetchall())
        if self.path != "/chat":
            raise ValueError()
        op = b["operation"]
        if set(b) != set(["session", "operation", "idempotency_key"] + FIELDS[op]):
            raise ValueError()
        for field, value in b.items():
            if (
                not isinstance(value, str)
                or not value.strip()
                or len(value) > (1200 if field == "text" else 240)
            ):
                raise ValueError()
        k, s = b["idempotency_key"], b["session"]
        if not d.execute(
            "select pg_try_advisory_lock(hashtext(%s))", (owner + "/" + s,)
        ).fetchone()[0]:
            return self.reply({"error": "busy"}, 409)
        if not SLOTS.acquire(False):
            return self.reply({"error": "capacity"}, 429)
        try:
            rid = uid()
            new = d.execute(
                """insert into requests(owner,k,id,s,body,state)
             values(%s,%s,%s,%s,%s,'running') on conflict do nothing returning id""",
                (owner, k, rid, s, J(b)),
            ).fetchone()
            if not new:
                body, state, tr = d.execute(
                    "select body,state,trace from requests where owner=%s and k=%s", (owner, k)
                ).fetchone()
                if body != b or state == "running":
                    return self.reply({"error": "conflict"}, 409)
                return self.reply(dict(tr, replay=True))
            tr = dict(
                id=rid, config=CONFIG, version=VERSION, tools=[], llm=[], answer="", state="running"
            )

            def emit(text):
                remaining(start)
                self.event("text", text)
                if text.strip():
                    tr.setdefault("ttft", now() - start)
                tr["answer"] += text

            try:
                self.connection.settimeout(5)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.event("start", rid)
                run(d, u, space, b, tr, start, emit, os.getenv("LOSE") == "1", event=self.event)
                tr["state"] = "done"
            except (BrokenPipeError, ConnectionResetError):
                tr["state"] = "cancelled"
            except Exception as e:
                failed = next((t for t in tr["tools"] if t["state"] == "error"), None)
                reason = "Лимит или ошибка зависимости"
                if isinstance(e, PermissionError):
                    reason = "Подтверждение отклонено"
                elif failed and failed["name"] == "get_account":
                    reason = "Сервис аккаунтов недоступен. Не удалось проверить тариф. Повторите вопрос позже."
                tr.update(
                    state="error",
                    error=type(e).__name__,
                    reason=reason,
                )
            finally:
                tr["seconds"] = now() - start
                costs = [call.get("usd") for call in tr["llm"]]
                tr["usd"] = None if None in costs else sum(costs)
                d.execute(
                    "update requests set state=%s,trace=%s where id=%s", (tr["state"], J(tr), rid)
                )
            if tr["state"] != "cancelled":
                self.event("end", tr)
        finally:
            SLOTS.release()


if __name__ == "__main__":
    init()
    with db() as d:
        if "seed" in sys.argv:
            seed(d)
        else:
            d.execute(
                "update requests set state='cancelled',trace='{}' where state='running' and owner like 'live/%%'"
            )
    if "seed" not in sys.argv:
        ThreadingHTTPServer(("", 8000), API).serve_forever()
