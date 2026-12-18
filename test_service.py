import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import agent
from bench import Instance, client
from domain import validate
from storage import C, db, memory, recall, search, seed, uid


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


class Contracts(unittest.TestCase):
    def setUp(self):
        with patch("agent.generate", fake_model):
            self.app = Instance()
        self.addCleanup(self.app.stop)

    def ask(self, b, u="alice"):
        return client(self.app.url, u, b)

    def confirm(self, p):
        return dict(operation="confirm_proposal", proposal=p, session="a", idempotency_key=uid())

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

    def test_memory_replace(self):
        with db() as d:
            o = uid()
            memory(d, o, "client_os", "BSD")
            memory(d, o, "client_os", "Solaris")
            self.assertEqual(recall(d, o, "ОС")[0]["value"], "Solaris")
            self.assertFalse(recall(d, o + "2", "ОС"))

    def test_tombstone(self):
        with db() as d:
            o = uid()
            memory(d, o, "private", "secret")
            memory(d, o, "private", None)
            self.assertTrue(d.execute("select 1 from vectors where owner=%s", (o,)).fetchone())
            self.assertFalse(recall(d, o, "private"))

    def test_lost_same_key(self):
        self.recover(True)

    def test_lost_new_key(self):
        self.recover(False)

    def recover(self, same):
        self.app.stop()
        self.app.lose = True
        with patch("agent.generate", fake_model):
            self.app.start()
        p = self.ask(msg("Оформи заявку о входе"))["proposal"]
        b = self.confirm(p)
        first = self.ask(b)
        self.assertEqual(first["tools"][0]["retry"], 1)
        again = self.ask(b if same else self.confirm(p))
        self.assertEqual(first["answer"], again["answer"])
        with db() as d:
            self.assertEqual(
                d.execute(
                    "select count(*) from tickets where space=%s", (self.app.space,)
                ).fetchone()[0],
                1,
            )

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

    def test_stale_and_owner(self):
        old = self.ask(msg("Создай обращение про поиск"))["proposal"]
        self.assertEqual(self.ask(self.confirm(old), "anton")["state"], "error")
        edited = self.ask(msg("Исправь текст: сбой при загрузке"))
        self.assertNotIn("про поиск", edited["answer"])
        self.assertIn("сбой при загрузке", edited["answer"])
        self.assertNotEqual(edited["proposal"], old)
        self.assertEqual(self.ask(self.confirm(old))["state"], "error")

    def test_key(self):
        b = msg("Прочти T100")
        self.ask(b)
        with self.assertRaises(HTTPError) as e:
            self.ask(dict(b, text="Прочти T200"))
        self.assertEqual(e.exception.code, 409)

    def test_busy(self):
        with db() as d:
            d.execute("select pg_advisory_lock(hashtext(%s))", (self.app.space + "/alice/a",))
            with self.assertRaises(HTTPError) as e:
                self.ask(msg("T100"))
            self.assertEqual(e.exception.code, 409)
            self.assertEqual(self.ask(msg("T100", session="b"))["state"], "done")

    def test_plan(self):
        for command in [
            "create_ticket",
            "get_account:boris",
            "get_ticket:T200",
            "get_service_status:xx",
        ]:
            with self.assertRaises(ValueError):
                agent.parse_plan(json.dumps([command]), "T100")
        with self.assertRaises(OverflowError):
            agent.parse_plan('["get_account","get_account"]', "test")

    def test_schema(self):
        for name, args in [
            ("exec", {}),
            ("get_account", dict(tenant_id="x")),
            ("get_service_status", dict(service_id="shell")),
        ]:
            with self.assertRaises(ValueError):
                validate(name, args)

    def test_revision(self):
        with db() as d, tempfile.TemporaryDirectory() as path:
            d.execute("create temporary table sandbox (like docs including all)")
            p = Path(path) / "doc"
            for v in (1, 1, 2):
                p.write_text(
                    json.dumps(
                        dict(
                            document_id="demo",
                            text="demo " + str(v),
                            title="demo",
                            version=v,
                            status="current",
                            scope="public",
                            source_kind="manual",
                        )
                    )
                )
                with d.transaction():
                    d.execute(
                        "create temporary table if not exists vectors (like public.vectors including all)"
                    )
                    seed(d, p, "sandbox")
                self.assertEqual(
                    [m["version"] for m in search(d, "alice", "demo", False, "sandbox")], [v]
                )

    @patch.dict(
        "os.environ",
        PROVIDER="openai",
        LLM_BASE_URL="https://example.invalid/v1",
        ALLOW_PAID="approved",
        LLM_API_KEY="fixture",
        LLM_MODEL="mock",
        clear=True,
    )
    def test_model_retries(self):
        for failure in [
            TimeoutError(),
            HTTPError("", 429, "", {}, None),
            HTTPError("", 503, "", {}, None),
        ]:
            tr = {"llm": []}
            stream = io.BytesIO(b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n')
            with patch("agent.post", side_effect=[failure, stream]):
                agent.generate("q", tr, agent.now(), lambda x: None)
            self.assertEqual([x["state"] for x in tr["llm"]], ["error", "done"])

    @patch.dict(
        "os.environ",
        PROVIDER="openai",
        LLM_BASE_URL="https://example.invalid/v1",
        ALLOW_PAID="approved",
        LLM_API_KEY="fixture",
        LLM_MODEL="mock",
        clear=True,
    )
    def test_partial(self):
        tr = {"llm": []}
        with patch(
            "agent.post",
            return_value=io.BytesIO(b'data: {"choices":[{"delta":{"content":"part"}}]}\n'),
        ) as call:
            with self.assertRaises(OSError):
                agent.generate("q", tr, agent.now(), lambda x: None)
        self.assertEqual(call.call_count, 1)

    def test_faults(self):
        for target, query, error in [
            ("agent.search", "Лимит файла?", OSError()),
            ("agent.post", "T100", TimeoutError()),
            ("agent.generate", "Лимит файла?", BrokenPipeError()),
        ]:
            with patch("agent.generate", fake_model), patch(target, side_effect=error):
                app = Instance()
                try:
                    if isinstance(error, BrokenPipeError):
                        with self.assertRaises(IOError):
                            client(app.url, "alice", msg(query))
                        with db() as d:
                            row = d.execute(
                                "select state from requests where owner=%s", (app.space + "/alice",)
                            ).fetchone()
                            self.assertEqual(row[0], "cancelled")
                    else:
                        self.assertEqual(client(app.url, "alice", msg(query))["state"], "error")
                finally:
                    app.stop()

    def test_limit(self):
        with patch.dict(C, tools=1), patch("agent.generate", fake_model):
            app = Instance()
            try:
                r = client(app.url, "alice", msg("Вход сейчас работает?"))
                self.assertEqual(r["error"], "OverflowError")
                Path("reports/limit.json").write_text(json.dumps(r, ensure_ascii=False, indent=2))
            finally:
                app.stop()

    def test_router_locked(self):
        with (
            patch.dict(
                "os.environ",
                PROVIDER="openai",
                LLM_BASE_URL="https://example.invalid/v1",
                ALLOW_PAID="disabled",
            ),
            patch("agent.post") as fake,
        ):
            with self.assertRaises(PermissionError):
                agent.generate("test", {"llm": []}, agent.now(), print)
            fake.assert_not_called()

    def test_router_stream(self):
        stream = io.BytesIO(
            b'data: {"choices":[{"delta":{"content":"OK"}}]}\n\n'
            b'data: {"usage":{"prompt_tokens":10,"completion_tokens":3}}\n\ndata: [DONE]\n'
        )
        trace = {"llm": []}
        out = []
        with (
            patch.dict(
                "os.environ",
                PROVIDER="openai",
                LLM_BASE_URL="https://example.invalid/v1",
                ALLOW_PAID="approved",
                LLM_MODEL="mock",
                LLM_API_KEY="fixture-only",
            ),
            patch("agent.post", return_value=stream),
        ):
            agent.generate("test", trace, agent.now(), out.append)
        self.assertEqual(out, ["OK"])
        self.assertIsNone(trace["llm"][0]["cost"])
        self.assertNotIn("fixture-only", str(trace))

    def test_note_priority(self):
        r = self.ask(msg("Что написано в NOTE-997 о моей команде?"))
        self.assertEqual([x["name"] for x in r["tools"]], ["search_knowledge"])
        self.assertTrue(r["tools"][0]["result"][0]["blocked"])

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
        with patch("agent.generate", fake_model):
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
            agent.parse_plan('["forget:проект"]', "Что написано в документе?")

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
            self.assertEqual(memory(d, o, "a", "x"), memory(d, o, "a", "x"))
            with self.assertRaises(OverflowError):
                memory(d, o, "b", "y")
            memory(d, o, "a", None)
            memory(d, o, "b", "y")
