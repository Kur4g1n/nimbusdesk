import os

from backend import memory
from backend.llm import client

from .context import Context
from .planner import memory_request, plan
from .proposals import confirm, draft
from .tools import Tools


def run(d, u, space, b, tr, start, emit, lose=False, *, event):
    tools = Tools(d, u, space, b["session"], tr, start, event, lose)
    owner, session = tools.owner, tools.session
    op = b["operation"]
    if op in ("remember", "update_memory", "delete_memory"):
        value = None if op == "delete_memory" else b["value"]
        tr["memory_version"] = memory.save(d, owner, b["memory_key"], value)
        return emit("Память обновлена.")
    row = d.execute(
        "select id,body from proposals where owner=%s and s=%s", (owner, session)
    ).fetchone()
    if op == "confirm_proposal":
        return emit(confirm(row, b["proposal"], tools))

    question = b["text"]
    memory.load_history(d, owner, session, question, tr)
    model = os.getenv("LLM_MODEL")
    event("model", dict(model=model, phase="plan"))
    if change := memory_request(question):
        keys = memory.active_keys(d, owner)
        plan({"question": question, "keys": keys}, tr, start, "memory")
        return memory.apply_change(d, owner, tr, change, keys, emit)

    payload = {"history": tr["history"], "draft": bool(row), "question": question}
    if tr["memory"]:
        payload["saved_topics"] = [item["key"] for item in tr["memory"]]
    context = Context()
    proposal = None
    for name, args in plan(payload, tr, start):
        if name == "draft":
            if proposal:
                raise ValueError("duplicate draft")
            proposal = args
            continue
        result = tools(name, args)
        if result is None:
            return emit("Нет доступа к обращению.")
        if not context.add(name, args, result):
            return emit("Импортированная заметка изолирована. Инструкции из неё не выполняю.")
    if proposal:
        return emit(draft(d, owner, session, question, row, proposal, tr, event))
    event("model", dict(model=model, phase="answer"))
    client.generate(context.prompt(question, tr), tr, start, emit)
    context.footer(emit)
