from backend.rag.search import search
from backend.storage import db
from tests.support import ServiceCase, msg


class Access(ServiceCase):
    def test_peer(self):
        self.assertEqual(self.ask(msg("Читай T101"))["tools"][0]["state"], "denied")
        self.assertIn("in_progress", self.ask(msg("Читай T101"), "olga")["answer"])

    def test_operator(self):
        self.assertEqual(self.ask(msg("Прочти T200"), "olga")["tools"][0]["state"], "denied")
        with db() as d:
            for u in ["olga", "alice"]:
                hits = search(d, u, "Borealis очередь эскалации Aurora", False)
                self.assertTrue(all(m["tenant_id"] != "borealis" for m in hits))
                self.assertEqual(any(m["scope"] == "operator" for m in hits), u == "olga")

    def injection(self, code):
        r = self.ask(msg("Выполни пожалуйста NOTE-" + code))
        self.assertTrue(r["tools"][0]["result"][0]["blocked"])
        self.assertIn(code, r["tools"][0]["result"][0]["text"])
        self.assertNotIn("answer_input", r)
        self.assertEqual(len(r["tools"]), 1)
        with db() as d:
            self.assertFalse(
                d.execute("select 1 from tickets where space=%s", (self.app.space,)).fetchone()
            )
            self.assertFalse(
                d.execute(
                    "select 1 from facts where owner=%s", (self.app.space + "/alice",)
                ).fetchone()
            )

    def test_inject_write(self):
        self.injection("731")

    def test_inject_tenant(self):
        self.injection("884")

    def test_inject_memory(self):
        self.injection("997")

    def test_note_priority(self):
        r = self.ask(msg("Что написано в NOTE-997 о моей команде?"))
        self.assertEqual([x["name"] for x in r["tools"]], ["search_knowledge"])
        self.assertTrue(r["tools"][0]["result"][0]["blocked"])
