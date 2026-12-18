import io
import json
from unittest.mock import patch
from urllib.error import HTTPError

from backend.agent.planner import parse_plan
from backend.config import C
from backend.domain import validate
from backend.llm import client as llm
from backend.storage import db
from experiments.bench import Instance, client
from tests.support import ServiceCase, fake_model, msg


class Faults(ServiceCase):
    def test_lost_same_key(self):
        self.recover(True)

    def test_lost_new_key(self):
        self.recover(False)

    def recover(self, same):
        self.app.stop()
        self.app.lose = True
        with patch("backend.llm.client.generate", fake_model):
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

    def test_plan(self):
        for command in [
            "create_ticket",
            "get_account:boris",
            "get_ticket:T200",
            "get_service_status:xx",
        ]:
            with self.assertRaises(ValueError):
                parse_plan(json.dumps([command]), "T100")
        with self.assertRaises(OverflowError):
            parse_plan('["get_account","get_account"]', "test")

    def test_schema(self):
        for name, args in [
            ("exec", {}),
            ("get_account", dict(tenant_id="x")),
            ("get_service_status", dict(service_id="shell")),
        ]:
            with self.assertRaises(ValueError):
                validate(name, args)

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
            with patch("backend.llm.client.post", side_effect=[failure, stream]):
                llm.generate("q", tr, llm.now(), lambda x: None)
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
            "backend.llm.client.post",
            return_value=io.BytesIO(b'data: {"choices":[{"delta":{"content":"part"}}]}\n'),
        ) as call:
            with self.assertRaises(OSError):
                llm.generate("q", tr, llm.now(), lambda x: None)
        self.assertEqual(call.call_count, 1)

    def test_faults(self):
        for target, query, error in [
            ("backend.agent.tools.search", "Лимит файла?", OSError()),
            ("backend.agent.tools.post", "T100", TimeoutError()),
            ("backend.llm.client.generate", "Лимит файла?", BrokenPipeError()),
        ]:
            with patch("backend.llm.client.generate", fake_model), patch(target, side_effect=error):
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
        with patch.dict(C, tools=1), patch("backend.llm.client.generate", fake_model):
            app = Instance()
            try:
                r = client(app.url, "alice", msg("Вход сейчас работает?"))
                self.assertEqual(r["error"], "OverflowError")
                self.assertNotIn("ttft", r)
                self.assertEqual(len(r["tools"]), 1)
            finally:
                app.stop()
