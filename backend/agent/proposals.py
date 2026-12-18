import json
import re

from psycopg.types.json import Jsonb as J

from backend.storage import uid


def confirm(row, proposal, tool):
    if not row or row[0] != proposal:
        raise PermissionError()
    result = tool("create_ticket", dict(row[1], proposal=proposal))
    if not result:
        raise PermissionError()
    return "Обращение " + result["ticket_id"]


def draft(d, o, s, q, row, proposal_args, tr, event):
    proposal = uid()
    edit = re.fullmatch(
        r"(?:измени|замени|исправь)\s+(?:текст|описание|черновик)\s*:\s*(.+)", q, re.I | re.S
    )
    description = edit[1] if edit else q
    body = dict(proposal_args, subject=description[:80], description=description)
    if not edit and row and row[1]["service_id"] == body["service_id"]:
        body = dict(row[1], description=(row[1]["description"] + "\n" + q)[-1200:])
    d.execute(
        """insert into proposals values(%s,%s,%s,%s) on conflict(owner,s)
      do update set id=excluded.id,body=excluded.body""",
        (o, s, proposal, J(body)),
    )
    tr["proposal"] = proposal
    event("proposal", dict(id=proposal, **body))
    return "Черновик " + proposal + " " + json.dumps(body, ensure_ascii=False)
