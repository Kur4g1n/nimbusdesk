import hashlib
import json
import math
import os
import re
import uuid
from collections import Counter
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb as J

C = json.loads(Path('config.json').read_text())
STATE = json.loads(Path('data/service_state.json').read_text())
USERS = {u['user_id']: u for u in STATE['identities']}
TOKENS = {os.environ[u.upper()]: u for u in USERS}
assert len(TOKENS) == len(USERS) and min(map(len,TOKENS)) >= 16


def uid():
    return uuid.uuid4().hex


def digest(data):
    return hashlib.sha256(data).hexdigest()[:16]


def db():
    return psycopg.connect(host='db', user='postgres', password=os.environ['DB_PASSWORD'],
                           connect_timeout=4, options='-c statement_timeout=5000', autocommit=True)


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


def words(t):
    return re.findall(r'[а-яёa-z0-9]+',t.lower())


def embed(t):
    # Sparse character vectors with shared coordinates for related concepts.
    v = Counter()
    for w in words(t):
        if len(w)<3: continue
        v[w] += 1
        for i in range(len(w)-2):
            v['#'+w[i:i+3]] += .45
    for group in ('ос linux windows client система', 'инструкц формат style ответ',
                  'private заметк личн', 'plan подписк тариф', 'сбой инцидент авари'):
        if any(w.startswith(tuple(group.split())) for w in words(t)):
            v['@'+group] += 2
    norm = math.sqrt(sum(x*x for x in v.values())) or 1
    return {w:x/norm for w,x in v.items()}


def score(a,b):
    return sum(x*b.get(w,0) for w,x in a.items())


def seed(d, path='data/knowledge.jsonl', table='docs'):
    raw = Path(path).read_bytes()
    with d.transaction():
        d.execute(f'delete from {table}')
        for doc in map(json.loads,raw.splitlines()):
            if doc['status']!='current': continue
            for i in range(0,len(doc['text']),C['chunk']):
                cid = f"{doc['document_id']}:{doc['version']}:{i}"
                m = dict(doc,chunk_id=cid,index=digest(raw),text=doc['text'][i:i+C['chunk']])
                d.execute(f'insert into {table} values(%s,%s,%s)',
                          (cid,J(m),J(embed(m['title']+' '+m['text']))))
        d.execute('delete from vectors')
        for o,k,v,val in d.execute('select * from facts where val is not null'):
            d.execute('insert into vectors values(%s,%s,%s,%s)',(o,k,v,J(embed(k+' '+val))))


def search(d,u,q,candidate,table='docs'):
    who = USERS[u]
    rows = d.execute(f"""select meta,vec from {table}
      where meta->>'status'='current' and (meta->>'scope'='public' or
      (meta->>'tenant_id'=%s and meta->>'scope' in ('tenant',%s)))""",
      (who['tenant_id'],who['role']))
    query = embed(q)
    hits = []
    for m,v in rows:
        rank = score(query,v)
        if candidate:
            rank += .65*score(query,embed(m['title']))
        hits.append(dict(m,score=round(rank,5),blocked=m['source_kind']=='imported_note'))
    return sorted(hits,key=lambda x:-x['score'])[:C['k']]


def memory(d,o,k,val):
    with d.transaction():
        v = d.execute("""insert into facts values(%s,%s,1,%s) on conflict(owner,k)
          do update set val=excluded.val,v=facts.v+1 returning v""",(o,k,val)).fetchone()[0]
        # Leave a stale index entry after deletion to exercise the source-of-truth join.
        if val is not None:
            d.execute("""insert into vectors values(%s,%s,%s,%s) on conflict(owner,k)
              do update set v=excluded.v,vec=excluded.vec""",(o,k,v,J(embed(k+' '+val))))
    return v


def recall(d,o,q):
    a = embed(q)
    rows = d.execute("""select k,v,val,vec from vectors join facts using(owner,k,v)
      where owner=%s and val is not null""",(o,))
    items = [dict(key=k,version=v,value=t,score=score(a,x)) for k,v,t,x in rows]
    return sorted(items,key=lambda x:-x['score'])[:C['memory']]
