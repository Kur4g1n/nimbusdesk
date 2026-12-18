import hashlib
import json
import unittest
from unittest.mock import patch

import psycopg

from backend.rag import index as idx
from backend.rag.search import search, seed
from backend.storage import db


class IndexTransfer(unittest.TestCase):
    def setUp(self):
        self.d = db()
        self.addCleanup(self.d.close)
        for table in ("docs", "vectors", "facts"):
            self.d.execute(f"create temporary table {table} (like public.{table} including all)")
        seed(self.d)
        self.raw = idx.CORPUS.read_bytes()
        self.blob = idx.export(self.d, self.raw)
        self.sha = hashlib.sha256(self.blob).hexdigest()

    def test_roundtrip(self):
        q = "Внутренняя очередь эскалации Aurora"
        before = [search(self.d, u, q, False) for u in ("alice", "olga", "boris")]
        self.d.execute("delete from docs")
        self.d.execute("insert into facts values('owner','k',1,'private')")
        self.d.execute("insert into vectors values('owner','k',1,'{}')")
        with (
            patch("backend.rag.search.embed", side_effect=AssertionError),
            patch("backend.rag.index.embed", side_effect=AssertionError),
        ):
            for _ in range(2):
                idx.replace(self.d, idx.verify(self.blob, self.sha, self.raw))
        self.assertEqual(before, [search(self.d, u, q, False) for u in ("alice", "olga", "boris")])
        self.assertEqual(self.blob, idx.export(self.d, self.raw))
        self.assertEqual(self.d.execute("select count(*) from vectors").fetchone()[0], 1)
        self.assertEqual(self.d.execute("select val from facts").fetchone()[0], "private")

    def test_corruption(self):
        for blob, raw in [(self.blob + b"!", self.raw), (self.blob, self.raw + b"\n")]:
            with self.assertRaises(ValueError):
                idx.verify(blob, self.sha, raw)
        for change in ("encoder", "missing", "norm", "extra"):
            data = json.loads(self.blob)
            vec = data["vectors"]
            if change == "encoder":
                data["encoder"] = "incompatible"
            if change == "missing":
                vec.popitem()
            if change == "norm":
                vec[next(iter(vec))] = {"x": 0.2}
            if change == "extra":
                data["scope"] = "public"
            blob = json.dumps(data).encode()
            with self.assertRaises(ValueError):
                idx.verify(blob, hashlib.sha256(blob).hexdigest(), self.raw)

    def test_atomic_rollback(self):
        rows = idx.verify(self.blob, self.sha, self.raw)
        with self.assertRaises(psycopg.errors.UniqueViolation):
            idx.replace(self.d, rows + rows[:1])
        self.assertEqual(self.blob, idx.export(self.d, self.raw))
