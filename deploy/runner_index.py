"""Build on an ephemeral runner. Persist only the next cache over SSH."""

import hashlib
import json
import sys
from pathlib import Path

from backend.rag.embedding import chunks, embed
from backend.rag.index import CORPUS, ENCODER, pack, verify


def build(raw, cache):
    vectors, fresh = {}, {}
    for m in chunks(raw):
        text = m["title"] + " " + m["text"]
        key = hashlib.sha256((ENCODER + "\0" + text).encode()).hexdigest()
        if key not in fresh:
            fresh[key] = cache[key] if key in cache else embed(text)
        vectors[m["chunk_id"]] = fresh[key]
    blob = pack(raw, vectors)
    digest = hashlib.sha256(blob).hexdigest()
    verify(blob, digest, raw)
    return blob, fresh, digest


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    old = folder / "cache.json"
    cache = json.loads(old.read_bytes()) if old.exists() and old.stat().st_size else {}
    blob, fresh, digest = build(CORPUS.read_bytes(), cache)
    (folder / "knowledge.ragidx").write_bytes(blob)
    old.write_text(json.dumps(fresh, ensure_ascii=False))
    print("Computed fragments:", len(fresh.keys() - cache.keys()), file=sys.stderr)
    print(digest)
