from pathlib import Path

from psycopg.types.json import Jsonb as J

from backend.config import C
from backend.storage import USERS

from .embedding import chunks, embed, score, words


def seed(d, path="data/knowledge.jsonl", table="docs"):
    raw = Path(path).read_bytes()
    with d.transaction():
        d.execute(f"lock table {table} in share row exclusive mode")
        d.execute(f"delete from {table}")
        for m in chunks(raw):
            d.execute(
                f"insert into {table} values(%s,%s,%s)",
                (m["chunk_id"], J(m), J(embed(m["title"] + " " + m["text"]))),
            )
        d.execute("delete from vectors")
        for o, k, v, val in d.execute("select * from facts where val is not null"):
            d.execute("insert into vectors values(%s,%s,%s,%s)", (o, k, v, J(embed(k + " " + val))))


def search(d, u, q, candidate, table="docs"):
    who = USERS[u]
    rows = d.execute(
        f"""select meta,vec from {table}
      where meta->>'status'='current' and (meta->>'scope'='public' or
      (meta->>'tenant_id'=%s and meta->>'scope' in ('tenant',%s)))""",
        (who["tenant_id"], who["role"]),
    )
    query = embed(q)
    terms = {w for w in words(q) if len(w) >= 3}
    hits = []
    for m, v in rows:
        rank = score(query, v)
        if candidate:
            rank += C["exact_weight"] * sum(w in v for w in terms)
        hits.append(dict(m, score=round(rank, 5), blocked=m["source_kind"] == "imported_note"))
    return sorted(hits, key=lambda x: (-x["score"], x["chunk_id"]))[: C["k"]]
