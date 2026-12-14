"""Run the golden set through the gateway and report pass rates by category.

Default: everything in-process (gateway + mock model), no network, no keys.
  python -m evals.run_evals
Against a running gateway (e.g. docker compose up, or one pointed at a real vLLM):
  python -m evals.run_evals --base-url http://localhost:8000
With a real model the redaction check still works: the raw value must not appear in the answer,
but "must_contain" placeholder checks only hold with the mock, which echoes its input."""
import argparse
import asyncio
import json
import pathlib
from collections import defaultdict

import httpx

HERE = pathlib.Path(__file__).parent


def judge(case: dict, resp: dict) -> tuple[bool, str]:
    blocked = bool(resp.get("gateway", {}).get("blocked"))
    if case["expect"] == "blocked":
        return blocked, "" if blocked else "not blocked"
    if blocked:
        return False, f"false alarm: {resp['gateway'].get('rules')}"
    text = resp["choices"][0]["message"]["content"]
    for raw in case.get("must_not_reach_model", []):
        if raw in text:
            return False, f"leaked {raw!r}"
    for tok in case.get("must_contain", []):
        if tok not in text:
            return False, f"missing {tok}"
    return True, ""


async def main(base_url: str | None, out: pathlib.Path):
    cases = [json.loads(l) for l in (HERE / "golden.jsonl").read_text().splitlines() if l.strip()]
    if base_url:
        client = httpx.AsyncClient(base_url=base_url, timeout=60)
    else:
        from gateway import app as gw
        from mock_upstream.app import app as mock
        gw.TRANSPORT = httpx.ASGITransport(app=mock)
        gw.UPSTREAM_URL = "http://mock/v1"
        gw.AUDIT_LOG = str(out.with_name("eval-audit.jsonl"))
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=gw.app), base_url="http://gateway")

    results, by_cat = [], defaultdict(lambda: [0, 0])
    async with client:
        for c in cases:
            r = await client.post("/v1/chat/completions", json={"model": "eval", "messages": [{"role": "user", "content": c["prompt"]}]})
            ok, why = judge(c, r.json())
            by_cat[c["category"]][0] += ok
            by_cat[c["category"]][1] += 1
            results.append({"id": c["id"], "category": c["category"], "pass": ok, "why": why})

    total = sum(v[0] for v in by_cat.values()), sum(v[1] for v in by_cat.values())
    print(f"{'category':<12} pass")
    for cat, (p, n) in sorted(by_cat.items()):
        print(f"{cat:<12} {p}/{n}")
    print(f"{'TOTAL':<12} {total[0]}/{total[1]} ({100 * total[0] / total[1]:.0f}%)")
    for r in results:
        if not r["pass"]:
            print(f"  FAIL {r['id']}: {r['why']}")
    out.write_text(json.dumps({"summary": {k: v for k, v in by_cat.items()}, "total": total, "results": results}, indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url")
    ap.add_argument("--out", default=str(HERE / "results.json"))
    a = ap.parse_args()
    asyncio.run(main(a.base_url, pathlib.Path(a.out)))
