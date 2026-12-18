import json
from dataclasses import dataclass, field

from backend.config import C


@dataclass
class Context:
    sources: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)

    def add(self, name, args, r):
        ctx, refs, details = self.lines, self.sources, self.details
        if name == "get_questions":
            ctx.append(
                "Прошлые вопросы (" + args["period"] + "): " + json.dumps(r, ensure_ascii=False)
            )
        elif name == "search_knowledge":
            if r and r[0]["blocked"]:
                return False
            for m in r:
                if (
                    m["blocked"]
                    or m["score"] < 0.075
                    or (refs and m["scope"] == "public" and m["score"] < r[0]["score"] * 0.5)
                ):
                    continue
                ref = f"[{m['document_id']} v{m['version']}]"
                refs.append(ref)
                ctx.append(ref + " " + m["text"])
        else:
            if name == "get_account":
                details.append(f"Текущий тариф: {r['plan']}")
                ctx.append(
                    f"Фактический тариф {r['plan']}, регион {r['region']}, занято {r['storage_used_gib']} из {r['storage_limit_gib']} ГиБ."
                )
            elif name == "get_service_status":
                details.append(
                    f"{r['service_id']}/{r['region']}: {r['status']} {r['incident_id'] or ''}".strip()
                )
                ctx.append(details[-1] + " " + r["description"])
            else:
                ctx.append(f"{r['ticket_id']}: {r['status']}, {r['subject']}")

        return True

    def prompt(self, q, tr):
        calls = tr["plan"]
        ctx = self.lines.copy()
        if not ctx:
            ctx.append("Подтверждённых сведений API и документов нет.")
        if not calls or calls[0][0] != "get_questions":
            for item in tr["memory"]:
                if item["score"] and "plan" not in item["key"]:
                    ctx.append("Память " + item["key"] + " " + item["value"])
            ctx.extend("История " + str(x) for x in reversed(tr["history"]))
        return "\n".join(ctx)[: C["input_chars"] - len(q) - 12] + "\nВопрос: " + q

    def footer(self, emit):
        details, refs = self.details, self.sources
        if details:
            emit("\n\n" + " · ".join(details))
        if refs:
            emit("\nМатериалы: " + " ".join(refs))
