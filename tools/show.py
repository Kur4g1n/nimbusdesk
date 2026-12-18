import json
import sys

for file in sys.argv[1:]:
    for row in map(json.loads, open(file)):
        t = row["steps"][-1]
        print(
            row["case"],
            row["attempt"],
            round(t["seconds"], 1),
            [
                x["document_id"]
                for s in t["tools"]
                if s["name"] == "search_knowledge"
                for x in s["result"]
            ],
            t.get("error", ""),
            t["answer"].split("Материалы")[0][:235],
        )
