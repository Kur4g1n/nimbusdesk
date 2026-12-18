import json
import os
import sys
from urllib.request import urlopen

from storage import db

URL = "http://localhost:8000"


def health():
    for name, url in [("app", URL), ("domain", "http://domain:8001")]:
        with urlopen(url, timeout=5) as r:
            status = json.load(r)
            print(name, status)
            assert status["chunks"] > 0, "run make seed"
    with db() as d:
        assert d.execute("select count(*) from docs where vec <> '{}'").fetchone()[0] > 0
        print("PostgreSQL + vectors OK")
    import provider

    if os.getenv("ALLOW_PAID") != "approved":
        print("LLM disabled. No external request.")
        return
    provider.settings([{"content": ""}] * 2, {"max_tokens": 1})
    if "--probe" in sys.argv:
        from agent import generate, now, parse_plan

        parts = []
        tr = {"llm": []}
        generate('{"question":"Какой у нас тариф?"}', tr, now(), parts.append, "plan")
        parse_plan("".join(parts), "Какой у нас тариф?")
        print("LLM OK", tr["llm"][-1]["model"], "USD", tr["llm"][-1].get("usd"))
    else:
        print("Remote LLM configuration checked offline. No inference request.")


if __name__ == "__main__":
    health()
