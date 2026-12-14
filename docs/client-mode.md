# Client mode: one gateway, many client businesses

This is for an IT provider that runs AI for several small businesses and needs to keep each one's data safe, cap spending and bill each client for what it used. Everything below runs with `python -m examples.msp_demo`. The clients are fictional.

## 1. The request, as it arrived

> "Hey, the dental office says the AI thing might be costing too much, and their office manager pasted a patient's phone number into it yesterday. Can you sort it out?"

## 2. What that means, in concrete terms

- **Each client gets its own key.** That way usage, logs and bills are separate, and one client's key can be turned off without touching the others.
- **Each client is limited to the models it pays for.** The dental office uses the small model only.
- **Each client has a monthly budget.** When it's used up, requests stop with a clear error instead of a surprise bill.
- **Usage is metered on every request.** That means tokens in, tokens out, provider cost, and the billed amount after the provider's markup.
- **Personal data is hidden before it reaches any model**, and the log records only that it happened.

## 3. What shipped

- `CLIENTS_FILE` (see `examples/clients.json`) lists each client's key, markup, monthly budget and allowed models. Without it, the gateway runs open as before.
- Requests with an unknown key get `401`. A model the client doesn't have gets `403`. A client over budget gets `429`.
- Each audit line carries the client name, tokens, cost and billed amount, still with no prompt text.
- `python -m gateway.billing --log audit.jsonl --month 2026-12` prints the month's bill per client.
- Tests: `tests/test_clients.py` covers the key, model, metering-with-markup and budget-cap cases.

Output of `python -m examples.msp_demo` on 14 Dec 2026:

```
Northside Dental   small-model  -> ok, model saw: Write a reminder for the patient on [PHONE_1] about Tuesday's cleaning.
Northside Dental   large-model  -> 403 model_not_allowed
Northside Dental   small-model  -> blocked: override
Harbor Accounting  large-model  -> ok, model saw: Draft a polite reminder that the Q4 filing is due.
Harbor Accounting  large-model  -> 429 budget_exceeded

This month's bill (word counts stand in for tokens):
client             requests blocked      cost $    billed $
Harbor Accounting         1       0    0.000215    0.000258
Northside Dental          2       1    0.000024    0.000031
```

The prices in `examples/clients.json` are made-up examples, and the mock model counts words, not tokens.

## 4. The update back to the client

> Hi, both things are sorted.
>
> **Cost:** your office now has its own AI budget of $25 a month. If it's ever reached, the assistant says so and stops, so there's no surprise bill. At the end of each month you'll get a short statement of what it was used for.
>
> **The phone number:** patient phone numbers, emails and card numbers are now hidden before anything reaches the AI service. The assistant still works with them, but the AI provider never sees the real numbers. Yesterday's message went out before this change. If you'd like, I can walk you through what that means for your records.

## Limits

- The budget check reads the audit log. That's fine for a demo, but a real deployment should keep running totals in a database.
- A request that starts just under the budget can go slightly over it.
- Rejected keys and models aren't written to the audit log yet.
