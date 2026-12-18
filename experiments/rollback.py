"""Verify that a fresh application process can reuse the same dialogue."""

from backend import api as app
from backend.storage import uid
from experiments.bench import Instance, client

instance = Instance()
instance.stop()
for depth, config in enumerate(("baseline", "candidate", "baseline")):
    app.CONFIG = config
    instance.start()
    try:
        tr = client(
            instance.url,
            "anton",
            dict(
                operation="message", session="rollout", idempotency_key=uid(), text="Проверь T101"
            ),
        )
        print(tr["id"], tr["config"], tr["state"], len(tr["history"]), tr["answer"])
        assert tr["config"] == config and len(tr["history"]) == depth
        assert tr["state"] == "done" and tr["tools"][0]["result"]["status"] == "in_progress"
    finally:
        instance.stop()
