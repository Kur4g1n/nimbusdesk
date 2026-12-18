import json
import tempfile
from pathlib import Path
from urllib.error import HTTPError

from backend.rag.search import search, seed
from backend.storage import db
from tests.support import ServiceCase, msg


class Requests(ServiceCase):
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
