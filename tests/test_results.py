"""Quarterly results methods and the 402 error alias."""

from __future__ import annotations

import asyncio
import inspect

import pytest

import tej
from tej import AsyncClient, Client, PlanRequiredError, ProRequiredError, QuarterlyResult

KEY = "tej_live_" + "a" * 32
TEXT = {
    "isin": "INE009A01021",
    "isin_reported": "INE009A01021",
    "symbol": "INFY",
    "company": "Infosys Limited",
    "nature": "consolidated",
    "format": "indas",
    "period_start": "2026-07-01",
    "period_end": "2026-09-30",
    "period_months": 3,
    "is_reporting_period": True,
    "audited": True,
    "broadcast_at": "2026-10-15T16:05:11+05:30",
    "is_revision": False,
    "flags": [],
    "xbrl_url": None,
}
NUMBERS = sorted(set(QuarterlyResult.__annotations__) - set(TEXT))


def _row(**kw):
    return {**TEXT, **dict.fromkeys(NUMBERS), **kw}


def _client(server):
    return Client(base_url=server.base_url, api_key=KEY, max_retries=0)


def test_results_params_and_parsing(server):
    row = _row(profit_after_tax=73640000000.0, basic_eps=17.7, flags=["eps_mismatch"])
    server.route("/v1/results", lambda p, q: (200, {"data": [row], "meta": {"count": 1}}))
    c = _client(server)
    assert c.results(" infy ") == [row]
    assert server.requests[-1][2] == {"symbol": ["INFY"]}
    c.results(
        isin=" ine009a01021 ",
        nature="Consolidated",
        period="ALL",
        from_="2025-01-01",
        to="2026-09-30",
        as_of="2026-10-31",
        revisions=True,
        limit=100,
        offset=200,
    )
    assert server.requests[-1][2] == {
        "isin": ["INE009A01021"],
        "nature": ["consolidated"],
        "period": ["all"],
        "from": ["2025-01-01"],
        "to": ["2026-09-30"],
        "as_of": ["2026-10-31"],
        "revisions": ["true"],
        "limit": ["100"],
        "offset": ["200"],
    }


def test_results_nulls(server):
    server.route("/v1/results", lambda p, q: (200, {"data": [_row()], "meta": {}}))
    row = _client(server).results("INFY")[0]
    assert len(NUMBERS) == 27
    assert all(row[n] is None for n in NUMBERS)
    assert row["flags"] == []


def test_results_number_types_allow_none():
    assert all("None" in str(QuarterlyResult.__annotations__[n]) for n in NUMBERS)


def test_results_envelope_meta(server):
    meta = {
        "count": 1,
        "truncated": False,
        "plan": "retail",
        "history": "last_4",
        "clipped": True,
        "upgrade_url": "https://tejhq.dev/pricing?tier=quant&from=results",
        "hint": "Full history needs Quant.",
    }
    server.route("/v1/results", lambda p, q: (200, {"data": [_row()], "meta": meta}))
    env = _client(server).results_envelope("INFY", period="ytd")
    assert env["meta"] == meta
    assert env["data"][0]["symbol"] == "INFY"
    assert server.requests[-1][2] == {"symbol": ["INFY"], "period": ["ytd"]}


def test_results_latest(server):
    server.route("/v1/results/latest", lambda p, q: (200, {"data": [_row()], "meta": {}}))
    c = _client(server)
    assert c.results_latest()[0]["period_end"] == "2026-09-30"
    assert server.requests[-1][2] == {}
    c.results_latest("infy", nature="standalone", as_of="2026-10-31", limit=10, offset=0)
    assert server.requests[-1][2] == {
        "symbol": ["INFY"],
        "nature": ["standalone"],
        "as_of": ["2026-10-31"],
        "limit": ["10"],
        "offset": ["0"],
    }


def _market(p, q):
    offset = int(q.get("offset", ["0"])[0])
    symbols = ["AAA", "BBB", "CCC"][offset : offset + 2]
    return 200, {
        "data": [_row(symbol=s) for s in symbols],
        "meta": {"truncated": offset == 0, "clipped": True, "hint": "Older periods need Quant."},
    }


def test_results_latest_envelope_pages(server):
    server.route("/v1/results/latest", _market)
    c = _client(server)
    first = c.results_latest_envelope(limit=2)
    assert first["meta"]["truncated"] is True
    assert first["meta"]["clipped"] is True and first["meta"]["hint"]
    second = c.results_latest_envelope(limit=2, offset=len(first["data"]))
    assert second["meta"]["truncated"] is False
    assert [r["symbol"] for r in first["data"] + second["data"]] == ["AAA", "BBB", "CCC"]
    assert server.requests[-1][2] == {"limit": ["2"], "offset": ["2"]}

    async def main():
        async with AsyncClient(base_url=server.base_url, api_key=KEY, max_retries=0) as ac:
            return await ac.results_latest_envelope(limit=2, offset=2)

    assert asyncio.run(main()) == second


@pytest.mark.parametrize(
    "kw",
    [
        {},
        {"symbol": "INFY", "isin": "INE009A01021"},
        {"isin": "INE0"},
        {"symbol": "INFY", "nature": "both"},
        {"symbol": "INFY", "period": "quarter"},
        {"symbol": "INFY", "from_": "2026/01/01"},
        {"symbol": "INFY", "as_of": "yesterday"},
        {"symbol": "INFY", "limit": 2001},
        {"symbol": "INFY", "offset": -1},
    ],
)
def test_results_validation(server, kw):
    with pytest.raises(ValueError):
        _client(server).results(**kw)
    assert server.requests == []


def test_results_latest_validation(server):
    with pytest.raises(ValueError):
        _client(server).results_latest("INFY", isin="INE009A01021")
    with pytest.raises(ValueError):
        _client(server).results_latest(nature="both")
    assert server.requests == []


def test_async_results(server):
    body = {"data": [_row()], "meta": {"history": "full"}}
    server.route("/v1/results", lambda p, q: (200, body))
    server.route("/v1/results/latest", lambda p, q: (200, body))

    async def main():
        async with AsyncClient(base_url=server.base_url, api_key=KEY, max_retries=0) as c:
            rows = await c.results("INFY", revisions=True)
            sent = server.requests[-1][2]
            env = await c.results_envelope(isin="INE009A01021", as_of="2026-10-31")
            return rows, sent, env, await c.results_latest(limit=5)

    rows, sent, env, latest = asyncio.run(main())
    assert rows == latest == body["data"]
    assert sent == {"symbol": ["INFY"], "revisions": ["true"]}
    assert env["meta"]["history"] == "full"
    assert server.requests[-1][2] == {"limit": ["5"]}


@pytest.mark.parametrize(
    "name", ["results", "results_envelope", "results_latest", "results_latest_envelope"]
)
def test_sync_async_signatures_match(name):
    sync, async_ = getattr(Client, name), getattr(AsyncClient, name)
    assert inspect.signature(sync) == inspect.signature(async_)


def test_402_is_plan_required_and_old_name_still_catches(server):
    assert ProRequiredError is PlanRequiredError
    assert {"PlanRequiredError", "ProRequiredError"} <= set(tej.__all__)
    server.route(
        "/v1/results", lambda p, q: (402, {"error": "pro_required", "message": "needs Quant"})
    )
    with pytest.raises(ProRequiredError) as ei:
        _client(server).results("INFY", revisions=True)
    assert type(ei.value).__name__ == "PlanRequiredError"
    assert ei.value.error_code == "pro_required"
    assert ei.value.status_code == 402
