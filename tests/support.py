import json
import unittest
from unittest.mock import patch

from backend.storage import uid
from experiments.bench import Instance, client


def msg(text, **kw):
    return dict(operation="message", text=text, session="a", idempotency_key=uid()) | kw


def fake_model(prompt, tr, start, emit, phase="answer"):
    if phase == "answer":
        emit(prompt)
        return
    tr[phase + "_input"] = prompt
    q = json.loads(prompt)["question"]
    plan = ["search_knowledge"]
    if q.startswith(("Запомни", "Обнови")):
        plan = ["remember:проект"]
    elif q.startswith("Забудь"):
        plan = ["forget:проект"]
    elif "спрашивал" in q:
        plan = ["get_questions:yesterday" if "вчера" in q else "get_questions:last"]
    elif "T10" in q or "T200" in q:
        plan = ["get_ticket:" + q[q.index("T") :][:4]]
    elif "Вход сейчас" in q:
        plan = ["get_account", "get_service_status:auth"]
    elif any(w in q for w in ("заявку", "обращение", "Исправь")):
        plan = ["draft:search"]
    emit(json.dumps(plan))


class ServiceCase(unittest.TestCase):
    def setUp(self):
        with patch("backend.llm.client.generate", fake_model):
            self.app = Instance()
        self.addCleanup(self.app.stop)

    def ask(self, b, u="alice"):
        return client(self.app.url, u, b)

    def confirm(self, p):
        return dict(operation="confirm_proposal", proposal=p, session="a", idempotency_key=uid())
