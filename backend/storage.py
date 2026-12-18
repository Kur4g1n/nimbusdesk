import hashlib
import json
import os
import uuid
from pathlib import Path

import psycopg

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
        d.execute(
            """
        create table if not exists docs(id text primary key, meta jsonb, vec jsonb);
        create table if not exists facts(owner text, k text, v int, val text, primary key(owner,k));
        create table if not exists vectors(owner text,k text,v int,vec jsonb,primary key(owner,k));
        create table if not exists requests(owner text,k text,id text unique,s text,body jsonb,
          state text,trace jsonb,ts timestamptz default now(),primary key(owner,k));
        create table if not exists proposals(owner text,s text,id text,body jsonb,primary key(owner,s));
        create table if not exists tickets(space text,id text,body jsonb,primary key(space,id));
        """
        )
