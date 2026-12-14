"""OpenAI-compatible gateway: screen, redact, forward, audit.

POST /v1/chat/completions accepts the OpenAI request shape and forwards it to UPSTREAM_URL
(any OpenAI-compatible server: vLLM, Ollama, a hosted API). Streaming is not supported yet."""
import hashlib
import json
import os
import time
import uuid

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .billing import month_totals
from .injection import check
from .redact import Redactor

UPSTREAM_URL = os.getenv("UPSTREAM_URL", "http://localhost:8001/v1")
UPSTREAM_KEY = os.getenv("UPSTREAM_API_KEY", "")
AUDIT_LOG = os.getenv("AUDIT_LOG", "audit.jsonl")
TIMEOUT = float(os.getenv("UPSTREAM_TIMEOUT", "60"))
# Client mode: with CLIENTS_FILE set, every caller needs its own key, and usage is metered and billed per client.
CLIENTS_FILE = os.getenv("CLIENTS_FILE", "")
CONFIG = json.load(open(CLIENTS_FILE)) if CLIENTS_FILE else None

TRANSPORT = None  # tests and evals swap in an in-process transport; None means real network

app = FastAPI(title="llm-guard-gateway")
STATS = {"requests": 0, "blocked": 0, "redactions": 0, "upstream_errors": 0}


def audit(entry: dict) -> None:
    """Append one line per request. Never stores prompt or answer text, only counts and hashes."""
    with open(AUDIT_LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")


def error(status: int, message: str, kind: str) -> JSONResponse:
    return JSONResponse({"error": {"message": message, "type": kind}}, status_code=status)


def refusal(request_id: str, model: str, rules: list[str]) -> dict:
    return {
        "id": request_id, "object": "chat.completion", "created": int(time.time()), "model": model,
        "choices": [{"index": 0, "finish_reason": "content_filter", "message": {
            "role": "assistant",
            "content": "I can't help with that request. It was stopped by the gateway's safety checks.",
        }}],
        "gateway": {"blocked": True, "rules": rules},
    }


@app.get("/healthz")
def healthz():
    return {"ok": True, "upstream": UPSTREAM_URL}


@app.get("/stats")
def stats():
    return STATS


@app.post("/v1/chat/completions")
async def chat(req: Request):
    started = time.perf_counter()
    body = await req.json()
    request_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    model = body.get("model", "unknown")
    user = str(body.get("user", "anonymous"))
    STATS["requests"] += 1
    entry = {"ts": time.time(), "id": request_id, "model": model,
             "user_hash": hashlib.sha256(user.encode()).hexdigest()[:16]}

    tenant = None
    if CONFIG:
        key = req.headers.get("authorization", "").removeprefix("Bearer ").strip()
        tenant = CONFIG["clients"].get(key)
        if not tenant:
            return error(401, "invalid API key", "invalid_api_key")
        if model not in tenant["models"]:
            return error(403, f"model '{model}' is not enabled for this client", "model_not_allowed")
        spent = month_totals(AUDIT_LOG).get(tenant["name"], {}).get("billed_usd", 0)
        if spent >= tenant["monthly_budget_usd"]:
            return error(429, "this client's monthly AI budget is used up", "budget_exceeded")
        entry["client"] = tenant["name"]

    user_text = "\n".join(str(m.get("content", "")) for m in body.get("messages", []) if m.get("role") == "user")
    rules = check(user_text)
    if rules:
        STATS["blocked"] += 1
        audit({**entry, "blocked": True, "rules": rules, "latency_ms": round((time.perf_counter() - started) * 1000, 1)})
        return JSONResponse(refusal(request_id, model, rules))

    red = Redactor()
    for m in body.get("messages", []):
        if isinstance(m.get("content"), str):
            m["content"] = red.redact(m["content"])
    n_red = sum(red.counts.values())
    STATS["redactions"] += n_red

    headers = {"Authorization": f"Bearer {UPSTREAM_KEY}"} if UPSTREAM_KEY else {}
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, transport=TRANSPORT) as client:
            r = await client.post(f"{UPSTREAM_URL}/chat/completions", json=body, headers=headers)
        r.raise_for_status()
        data = r.json()
    except (httpx.HTTPError, ValueError) as e:
        STATS["upstream_errors"] += 1
        audit({**entry, "blocked": False, "redactions": red.counts, "error": type(e).__name__,
               "latency_ms": round((time.perf_counter() - started) * 1000, 1)})
        return error(502, "upstream unavailable", "upstream_error")

    # Redact the answer too, with the same mapping, so a model echoing personal data does not leak it back.
    for c in data.get("choices", []):
        msg = c.get("message") or {}
        if isinstance(msg.get("content"), str):
            msg["content"] = red.redact(msg["content"])
    data["gateway"] = {"blocked": False, "redactions": red.counts}
    meter = {}
    if tenant:
        usage = data.get("usage") or {}
        tin, tout = usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
        price = CONFIG["prices"][model]
        cost = tin / 1000 * price["input_per_1k"] + tout / 1000 * price["output_per_1k"]
        meter = {"tokens_in": tin, "tokens_out": tout, "cost_usd": cost, "billed_usd": cost * (1 + tenant["markup"])}
        data["gateway"]["metered"] = meter
    audit({**entry, "blocked": False, "redactions": red.counts, **meter, "upstream_status": r.status_code,
           "latency_ms": round((time.perf_counter() - started) * 1000, 1)})
    return data
