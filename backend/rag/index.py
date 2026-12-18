"""Local administrative CLI. Only the document vectors cross the transfer boundary."""

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

from backend.config import C
from backend.rag.embedding import ENCODER, chunks, embed

CORPUS = Path("data/knowledge.jsonl")
MAX_BYTES = 64 * 1024 * 1024


def manifest(raw):
    return dict(
        format="nimbus-docs-v1",
        encoder=ENCODER,
        chunk=C["chunk"],
        corpus_sha256=hashlib.sha256(raw).hexdigest(),
    )


def pack(raw, vectors):
    blob = json.dumps(
        dict(manifest(raw), vectors=vectors),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    if len(blob) > MAX_BYTES:
        raise ValueError("index exceeds 64 MiB")
    return blob


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def verify(blob, expected, raw):
    if len(blob) > MAX_BYTES or hashlib.sha256(blob).hexdigest() != expected:
        raise ValueError("index too large or SHA-256 mismatch")
    data = json.loads(blob, object_pairs_hook=unique)
    if not isinstance(data, dict):
        raise ValueError("invalid index")
    vectors = data.pop("vectors", None)
    if data != manifest(raw) or not isinstance(vectors, dict):
        raise ValueError("incompatible corpus, encoder or index format")
    docs = list(chunks(raw))
    if not docs or len(docs) != len(vectors) or set(vectors) != {m["chunk_id"] for m in docs}:
        raise ValueError("incomplete or unexpected chunk set")
    for vec in vectors.values():
        if not isinstance(vec, dict) or not vec:
            raise ValueError("missing vector")
        if any(not k or type(v) not in (int, float) or not 0 < v <= 1 for k, v in vec.items()):
            raise ValueError("invalid vector component")
        if not math.isclose(math.fsum(v * v for v in vec.values()), 1, abs_tol=1e-8):
            raise ValueError("invalid vector norm")
    return [(m["chunk_id"], m, vectors[m["chunk_id"]]) for m in docs]


def export(d, raw):
    records = d.execute("select id, meta, vec from docs").fetchall()
    if {k: m for k, m, _ in records} != {m["chunk_id"]: m for m in chunks(raw)}:
        raise ValueError("database and local corpus differ")
    return pack(raw, {k: v for k, _, v in records})


def replace(d, records):
    from psycopg.types.json import Jsonb as J

    with d.transaction():
        d.execute("lock table docs in share row exclusive mode")
        d.execute("delete from docs")
        with d.cursor() as cur:
            cur.executemany(
                "insert into docs(id,meta,vec) values(%s,%s,%s)",
                [(k, J(m), J(v)) for k, m, v in records],
            )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["build", "export", "verify", "import"])
    p.add_argument("--sha256")
    args = p.parse_args()
    raw = CORPUS.read_bytes()
    if args.action in ("build", "export"):
        if args.action == "export":
            from backend.storage import db

            with db() as d:
                blob = export(d, raw)
        else:
            blob = pack(
                raw, {m["chunk_id"]: embed(m["title"] + " " + m["text"]) for m in chunks(raw)}
            )
        checksum = hashlib.sha256(blob).hexdigest()
        verify(blob, checksum, raw)
        sys.stdout.buffer.write(blob)
        print("INDEX_SHA256=" + checksum, file=sys.stderr)
        return
    if not args.sha256:
        p.error("provide trusted --sha256")
    records = verify(sys.stdin.buffer.read(MAX_BYTES + 1), args.sha256, raw)
    if args.action == "import":
        from backend.storage import db, init

        init()
        with db() as d:
            replace(d, records)
    print(args.action, len(records), "chunks", args.sha256)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RecursionError) as exc:
        raise SystemExit(f"Index rejected: {exc}")
