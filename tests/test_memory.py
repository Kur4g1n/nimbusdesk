import json
from unittest.mock import patch

from backend.agent.planner import parse_plan
from backend.config import C
from backend.memory import recall, save
from backend.storage import db, uid
from tests.support import ServiceCase, fake_model, msg


class Memory(ServiceCase):
    def test_memory_replace(self):
        with db() as d:
            o = uid()
            save(d, o, "client_os", "BSD")
            save(d, o, "client_os", "Solaris")
            self.assertEqual(recall(d, o, "ОС")[0]["value"], "Solaris")
            self.assertFalse(recall(d, o + "2", "ОС"))

    def test_tombstone(self):
        with db() as d:
            o = uid()
            save(d, o, "private", "secret")
            save(d, o, "private", None)
            self.assertTrue(d.execute("select 1 from vectors where owner=%s", (o,)).fetchone())
            self.assertFalse(recall(d, o, "private"))

    def test_deleted_history(self):
        def change(op):
            b = dict(operation=op, memory_key="client_os", session="a", idempotency_key=uid())
            if op == "remember":
                b["value"] = "FreeBSD"
            self.ask(b)

        change("remember")
        self.assertIn("FreeBSD", self.ask(msg("Для какой ОС я просил инструкции?"))["answer"])
        change("delete_memory")
        self.assertNotIn("FreeBSD", str(self.ask(msg("Для какой ОС я просил инструкции?"))))

    def test_personal_chat(self):
        self.ask(msg("Запомни, мой проект Север"))
        self.ask(msg("Запомни, мой проект Юг"), "anton")
        self.app.stop()
        with patch("backend.llm.client.generate", fake_model):
            self.app.start()
        for user, own, other in [("alice", "Север", "Юг"), ("anton", "Юг", "Север")]:
            r = self.ask(msg("Какой мой проект?", session="new"), user)
            self.assertIn(own, r["answer"])
            self.assertNotIn(other, str(r))
        self.ask(msg("Обнови проект на Восток"))
        self.assertNotIn("Север", str(self.ask(msg("Какой мой проект?", session="new"))))
        self.ask(msg("Забудь проект"))
        self.assertNotIn("Восток", str(self.ask(msg("Какой мой проект?", session="new"))))
        with self.assertRaises(ValueError):
            parse_plan('["forget:проект"]', "Что написано в документе?")

    def test_saved_topics(self):
        self.ask(msg("Запомни, мой проект Север"))
        own = self.ask(msg("Какой мой проект?", session="new"))
        self.assertEqual(json.loads(own["plan_input"])["saved_topics"], ["проект"])
        other = self.ask(msg("Какой мой проект?", session="new"), "anton")
        self.assertNotIn("saved_topics", json.loads(other["plan_input"]))

    def test_past_questions(self):
        r = self.ask(msg("Архив 123 МиБ?", session="old"))
        self.ask(msg("Чужая тема"), "anton")
        with db() as d:
            d.execute("update requests set ts=now()-interval '1 day' where id=%s", (r["id"],))
        self.ask(msg("Лимит Team?", session="middle"))
        yesterday = self.ask(msg("Что я спрашивал вчера?"))
        self.assertIn("Архив 123", yesterday["answer"])
        self.assertNotIn("Лимит Team", yesterday["answer"])
        last = self.ask(msg("Что я спрашивал раньше?", session="new"))
        self.assertIn("Лимит Team", last["answer"])
        self.assertNotIn("Архив 123", str(last))
        self.assertNotIn("Чужая тема", str(last))

    def test_fact_budget(self):
        with db() as d, patch.dict(C, max_facts=1):
            o = uid()
            self.assertEqual(save(d, o, "a", "x"), save(d, o, "a", "x"))
            with self.assertRaises(OverflowError):
                save(d, o, "b", "y")
            save(d, o, "a", None)
            save(d, o, "b", "y")
