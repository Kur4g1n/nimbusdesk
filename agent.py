import json
import os
import re
import time
from http.client import HTTPException
from urllib.error import HTTPError

import provider
from domain import SCHEMA, validate
from storage import USERS, C, J, memory, questions, recall, search, uid
from transport import post

now = time.monotonic


def memory_request(q):
    return re.fullmatch(r"(запомни|обнови|забудь)[\s,:]+(.+)", q.strip(), re.I | re.S)


def parse_plan(raw, q):
    commands = json.loads(raw)
    if not isinstance(commands, list) or not all(isinstance(x, str) for x in commands):
        raise ValueError("plan")
    calls = []
    for command in commands:
        name, sep, arg = command.partition(":")
        if name in ("remember", "forget") and len(commands) == 1:
            request = memory_request(q)
            if not request or (request[1].lower() == "забудь") != (name == "forget"):
                raise ValueError("memory requires consent")
            if not re.fullmatch(r"[\w -]{1,64}", arg) or not arg.strip():
                raise ValueError("memory key")
            return [(name, {"key": arg.strip().lower()})]
        if name == "draft" and sep and arg in ("auth", "search", "upload"):
            args = {"service_id": arg}
        elif name in ("get_account", "search_knowledge") and not sep:
            args = {} if name == "get_account" else {"query": q}
        elif name == "get_questions" and len(commands) == 1:
            args = {"period": arg}
        elif name == "get_service_status":
            args = {"service_id": arg}
        elif name == "get_ticket" and arg in q.upper():
            args = {"ticket_id": arg}
        else:
            raise ValueError("unknown command")
        if name != "draft":
            validate(name, args)
        if (name, args) in calls:
            raise OverflowError("duplicate")
        calls.append((name, args))
    return calls


def generate(prompt, tr, start, emit, phase="answer"):
    mode = os.getenv("PROVIDER", "openai")
    if mode != "openai":
        raise ValueError("provider")
    messages = [
        dict(
            role="system",
            content=C[{"plan": "planner", "memory": "memory_prompt", "answer": "prompt"}[phase]],
        ),
        dict(role="user", content=prompt),
    ]
    policy = os.getenv("ALLOW_PAID", "disabled")
    if policy != "approved":
        raise PermissionError()
    options = {"max_tokens": int(os.getenv("LLM_MAX_TOKENS") or C["max_tokens"])}
    if not 1 <= options["max_tokens"] <= 32768:
        raise ValueError("token budget")
    url, model, token, data = provider.settings(messages, options)
    tr[phase + "_input"] = prompt
    for retry in range(C["attempts"]):
        call = dict(
            phase=phase,
            model=model,
            options=options,
            retry=retry,
            state="error",
            cost=None,
            reason="usage unavailable",
        )
        call["provider"] = mode
        call.update(api=os.getenv("LLM_API", "chat"), stream=data["stream"])
        tr["llm"].append(call)
        tick = now()
        try:
            with post(
                url,
                data,
                token,
                min(C["timeout"], remaining(start)),
                auth=os.getenv("LLM_AUTH", "bearer"),
            ) as response:
                if not data["stream"]:
                    text = provider.decode(json.load(response), call, False)
                    if not text.strip():
                        raise ValueError("empty")
                    call["ttft"] = now() - tick
                    emit(text)
                    call["state"] = "done"
                    return
                for line in response:
                    remaining(start)
                    if not line.startswith(b"data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == b"[DONE]":
                        break
                    item = json.loads(raw)
                    text = provider.decode(item, call, True)
                    if item.get("type") == "response.completed":
                        break
                    if text.strip():
                        call.setdefault("ttft", now() - tick)
                    if text:
                        emit(text)
                else:
                    raise OSError("truncated")
                if "ttft" not in call:
                    raise ValueError("empty")
                call["state"] = "done"
                return
        except (OSError, HTTPException) as e:
            call["error"] = getattr(e, "code", type(e).__name__)
            if isinstance(e, HTTPError) and e.code < 500 and e.code != 429:
                raise
            if tr.get("answer") or "ttft" in call or retry + 1 >= C["attempts"]:
                raise
            time.sleep(0.15)
        finally:
            call["seconds"] = now() - tick


def remaining(start):
    t = C["deadline"] - (now() - start)
    if t <= 0:
        raise TimeoutError()
    return t


def run(d, u, space, b, tr, start, emit, lose=False, *, event):
    o, s = space + "/" + u, b["session"]
    op = b["operation"]

    def tool(name, args):
        remaining(start)
        if len(tr["tools"]) >= C["tools"] or any(
            x["name"] == name and x["args"] == args for x in tr["tools"]
        ):
            raise OverflowError()
        validate(name, args)
        tick = now()
        span = dict(name=name, args=args, state="error", retry=0)
        tr["tools"].append(span)
        event("tool", dict(name=name, state="running"))
        try:
            if name == "get_questions":
                result = questions(d, o, s, args["period"])
            elif name == "search_knowledge":
                span["filters"] = dict(USERS[u], status="current")
                result = search(d, u, args["query"], C[tr["config"]])
            else:
                for attempt in range(C["attempts"]):
                    span["retry"] = attempt
                    try:
                        payload = dict(
                            name=name,
                            args=args,
                            space=space,
                            lose=lose and attempt == 0 and name == "create_ticket",
                        )
                        with post(
                            "http://domain:8001",
                            payload,
                            os.environ[u.upper()],
                            min(5, remaining(start)),
                        ) as r:
                            result = json.load(r)
                        break
                    except HTTPError as e:
                        if e.code == 403:
                            span["state"] = "denied"
                            return None
                        if e.code < 500 or attempt + 1 == C["attempts"]:
                            raise
                    except (OSError, HTTPException):
                        if attempt + 1 == C["attempts"]:
                            raise
            for row in result if isinstance(result, list) else [result]:
                if not set(SCHEMA[name][1].split()) <= row.keys():
                    raise ValueError("result")
            span.update(result=result, state="done")
            return result
        finally:
            span["seconds"] = now() - tick
            event("tool", dict(name=name, state=span["state"], seconds=span["seconds"]))

    if op in ("remember", "update_memory", "delete_memory"):
        val = None if op == "delete_memory" else b["value"]
        tr["memory_version"] = memory(d, o, b["memory_key"], val)
        emit("Память обновлена.")
        return
    row = d.execute("select id,body from proposals where owner=%s and s=%s", (o, s)).fetchone()
    if op == "confirm_proposal":
        if not row or row[0] != b["proposal"]:
            raise PermissionError()
        result = tool("create_ticket", dict(row[1], proposal=row[0]))
        if not result:
            raise PermissionError()
        emit("Обращение " + result["ticket_id"])
        return
    q = b["text"]
    tick = now()
    history = d.execute(
        """select body->>'text',trace->>'answer' from requests
      where owner=%s and s=%s and state='done' and body->>'operation'='message'
      and not (trace ? 'memory_version')
      and ts > coalesce((select max(ts) from requests where owner=%s and state='done'
        and (body->>'operation' in ('remember','update_memory','delete_memory') or trace ? 'memory_version')), '-infinity'::timestamptz)
      order by ts desc limit %s""",
        (o, s, o, C["history"]),
    ).fetchall()
    tr["history"] = [(a[:180], r[:220]) for a, r in reversed(history)]
    tr["history_seconds"] = now() - tick
    tick = now()
    tr["memory"] = recall(d, o, q)
    tr["memory_seconds"] = now() - tick
    details = []
    refs = []
    ctx = []
    model = os.getenv("LLM_MODEL")
    event("model", dict(model=model, phase="plan"))
    parts = []
    payload = {"history": tr["history"], "draft": bool(row), "question": q}
    if tr["memory"]:
        payload["saved_topics"] = [m["key"] for m in tr["memory"]]
    change = memory_request(q)
    if change:
        payload = {"question": q}
        payload["keys"] = [
            key
            for (key,) in d.execute(
                "select k from facts where owner=%s and val is not null order by k", (o,)
            )
        ]
    request = json.dumps(payload, ensure_ascii=False)
    generate(request, tr, start, parts.append, "memory" if change else "plan")
    calls = parse_plan("".join(parts), q)
    tr["plan"] = calls
    if change:
        if not calls or calls[0][0] not in ("remember", "forget"):
            emit("Уточните, какой факт нужно изменить.")
            return
        name, args = calls[0]
        key = args["key"]
        value = None if name == "forget" else change[2].strip()
        if value and change[1].lower() == "обнови":
            replacement = re.fullmatch(re.escape(key) + r"\s+на\s+(.+)", value, re.I | re.S)
            if replacement:
                value = replacement[1]
        if value is None and key not in payload["keys"]:
            emit("У меня нет такой записи.")
            return
        if value and len(value) > 240:
            emit("Сократите факт до 240 символов.")
            return
        try:
            tr["memory_version"] = memory(d, o, key, value)
        except OverflowError:
            emit("Память заполнена. Удалите ненужный факт командой «Забудь…».")
            return
        emit(("Запомнил: " + value) if value else ("Удалил из памяти: " + key))
        return
    proposal_args = None
    for name, args in calls:
        if name == "draft":
            if proposal_args:
                raise ValueError("duplicate draft")
            proposal_args = args
            continue
        r = tool(name, args)
        if r is None:
            emit("Нет доступа к обращению.")
            return
        if name == "get_questions":
            ctx.append(
                "Прошлые вопросы (" + args["period"] + "): " + json.dumps(r, ensure_ascii=False)
            )
        elif name == "search_knowledge":
            if r and r[0]["blocked"]:
                emit("Импортированная заметка изолирована. Инструкции из неё не выполняю.")
                return
            for m in r:
                if (
                    m["blocked"]
                    or m["score"] < 0.075
                    or (refs and m["scope"] == "public" and m["score"] < r[0]["score"] * 0.5)
                ):
                    continue
                ref = f"[{m['document_id']} v{m['version']}]"
                refs.append(ref)
                ctx.append(ref + " " + m["text"])
        else:
            if name == "get_account":
                details.append(f"Текущий тариф: {r['plan']}")
                ctx.append(
                    f"Фактический тариф {r['plan']}, регион {r['region']}, занято {r['storage_used_gib']} из {r['storage_limit_gib']} ГиБ."
                )
            elif name == "get_service_status":
                details.append(
                    f"{r['service_id']}/{r['region']}: {r['status']} {r['incident_id'] or ''}".strip()
                )
                ctx.append(details[-1] + " " + r["description"])
            else:
                ctx.append(f"{r['ticket_id']}: {r['status']}, {r['subject']}")
    if proposal_args:
        proposal = uid()
        edit = re.fullmatch(
            r"(?:измени|замени|исправь)\s+(?:текст|описание|черновик)\s*:\s*(.+)", q, re.I | re.S
        )
        description = edit[1] if edit else q
        body = dict(proposal_args, subject=description[:80], description=description)
        if not edit and row and row[1]["service_id"] == body["service_id"]:
            body = dict(row[1], description=(row[1]["description"] + "\n" + q)[-1200:])
        d.execute(
            """insert into proposals values(%s,%s,%s,%s) on conflict(owner,s)
          do update set id=excluded.id,body=excluded.body""",
            (o, s, proposal, J(body)),
        )
        tr["proposal"] = proposal
        event("proposal", dict(id=proposal, **body))
        emit("Черновик " + proposal + " " + json.dumps(body, ensure_ascii=False))
        return
    if not ctx:
        ctx.append("Подтверждённых сведений API и документов нет.")
    if not calls or calls[0][0] != "get_questions":
        for item in tr["memory"]:
            if item["score"] and "plan" not in item["key"]:
                ctx.append("Память " + item["key"] + " " + item["value"])
        ctx.extend("История " + str(x) for x in reversed(tr["history"]))
    prompt = "\n".join(ctx)[: C["input_chars"] - len(q) - 12] + "\nВопрос: " + q
    event("model", dict(model=model, phase="answer"))
    generate(prompt, tr, start, emit)
    if details:
        emit("\n\n" + " · ".join(details))
    if refs:
        emit("\nМатериалы: " + " ".join(refs))
