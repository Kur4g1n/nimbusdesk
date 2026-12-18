import json
import re

from backend.domain import validate
from backend.llm import client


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


def plan(payload, tr, start, phase="plan"):
    parts = []
    client.generate(json.dumps(payload, ensure_ascii=False), tr, start, parts.append, phase)
    tr["plan"] = parse_plan("".join(parts), payload["question"])
    return tr["plan"]
