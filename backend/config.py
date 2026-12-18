import json
from pathlib import Path
from time import monotonic as now

C = json.loads(Path("config.json").read_text())


def remaining(start):
    t = C["deadline"] - (now() - start)
    if t <= 0:
        raise TimeoutError()
    return t
