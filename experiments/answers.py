import hashlib
import json
import re


def fingerprint(data):
    answers = []
    for r in data:
        for t in r["steps"]:
            answer = re.sub(r"Черновик [0-9a-f]{32}", "Черновик ID", t["answer"])
            answer = re.sub(r"Обращение T[A-F0-9]{12}", "Обращение ID", answer)
            answers.append([r["case"], r["attempt"], t["config"], answer])
    return hashlib.sha256(json.dumps(answers, ensure_ascii=False).encode()).hexdigest()
