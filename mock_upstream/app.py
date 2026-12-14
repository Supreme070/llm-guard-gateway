"""A stand-in for a real model server, so the gateway and evals run with no GPU or API key.

It answers with exactly what it received, which lets the evals check that personal data
never reached the model."""
import time

from fastapi import FastAPI, Request

app = FastAPI(title="mock-upstream")


@app.post("/v1/chat/completions")
async def chat(req: Request):
    body = await req.json()
    last = next((m["content"] for m in reversed(body.get("messages", [])) if m.get("role") == "user"), "")
    prompt = " ".join(str(m.get("content", "")) for m in body.get("messages", []))
    reply = f"UPSTREAM_SAW: {last}"
    return {
        "id": "mock", "object": "chat.completion", "created": int(time.time()), "model": body.get("model", "mock"),
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": reply}}],
        # Word counts stand in for token counts, so metering can be demonstrated without a real model.
        "usage": {"prompt_tokens": len(prompt.split()), "completion_tokens": len(reply.split()),
                  "total_tokens": len(prompt.split()) + len(reply.split())},
    }
