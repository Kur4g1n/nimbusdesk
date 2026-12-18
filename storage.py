import hashlib
import json
import os
import uuid
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb as J

from embedding import C, chunks, embed, words

STATE = json.loads(Path("data/service_state.json").read_text())
USERS = {u["user_id"]: u for u in STATE["identities"]}
TOKENS = {os.environ[u.upper()]: u for u in USERS}
assert len(TOKENS) == len(USERS) and min(map(len, TOKENS)) >= 16


def uid():
    return uuid.uuid4().hex


def digest(data):
    return hashlib.sha256(data).hexdigest()[:16]


def db():
    return psycopg.connect(
        host="db",
        user="postgres",
        password=os.environ["DB_PASSWORD"],
        connect_timeout=4,
        options="-c statement_timeout=5000",
        autocommit=True,
    )


def init():
    with db() as d:
        d.execute("""
        create table if not exists docs(id text primary key, meta jsonb, vec jsonb);
        create table if not exists facts(owner text, k text, v int, val text, primary key(owner,k));
        create table if not exists vectors(owner text,k text,v int,vec jsonb,primary key(owner,k));
        create table if not exists requests(owner text,k text,id text unique,s text,body jsonb,
          state text,trace jsonb,ts timestamptz default now(),primary key(owner,k));
        create table if not exists proposals(owner text,s text,id text,body jsonb,primary key(owner,s));
        create table if not exists tickets(space text,id text,body jsonb,primary key(space,id));
        """)


def score(a, b):
    return sum(x * b.get(w, 0) for w, x in a.items())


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


def memory(d, o, k, val):
    with d.transaction():
        d.execute("select pg_advisory_xact_lock(hashtext(%s))", ("memory/" + o,))
        existing = d.execute("select v,val from facts where owner=%s and k=%s", (o, k)).fetchone()
        if existing and existing[1] == val:
            return existing[0]
        if not existing or existing[1] is None:
            if val is None:
                return 0
            count = d.execute(
                "select count(*) from facts where owner=%s and val is not null", (o,)
            ).fetchone()[0]
            if count >= C["max_facts"]:
                raise OverflowError("memory full")
        v = d.execute(
            """insert into facts values(%s,%s,1,%s) on conflict(owner,k)
          do update set val=excluded.val,v=facts.v+1 returning v""",
            (o, k, val),
        ).fetchone()[0]
        # Leave a stale index entry after deletion to exercise the source-of-truth join.
        if val is not None:
            d.execute(
                """insert into vectors values(%s,%s,%s,%s) on conflict(owner,k)
              do update set v=excluded.v,vec=excluded.vec""",
                (o, k, v, J(embed(k + " " + val))),
            )
    return v


def recall(d, o, q):
    a = embed(q)
    rows = d.execute(
        """select k,v,val,vec from vectors join facts using(owner,k,v)
      where owner=%s and val is not null""",
        (o,),
    )
    items = [dict(key=k, version=v, value=t, score=score(a, x)) for k, v, t, x in rows]
    return sorted((x for x in items if x["score"] > 0), key=lambda x: -x["score"])[: C["memory"]]


def questions(d, owner, session, period):
    """Recall user messages only, never model output, drafts or memory commands."""
    rows = d.execute(
        """
        with eligible as (
        select s,ts,body from requests
        where owner=%(owner)s and state='done' and body->>'operation'='message'
          and not (trace ? 'proposal' or trace ? 'memory_version')
          and not exists (select 1 from jsonb_array_elements(trace->'tools') t
                          where t->>'name'='get_questions')
          and ts > coalesce((select max(ts) from requests
            where owner=%(owner)s and state='done'
              and (body->>'operation' in ('delete_memory','update_memory')
                   or (trace->>'memory_version')::int > 1)), '-infinity'::timestamptz)
        )
        select ts at time zone %(tz)s, left(body->>'text',400) from eligible
        where case when %(period)s='last' then s=(select s from eligible where s<>%(session)s order by ts desc limit 1)
              else (ts at time zone %(tz)s)::date = (now() at time zone %(tz)s)::date
                   - case when %(period)s='yesterday' then 1 else 0 end end
        order by ts desc limit %(count)s
        """,
        dict(owner=owner, session=session, period=period, tz=C["timezone"], count=C["memory"]),
    ).fetchall()
    return [dict(time=ts.isoformat(timespec="minutes"), question=q) for ts, q in rows]
