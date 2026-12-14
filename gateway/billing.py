"""Monthly usage per client, read from the audit log: what each client used and what to bill them.

  python -m gateway.billing --log audit.jsonl --month 2026-12"""
import argparse
import json
import time
from collections import defaultdict

FIELDS = ("tokens_in", "tokens_out", "cost_usd", "billed_usd")


def month_totals(path: str, month: str | None = None) -> dict:
    """Totals per client for one calendar month (UTC). Scans the whole log: fine for a demo, use a database at volume."""
    month = month or time.strftime("%Y-%m", time.gmtime())
    totals = defaultdict(lambda: {"requests": 0, "blocked": 0, **{k: 0 for k in FIELDS}})
    try:
        f = open(path)
    except FileNotFoundError:
        return {}
    with f:
        for line in f:
            e = json.loads(line)
            if "client" not in e or time.strftime("%Y-%m", time.gmtime(e["ts"])) != month:
                continue
            t = totals[e["client"]]
            t["requests"] += 1
            t["blocked"] += bool(e.get("blocked"))
            for k in FIELDS:
                t[k] += e.get(k, 0)
    return dict(totals)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default="audit.jsonl")
    ap.add_argument("--month")
    a = ap.parse_args()
    print(f"{'client':<24}{'requests':>9}{'blocked':>8}{'tokens in':>11}{'tokens out':>11}{'cost $':>10}{'billed $':>10}")
    for name, t in sorted(month_totals(a.log, a.month).items()):
        print(f"{name:<24}{t['requests']:>9}{t['blocked']:>8}{t['tokens_in']:>11}{t['tokens_out']:>11}"
              f"{t['cost_usd']:>10.4f}{t['billed_usd']:>10.4f}")
