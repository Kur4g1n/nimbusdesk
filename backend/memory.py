import re
from time import monotonic as now

from psycopg.types.json import Jsonb as J

from backend.config import C
from backend.rag.embedding import embed, score


def save(d, o, k, val):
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


def load_history(d, o, s, q, tr):
    tick = now()
    history = d.execute(
        """select body->>'text',trace->>'answer' from requests
      where owner=%s and s=%s and state='done' and body->>'operation'='message'
      and not (trace ? 'memory_version')
      and ts > coalesce((select max(ts) from requests where owner=%s and state='done'
        and (body->>'operation' in ('remember','update_memory','delete_memory') or trace ? 'memory_version')), '-infinity'::timestamptz)
      order by ts desc limit %s""",
        (o, s, o, C["history"]),
    ).fetchall()
    tr["history"] = [(a[:180], r[:220]) for a, r in reversed(history)]
    tr["history_seconds"] = now() - tick
    tick = now()
    tr["memory"] = recall(d, o, q)
    tr["memory_seconds"] = now() - tick


def active_keys(d, owner):
    return [
        key
        for (key,) in d.execute(
            "select k from facts where owner=%s and val is not null order by k", (owner,)
        )
    ]


def apply_change(d, o, tr, change, keys, emit):
    calls = tr["plan"]
    if not calls or calls[0][0] not in ("remember", "forget"):
        emit("Уточните, какой факт нужно изменить.")
        return
    name, args = calls[0]
    key = args["key"]
    value = None if name == "forget" else change[2].strip()
    if value and change[1].lower() == "обнови":
        replacement = re.fullmatch(re.escape(key) + r"\s+на\s+(.+)", value, re.I | re.S)
        if replacement:
            value = replacement[1]
    if value is None and key not in keys:
        emit("У меня нет такой записи.")
        return
    if value and len(value) > 240:
        emit("Сократите факт до 240 символов.")
        return
    try:
        tr["memory_version"] = save(d, o, key, value)
    except OverflowError:
        emit("Память заполнена. Удалите ненужный факт командой «Забудь…».")
        return
    emit(("Запомнил: " + value) if value else ("Удалил из памяти: " + key))
