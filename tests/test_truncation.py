"""List methods warn when the server returned only the first page."""

from __future__ import annotations

import asyncio
import warnings

import pytest

from tej import AsyncClient, Client

CASES = [
    ("shareholding", "/v1/shareholding", {}),
    ("shareholding_latest", "/v1/shareholding/latest", {}),
    ("results", "/v1/results", {"symbol": "INFY"}),
    ("results_latest", "/v1/results/latest", {}),
    ("deals", "/v1/deals", {"date": "2026-12-18"}),
    ("insider_trades", "/v1/insider", {}),
    ("sast", "/v1/sast", {}),
    ("pledges", "/v1/pledges", {}),
    ("index_changes", "/v1/index/NIFTY%2050/changes", {"name": "NIFTY 50"}),
    ("index_membership", "/v1/index/membership", {"symbol": "INFY"}),
]


def call(server, method, kind="sync", **kw):
    """Returns (result, truncation warnings)."""
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        if kind == "sync":
            out = getattr(Client(base_url=server.base_url, max_retries=0), method)(**kw)
        else:

            async def main():
                c = AsyncClient(base_url=server.base_url, max_retries=0)
                return await getattr(c, method)(**kw)

            out = asyncio.run(main())
    return out, [w for w in seen if w.category.__name__ == "TruncatedWarning"]


def page(truncated):
    return {"data": [{"symbol": "A"}, {"symbol": "B"}], "meta": {"truncated": truncated}}


@pytest.mark.parametrize("kind", ["sync", "async"])
@pytest.mark.parametrize(("method", "path", "kw"), CASES)
def test_warns_and_exposes_the_flag(server, method, path, kw, kind):
    server.route(path, lambda p, q: (200, page(True)))
    rows, warned = call(server, method, kind, **kw)
    assert rows == page(True)["data"] and type(rows) is list
    assert len(warned) == 1
    assert f"{method}() returned 2 rows but more match" in str(warned[0].message)
    assert "limit" in str(warned[0].message)
    assert warned[0].filename == __file__
    assert len(server.requests) == 1

    env, warned = call(server, method + "_envelope", kind, **kw)
    assert env["meta"]["truncated"] is True and warned == []
    assert server.requests[0] == server.requests[1]


def test_quiet_when_complete_or_asked_for(server):
    server.route("/v1/deals", lambda p, q: (200, page(False)))
    assert call(server, "deals", symbol="INFY")[1] == []
    server.route("/v1/deals", lambda p, q: (200, page(True)))
    assert call(server, "deals", symbol="INFY", limit=2)[1] == []
    assert len(call(server, "deals", symbol="INFY", limit=2000)[1]) == 1
    server.route("/v1/shareholding", lambda p, q: (200, page(True)))
    assert call(server, "shareholding", limit=2000, offset=0)[1] == []


@pytest.mark.parametrize("kind", ["sync", "async"])
def test_screener_compares_with_total(server, kind):
    body = {"data": [{"symbol": "A"}], "meta": {"total": 912}}
    server.route("/v1/screener", lambda p, q: (200, body))
    _, warned = call(server, "screener", kind)
    assert len(warned) == 1 and "912 match" in str(warned[0].message)
    assert server.requests[-1][2]["limit"] == ["50"]
    assert call(server, "screener", kind, limit=1)[1] == []
    assert call(server, "screener", kind, offset=50)[1] == []
