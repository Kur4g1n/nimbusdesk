import json
import os
import sys
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

from backend.transport import events, post

URL = os.getenv("NIMBUS_URL", "http://localhost:8000").rstrip("/")


def price(tr):
    return "USD —" if tr.get("usd") is None else f"USD {tr['usd']:.8f}"


def cli(u, s, op, *args):
    target = urlsplit(URL)
    if target.scheme != "https" and not (
        target.scheme == "http" and target.hostname in ("localhost", "127.0.0.1")
    ):
        raise SystemExit("Remote CLI requires HTTPS")
    token = os.getenv("NIMBUS_TOKEN")
    if not token:
        if URL != "http://localhost:8000" or u not in ("alice", "anton", "boris", "olga"):
            raise SystemExit("Set NIMBUS_TOKEN")
        token = os.environ[u.upper()]
    if op == "traces":
        with post(URL + "/traces", {}, token, 10) as r:
            for rid, state, tr in json.load(r):
                if args and args[0] == rid:
                    print(json.dumps(tr, indent=2, ensure_ascii=False))
                elif not args:
                    print(
                        rid,
                        state,
                        price(tr),
                        tr.get("config"),
                        tr.get("seconds"),
                        [x["name"] for x in tr.get("tools", [])],
                        tr.get("answer", "")[:60],
                    )
        return
    b = dict(operation=op, session=s, idempotency_key=os.getenv("KEY") or uuid.uuid4().hex)
    if op == "message":
        b["text"] = " ".join(args)
    elif op == "confirm_proposal":
        b["proposal"] = args[0]
    else:
        b["memory_key"] = args[0]
        if op != "delete_memory":
            b["value"] = " ".join(args[1:])
    with post(URL + "/chat", b, token, 135) as r:
        for event, data in events(r):
            if event == "text":
                print(data, end="", flush=True)
            elif event == "tool" and data["state"] == "running":
                print(f"[{data['name']}]", file=sys.stderr)
            elif event in ("replay", "end"):
                if event == "replay":
                    print(data["answer"])
                print(
                    "\n",
                    data["id"],
                    data["state"],
                    data.get("reason", ""),
                    data["config"],
                    price(data),
                )
                if data["state"] != "done":
                    raise SystemExit(1)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        raise SystemExit(
            "-m backend.cli USER SESSION message TEXT | traces [ID] | confirm_proposal ID | remember KEY VALUE | update_memory KEY VALUE | delete_memory KEY"
        )
    try:
        cli(*sys.argv[1:])
    except HTTPError as exc:
        raise SystemExit(f"API HTTP {exc.code}")
    except (KeyError, IndexError):
        raise SystemExit("Check NIMBUS_TOKEN and command arguments")
    except (URLError, OSError) as exc:
        raise SystemExit(f"API unavailable: {exc}")
