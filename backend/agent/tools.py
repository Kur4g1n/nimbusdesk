import json
import os
from dataclasses import dataclass
from http.client import HTTPException
from time import monotonic as now
from typing import Callable
from urllib.error import HTTPError

from psycopg import Connection

from backend.config import C, remaining
from backend.domain import SCHEMA, validate
from backend.memory import questions
from backend.rag.search import search
from backend.storage import USERS
from backend.transport import post


@dataclass
class Tools:
    db: Connection
    user: str
    space: str
    session: str
    trace: dict
    start: float
    event: Callable
    lose: bool = False

    @property
    def owner(self):
        return self.space + "/" + self.user

    def remote(self, name, args, span):
        for attempt in range(C["attempts"]):
            span["retry"] = attempt
            payload = dict(
                name=name,
                args=args,
                space=self.space,
                lose=self.lose and attempt == 0 and name == "create_ticket",
            )
            try:
                with post(
                    "http://domain:8001",
                    payload,
                    os.environ[self.user.upper()],
                    min(5, remaining(self.start)),
                ) as response:
                    return json.load(response)
            except HTTPError as exc:
                if exc.code == 403:
                    return None
                if exc.code < 500 or attempt + 1 == C["attempts"]:
                    raise
            except (OSError, HTTPException):
                if attempt + 1 == C["attempts"]:
                    raise

    def __call__(self, name, args):
        tr = self.trace
        remaining(self.start)
        if len(tr["tools"]) >= C["tools"] or any(
            x["name"] == name and x["args"] == args for x in tr["tools"]
        ):
            raise OverflowError()
        validate(name, args)
        tick = now()
        span = dict(name=name, args=args, state="error", retry=0)
        tr["tools"].append(span)
        self.event("tool", dict(name=name, state="running"))
        try:
            if name == "get_questions":
                result = questions(self.db, self.owner, self.session, args["period"])
            elif name == "search_knowledge":
                span["filters"] = dict(USERS[self.user], status="current")
                result = search(self.db, self.user, args["query"], C[tr["config"]])
            else:
                result = self.remote(name, args, span)
                if result is None:
                    span["state"] = "denied"
                    return None
            for row in result if isinstance(result, list) else [result]:
                if not set(SCHEMA[name][1].split()) <= row.keys():
                    raise ValueError("result")
            span.update(result=result, state="done")
            return result
        finally:
            span["seconds"] = now() - tick
            self.event("tool", dict(name=name, state=span["state"], seconds=span["seconds"]))
