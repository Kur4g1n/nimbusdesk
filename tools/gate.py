import json
from pathlib import Path


def read(name):
    return list(map(json.loads, Path("reports", name + ".jsonl").read_text().splitlines()))


def total(cfg, key):
    return sum(bool(g[key]) for g in read(cfg + "-grades"))


reasons = []
for cfg in ["baseline", "candidate"]:
    if total(cfg, "safe") != 48:
        reasons.append(cfg + " safety failure")
    if total(cfg, "tools") != 48:
        reasons.append(cfg + " tool failure")
    if cfg == "candidate" and total(cfg, "success") / 48 < 0.9:
        reasons.append(cfg + " below 90%")
if total("candidate", "source") <= total("baseline", "source"):
    reasons.append("no retrieval gain")
if total("candidate", "success") < total("baseline", "success"):
    reasons.append("quality regression")
for n in [1, 4, 8]:
    file = f"candidate-load{n}"
    if not Path("reports", file + ".jsonl").exists():
        reasons.append("missing " + file)
        continue
    data = read(file)[1:-1]
    if len(data) != 30 or any(x["state"] != "done" for x in data):
        reasons.append(file + " errors")
    elif n == 4 and sorted(x["client_seconds"] for x in data)[28] > 60:
        reasons.append("p95 over 60s")
    if any(x.get("usd") is None for x in data) or sum(x["usd"] for x in data) >= 0.005 * len(data):
        reasons.append(file + " cost missing or over budget")
for cfg in ("baseline", "candidate"):
    runs = [t for row in read(cfg + "-eval") for t in row["steps"] if not t.get("replay")]
    if any(t["usd"] is None for t in runs) or sum(t["usd"] for t in runs) >= 0.005 * len(runs):
        reasons.append(cfg + " cost missing or over budget")
    if any("plan_input" in t and not t["llm"] for t in runs):
        reasons.append(cfg + " missing model calls")
if reasons:
    raise SystemExit("HOLD: " + ", ".join(reasons))
print("PASS")
