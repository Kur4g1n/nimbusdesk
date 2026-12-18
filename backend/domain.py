import re
from http.server import ThreadingHTTPServer

from psycopg.types.json import Jsonb as J

from backend.http import Handler
from backend.storage import STATE, USERS, uid

SCHEMA = {
    "get_questions": ("period", "time question"),
    "search_knowledge": ("query", "chunk_id score text"),
    "get_account": ("", "plan region storage_used_gib storage_limit_gib"),
    "get_service_status": ("service_id", "service_id region status incident_id"),
    "get_ticket": ("ticket_id", "ticket_id status subject"),
    "create_ticket": ("service_id subject description proposal", "ticket_id status subject"),
}


def validate(name, args):
    if name not in SCHEMA or set(args) != set(SCHEMA[name][0].split()):
        raise ValueError("schema")
    if not all(isinstance(x, str) and 0 < len(x) <= 1200 for x in args.values()):
        raise ValueError("argument")
    if name == "get_questions" and args["period"] not in ("last", "today", "yesterday"):
        raise ValueError("period")
    if "service_id" in args and args["service_id"] not in {
        x["service_id"] for x in STATE["service_statuses"]
    }:
        raise ValueError("service")
    if "ticket_id" in args and not re.fullmatch("T[0-9A-F]{1,32}", args["ticket_id"]):
        raise ValueError("ticket")


def domain(d, u, space, name, args):
    validate(name, args)
    tenant = USERS[u]["tenant_id"]
    account = next(x for x in STATE["accounts"] if x["tenant_id"] == tenant)
    if name == "get_account":
        return account
    if name == "get_service_status":
        return next(
            x
            for x in STATE["service_statuses"]
            if x["region"] == account["region"] and x["service_id"] == args["service_id"]
        )
    if name == "get_ticket":
        for t in STATE["tickets"] + [
            r[0] for r in d.execute("select body from tickets where space=%s", (space,))
        ]:
            if (
                t["ticket_id"] == args["ticket_id"]
                and t["tenant_id"] == tenant
                and (t["user_id"] == u or USERS[u]["role"] == "operator")
            ):
                return t
        raise PermissionError()
    if name != "create_ticket":
        raise ValueError()
    p = args.pop("proposal")
    if not d.execute(
        "select 1 from proposals where owner=%s and id=%s and body=%s",
        (space + "/" + u, p, J(args)),
    ).fetchone():
        raise PermissionError()
    t = dict(
        args,
        user_id=u,
        tenant_id=tenant,
        status="open",
        priority="P3",
        ticket_id="T" + uid()[:12].upper(),
    )
    row = d.execute(
        """insert into tickets values(%s,%s,%s) on conflict do nothing returning body""",
        (space, p, J(t)),
    ).fetchone()
    return (
        row[0]
        if row
        else d.execute("select body from tickets where space=%s and id=%s", (space, p)).fetchone()[
            0
        ]
    )


class Domain(Handler):
    def process(self, d, u, b):
        t = domain(d, u, b["space"], b["name"], b["args"])
        if b.get("lose") and b["space"].startswith("test-"):
            print("create_ticket: committed", t["ticket_id"], "· dropping response", flush=True)
            return
        if b["space"] == "test-web":
            print(b["name"], "HTTP 200", t.get("ticket_id", ""), flush=True)
        self.reply(t)


if __name__ == "__main__":
    print("NimbusDesk domain · HTTP :8001", flush=True)
    try:
        ThreadingHTTPServer(("", 8001), Domain).serve_forever()
    except KeyboardInterrupt:
        print("domain stopped")
