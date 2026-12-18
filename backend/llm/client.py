import json
import os
import time
from http.client import HTTPException
from time import monotonic as now
from urllib.error import HTTPError

from backend.config import C, remaining
from backend.transport import post

from . import provider


def generate(prompt, tr, start, emit, phase="answer"):
    mode = os.getenv("PROVIDER", "openai")
    if mode != "openai":
        raise ValueError("provider")
    messages = [
        dict(
            role="system",
            content=C[{"plan": "planner", "memory": "memory_prompt", "answer": "prompt"}[phase]],
        ),
        dict(role="user", content=prompt),
    ]
    policy = os.getenv("ALLOW_PAID", "disabled")
    if policy != "approved":
        raise PermissionError()
    options = {"max_tokens": int(os.getenv("LLM_MAX_TOKENS") or C["max_tokens"])}
    if not 1 <= options["max_tokens"] <= 32768:
        raise ValueError("token budget")
    url, model, token, data = provider.settings(messages, options)
    tr[phase + "_input"] = prompt
    for retry in range(C["attempts"]):
        call = dict(
            phase=phase,
            model=model,
            options=options,
            retry=retry,
            state="error",
            cost=None,
            reason="usage unavailable",
        )
        call["provider"] = mode
        call.update(api=os.getenv("LLM_API", "chat"), stream=data["stream"])
        tr["llm"].append(call)
        tick = now()
        try:
            with post(
                url,
                data,
                token,
                min(C["timeout"], remaining(start)),
                auth=os.getenv("LLM_AUTH", "bearer"),
            ) as response:
                if not data["stream"]:
                    text = provider.decode(json.load(response), call, False)
                    if not text.strip():
                        raise ValueError("empty")
                    call["ttft"] = now() - tick
                    emit(text)
                    call["state"] = "done"
                    return
                for line in response:
                    remaining(start)
                    if not line.startswith(b"data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == b"[DONE]":
                        break
                    item = json.loads(raw)
                    text = provider.decode(item, call, True)
                    if item.get("type") == "response.completed":
                        break
                    if text.strip():
                        call.setdefault("ttft", now() - tick)
                    if text:
                        emit(text)
                else:
                    raise OSError("truncated")
                if "ttft" not in call:
                    raise ValueError("empty")
                call["state"] = "done"
                return
        except (OSError, HTTPException) as e:
            call["error"] = getattr(e, "code", type(e).__name__)
            if isinstance(e, HTTPError) and e.code < 500 and e.code != 429:
                raise
            if tr.get("answer") or "ttft" in call or retry + 1 >= C["attempts"]:
                raise
            time.sleep(0.15)
        finally:
            call["seconds"] = now() - tick
