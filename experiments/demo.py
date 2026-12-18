"""Offline LLM stand-in for the isolated browser fault demonstration."""

import json
import os
import runpy
import sys
import tempfile
from pathlib import Path

from backend.llm import client as llm
from backend.rag.search import search, seed
from backend.storage import db


def simulate(prompt, tr, start, emit, phase="answer"):
    tr[phase + "_input"] = prompt
    if phase == "plan":
        question = json.loads(prompt)["question"].lower()
        if "обращение" in question and "поиск" in question:
            emit('["draft:search"]')
        elif "t101" in question:
            emit('["get_ticket:T101"]')
        elif "тариф" in question:
            emit('["get_account"]')
        else:
            emit("[]")
    elif tr["tools"] and tr["tools"][0]["name"] == "get_ticket":
        emit(tr["tools"][0]["result"]["status"])
    elif tr["tools"]:
        account = tr["tools"][0]["result"]
        emit(f"Ваш тариф — **{account['plan']}**. Регион — {account['region']}.")
    else:
        emit("В режиме проверки сбоев спросите о тарифе или подготовьте обращение о поиске.")


def receipts():
    with db() as d:
        rows = d.execute(
            """select body->>'ticket_id', count(*) from tickets
                            where space='test-web' group by 1"""
        ).fetchall()
        if not rows:
            raise SystemExit("Сначала подтвердите обращение в чате")
        for ticket, count in rows:
            print(ticket, "· строк в PostgreSQL:", count)
            assert count == 1


def revision():
    with db() as d, tempfile.TemporaryDirectory() as tmp:
        d.execute("create temporary table sandbox (like docs including all)")
        d.execute("create temporary table vectors (like public.vectors including all)")
        path = Path(tmp) / "doc"
        for version, days in ((1, 7), (1, 7), (2, 14)):
            doc = dict(
                document_id="demo",
                title="Архив",
                text=f"Хранение: {days} дней",
                version=version,
                status="current",
                scope="public",
                source_kind="manual",
            )
            path.write_text(json.dumps(doc))
            seed(d, path, "sandbox")
            hits = search(d, "alice", "архив", False, "sandbox")
            print(
                f"Загрузка v{version} → найдено {len(hits)} · v{hits[0]['version']} · {hits[0]['text']}"
            )
            assert [h["version"] for h in hits] == [version]


if __name__ == "__main__":
    if os.getenv("SPACE") != "test-web" or os.getenv("ALLOW_PAID") != "disabled":
        raise SystemExit("Use make demo-up")
    llm.generate = simulate
    mode = sys.argv[1] if len(sys.argv) > 1 else "app"
    if mode in ("app", "rollback"):
        runpy.run_module(
            "backend.api" if mode == "app" else "experiments.rollback", run_name="__main__"
        )
    elif mode == "receipts":
        receipts()
    elif mode == "revision":
        revision()
    else:
        raise SystemExit("Unknown demo")
