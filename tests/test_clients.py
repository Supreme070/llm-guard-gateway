import json
import pathlib

import httpx
import pytest

from gateway import app as gw
from gateway.billing import month_totals
from mock_upstream.app import app as mock

CONFIG = json.loads((pathlib.Path(__file__).parent.parent / "examples" / "clients.json").read_text())
DENTAL, ACCOUNTING = "demo-key-northside-dental", "demo-key-harbor-accounting"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(gw, "TRANSPORT", httpx.ASGITransport(app=mock))
    monkeypatch.setattr(gw, "UPSTREAM_URL", "http://mock/v1")
    monkeypatch.setattr(gw, "AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr(gw, "CONFIG", CONFIG)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=gw.app), base_url="http://gw")


def ask(model, text):
    return {"model": model, "messages": [{"role": "user", "content": text}]}


def auth(key):
    return {"Authorization": f"Bearer {key}"}


@pytest.mark.anyio
async def test_unknown_key_and_disallowed_model(client):
    async with client:
        assert (await client.post("/v1/chat/completions", json=ask("small-model", "hi"), headers=auth("nope"))).status_code == 401
        assert (await client.post("/v1/chat/completions", json=ask("large-model", "hi"), headers=auth(DENTAL))).status_code == 403


@pytest.mark.anyio
async def test_usage_is_metered_with_markup(client):
    async with client:
        r = await client.post("/v1/chat/completions", json=ask("small-model", "one two three four"), headers=auth(DENTAL))
    m = r.json()["gateway"]["metered"]
    assert m["tokens_in"] == 4 and m["tokens_out"] == 5  # mock: "UPSTREAM_SAW:" + the four words
    assert m["billed_usd"] == pytest.approx(m["cost_usd"] * 1.30, rel=1e-3)
    assert month_totals(gw.AUDIT_LOG)["Northside Dental"]["requests"] == 1


@pytest.mark.anyio
async def test_budget_cap_stops_further_requests(client):
    async with client:
        first = await client.post("/v1/chat/completions", json=ask("large-model", "draft the reminder letter"), headers=auth(ACCOUNTING))
        second = await client.post("/v1/chat/completions", json=ask("large-model", "and another"), headers=auth(ACCOUNTING))
    assert first.status_code == 200
    assert second.status_code == 429


@pytest.fixture
def anyio_backend():
    return "asyncio"
