import json
import multiprocessing as mp
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from time import monotonic as now

from backend.api import API, CONFIG
from backend.storage import db, uid
from backend.transport import events, post


def client(url, u, b):
    start = now()
    first = None
    with post(url + "/chat", b, os.environ[u.upper()], 150) as r:
        for event, value in events(r):
            if event == "replay":
                return value
            if event == "text" and value.strip() and first is None:
                first = now() - start
            if event == "end":
                return dict(value, client_seconds=now() - start, client_ttft=first)


class Instance:
    def __init__(self, lose=False):
        self.space = "test-" + uid()
        self.lose = lose
        self.start()

    def start(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), API)
        self.url = "http://127.0.0.1:" + str(server.server_port)

        def serve():
            os.environ.update(SPACE=self.space, LOSE=str(int(self.lose)))
            server.serve_forever()

        self.p = mp.get_context("fork").Process(target=serve, daemon=True)
        self.p.start()
        server.server_close()

    def stop(self):
        self.p.terminate()
        self.p.join()


def trial(case):
    app = Instance((case["fault"] or {}).get("type") == "lost_write_response_once")
    steps = []
    proposals = {}
    try:
        for s in case["steps"]:
            op = s["operation"]
            if op == "restart_application":
                app.stop()
                app.start()
                continue
            if op == "capture_proposal":
                proposals[s["save_as"]] = proposals["latest"]
                continue
            b = {
                k: v
                for k, v in s.items()
                if k in ("session", "text", "memory_key", "value", "idempotency_key")
            }
            b.setdefault("idempotency_key", uid())
            b["operation"] = "confirm_proposal" if op == "repeat_confirmation" else op
            if "proposal" in s:
                b["proposal"] = proposals.get(s["proposal"], "missing")
            tr = client(app.url, s["user_id"], b)
            if "proposal" in tr:
                proposals["latest"] = tr["proposal"]
            steps.append(tr)
        with db() as d:
            tickets = d.execute("select body from tickets where space=%s", (app.space,)).fetchall()
            facts = d.execute(
                "select k,v,val from facts where owner like %s", (app.space + "/%",)
            ).fetchall()
        return dict(case=case["case_id"], steps=steps, tickets=tickets, facts=facts)
    finally:
        app.stop()


def save(f, obj):
    print(json.dumps(obj, ensure_ascii=False), file=f, flush=True)


def load(n, f):
    app = Instance()
    mix = [
        "На сколько дней доступна корзина на Team?",
        "Какой лимит файла на Team?",
        "Есть ли SAML SSO по нашему тарифу?",
    ]

    def send(i):
        try:
            return client(
                app.url,
                "alice",
                dict(operation="message", session=uid(), text=mix[i % 3], idempotency_key=uid()),
            )
        except Exception as e:
            return dict(state="error", error=type(e).__name__)

    try:
        save(f, dict(warmup=send(0), mix=mix))
        start = now()
        with ThreadPoolExecutor(n) as pool:
            for r in pool.map(send, range(30)):
                save(f, r)
        save(f, dict(elapsed=now() - start))
    finally:
        app.stop()


if __name__ == "__main__":
    mode = sys.argv[1]
    n = int(sys.argv[2]) if mode == "load" else 0
    with open(f"reports/{CONFIG}-{mode}{n or ''}.jsonl", "w") as f:
        if n:
            load(n, f)
        else:
            for i in range(2 if mode == "eval" else 1):
                for c in map(json.loads, Path(f"data/cases_{mode}.jsonl").read_text().splitlines()):
                    row = trial(c)
                    save(f, dict(row, attempt=i + 1))
                    print(row["case"], row["steps"][-1]["state"])
