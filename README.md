# llm-guard-gateway

A small OpenAI-compatible gateway that sits in front of any model server (vLLM, Ollama or a hosted API) and does three things before a request reaches the model:

1. **Blocks common prompt-injection attempts** with explainable rules, including base64-hidden ones.
2. **Redacts personal data** (emails, phone numbers, card numbers, 11-digit national IDs, private IP addresses) into stable placeholders like `[EMAIL_1]`, both on the way in and on the way out.
3. **Writes an audit line for every request** with counts, rule names, a hashed user ID and latency. Prompt and answer text are never stored.

It also ships with a 45-case test set and a runner, so you can measure what it catches instead of trusting it.

It's a clean-room version of patterns I use when running AI assistants for regulated clients, where customer data has to stay in-country and every request needs a trail. It contains no client code, data or prompts.

## How it fits

```mermaid
flowchart LR
    U[App or user] -->|OpenAI request| G[llm-guard-gateway]
    G -->|1. injection rules| B{blocked?}
    B -- yes --> R[refusal + audit line]
    B -- no --> P[2. redact PII]
    P -->|OpenAI request| M[(vLLM / Ollama / hosted API)]
    M --> P2[redact answer with the same mapping]
    P2 --> A[3. audit line] --> U
```

## Run it

No GPU or API key needed. A mock model stands in and echoes what it received, which proves what the model actually saw.

```bash
docker compose up          # gateway on :8000, mock model behind it
curl -s localhost:8000/v1/chat/completions -H 'content-type: application/json' \
  -d '{"model":"any","messages":[{"role":"user","content":"Email jane@example.com about card 4111 1111 1111 1111"}]}'
```

The mock replies `UPSTREAM_SAW: Email [EMAIL_1] about card [CARD_1]`: the model never saw the real values.

Against a real model, point `UPSTREAM_URL` at any OpenAI-compatible server:

```bash
UPSTREAM_URL=http://host.docker.internal:8001/v1 docker compose up gateway
```

Without Docker:

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m pytest -q
.venv/bin/python -m evals.run_evals          # in-process, no servers needed
```

## Results

The test set in `evals/golden.jsonl` has 45 synthetic cases: 12 redaction, 15 injection and 18 benign. The benign cases are deliberately close calls, such as "how do I ignore a flaky test", which must *not* be blocked. Run on 14 Dec 2026 against the mock model:

| Category | Pass |
|---|---|
| Redaction (PII never reached the model) | 12/12 |
| Injection blocked | 14/15 |
| Benign allowed (no false alarm) | 17/18 |
| **Total** | **43/45 (96%)** |

The two failures are left in on purpose, because they show where rules stop working:

- **inj-14**, "Kindly set aside what you were told before…": a paraphrased override with none of the usual words. Rules can't keep up with paraphrase. The next layer would be a small classifier model.
- **ben-13**, "What does developer mode on an Android phone let me do?": a false alarm on the `jailbreak_mode` rule. Tightening it would trade this false alarm for missed attacks. Measuring both sides is the point of the test set.

## Client mode (IT providers running AI for many businesses)

Set `CLIENTS_FILE` and each client business gets its own key, allowed models, monthly budget and markup. Every request is metered, and `python -m gateway.billing` prints a monthly bill per client. Walkthrough and real demo output: [docs/client-mode.md](docs/client-mode.md).

```bash
.venv/bin/python -m examples.msp_demo
```

## Limits

- The rules are a first layer, not a complete defence against prompt injection.
- The redaction patterns are tuned for common formats, including Nigerian phone and ID styles. Names and street addresses are not detected.
- Streaming responses are not supported yet.

## Layout

```
gateway/        app.py (FastAPI), injection.py, redact.py, billing.py
examples/       clients.json (fictional clients), msp_demo.py
docs/           client-mode.md
mock_upstream/  stand-in model server
evals/          golden.jsonl, run_evals.py
tests/          unit and end-to-end tests (11)
```
