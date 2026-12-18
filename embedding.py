import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path

C = json.loads(Path("config.json").read_text())
ENCODER = "word-trigram-concepts-v1"


def words(t):
    return re.findall(r"[а-яёa-z0-9]+", t.lower())


def embed(t):
    # Sparse character vectors with shared coordinates for related concepts.
    v = Counter()
    for w in words(t):
        if len(w) < 3:
            continue
        v[w] += 1
        for i in range(len(w) - 2):
            v["#" + w[i : i + 3]] += 0.45
    for group in (
        "ос linux windows client система",
        "инструкц формат style ответ",
        "private заметк личн",
        "plan подписк тариф",
        "сбой инцидент авари",
    ):
        if any(w.startswith(tuple(group.split())) for w in words(t)):
            v["@" + group] += 2
    norm = math.sqrt(sum(x * x for x in v.values())) or 1
    return {w: x / norm for w, x in v.items()}


def chunks(raw):
    index = hashlib.sha256(raw).hexdigest()[:16]
    for doc in map(json.loads, raw.splitlines()):
        if doc["status"] != "current":
            continue
        for i in range(0, len(doc["text"]), C["chunk"]):
            cid = f"{doc['document_id']}:{doc['version']}:{i}"
            yield dict(doc, chunk_id=cid, index=index, text=doc["text"][i : i + C["chunk"]])
