"""Disclosures, index membership and status, sync and async, against the canned server."""

from __future__ import annotations

import asyncio

import pytest

from tej import AsyncClient, Client

KEY = "tej_live_" + "a" * 32

DEAL = {
    "date": "2026-12-12",
    "symbol": "TCS",
    "isin": "INE467B01029",
    "deal_type": "block",
    "client": "SOME FUND LTD",
    "client_norm": "SOME FUND LTD",
    "side": "BUY",
    "qty": 100000,
    "price": 3200.5,
    "value": 320050000.0,
    "remarks": None,
    "is_prop": False,
}
INSIDER = {
    "broadcast_at": "2026-03-02T18:04:11+05:30",
    "symbol": "TCS",
    "isin": "INE467B01029",
    "person": "A PERSON",
    "category": "Promoter Group",
    "security_type": "Equity Shares",
    "txn_type": "Buy",
    "side": "BUY",
    "mode": "Market Purchase",
    "qty": 500,
    "value": 1600000.0,
    "price": None,
    "pre_qty": 0,
    "pre_pct": 0.0,
    "post_qty": 500,
    "post_pct": 0.0,
    "trade_from": "2026-02-27",
    "trade_to": "2026-02-27",
    "intimated_on": "2026-03-01",
    "exchange": "NSE",
    "filing_id": "f1",
    "record_id": "r1",
    "submission": None,
    "source": "nse",
}
SAST = {
    "broadcast_at": "2026-12-01T10:00:00+05:30",
    "symbol": "TCS",
    "isin": "INE467B01029",
    "acquirer": "X",
    "is_promoter": True,
    "regulation": "29(2)",
    "mode": "Market",
    "side": "SELL",
    "qty": 10,
    "pct": 0.01,
    "post_qty": 90,
    "post_pct": 0.09,
    "trade_from": None,
    "trade_to": None,
    "filing_id": None,
    "source": "reg29",
}
PLEDGE = {
    "broadcast_at": "2026-12-01T10:00:00+05:30",
    "symbol": "TCS",
    "isin": None,
    "promoter": "P",
    "lender": "L",
    "event": "creation",
    "encumbrance_type": "Pledge",
    "qty": 10,
    "pre_pct": 1.0,
    "post_pct": 2.0,
    "event_date": "2026-11-28",
    "filing_id": None,
}
MEMBER = {
    "symbol": "RELIANCE",
    "isin": "INE002A01018",
    "valid_from": "2008-01-01",
    "valid_to": None,
}


def _env(row, **meta):
    return {"data": [row], "meta": {"count": 1, "truncated": False, **meta}}


def _client(server):
    return Client(base_url=server.base_url, api_key=KEY, max_retries=0)


def test_deals(server):
    server.route("/v1/deals", lambda p, q: (200, _env(DEAL)))
    c = _client(server)
    rows = c.deals("tcs")
    assert rows[0]["deal_type"] == "block" and rows[0]["qty"] == 100000
    assert server.requests[-1][1:] == ("/v1/deals", {"symbol": ["TCS"]})
    c.deals(
        from_="2026-12-08",
        to="2026-12-12",
        type_="Block",
        side="BUY",
        client="  Kotak   Mahindra M.F. ",
        exclude_prop=True,
        limit=2000,
    )
    assert server.requests[-1][2] == {
        "from": ["2026-12-08"],
        "to": ["2026-12-12"],
        "type": ["block"],
        "side": ["buy"],
        "client": ["Kotak Mahindra M.F."],
        "exclude_prop": ["true"],
        "limit": ["2000"],
    }
    c.deals(date="2026-12-12", exclude_prop=False)
    assert server.requests[-1][2] == {"date": ["2026-12-12"], "exclude_prop": ["false"]}


def test_deals_validation():
    c = Client(base_url="http://127.0.0.1:9", max_retries=0)
    bad = [
        {},
        {"type_": "bulk"},
        {"symbol": "TCS", "date": "2026-12-12", "from_": "2026-12-01"},
        {"symbol": "TCS", "type_": "odd"},
        {"symbol": "TCS", "side": "hold"},
        {"symbol": "TCS", "client": "a" * 61},
        {"symbol": "TCS", "client": "bad;name"},
        {"symbol": "TCS", "client": "..."},
        {"symbol": "TCS", "limit": 0},
        {"symbol": "TCS", "limit": 2001},
        {"symbol": "TCS", "limit": True},
        {"date": "12/12/2026"},
        {"symbol": "bad sym"},
    ]
    for kw in bad:
        with pytest.raises(ValueError):
            c.deals(**kw)


def test_insider_sast_pledges(server):
    server.route("/v1/insider", lambda p, q: (200, _env(INSIDER)))
    server.route("/v1/sast", lambda p, q: (200, _env(SAST)))
    server.route("/v1/pledges", lambda p, q: (200, _env(PLEDGE)))
    c = _client(server)

    rows = c.insider_trades("TCS", from_="2026-01-01", to="2026-12-31")
    assert rows[0]["category"] == "Promoter Group" and rows[0]["trade_from"] == "2026-02-27"
    assert server.requests[-1][1:] == (
        "/v1/insider",
        {"symbol": ["TCS"], "from": ["2026-01-01"], "to": ["2026-12-31"]},
    )
    c.insider_trades(category=" Promoter ", side="Sell", mode="market", limit=10)
    assert server.requests[-1][2] == {
        "category": ["Promoter"],
        "side": ["sell"],
        "mode": ["market"],
        "limit": ["10"],
    }
    c.insider_trades()
    assert server.requests[-1][1:] == ("/v1/insider", {})

    assert c.sast("tcs", date="2026-12-01")[0]["source"] == "reg29"
    assert server.requests[-1][1:] == ("/v1/sast", {"symbol": ["TCS"], "date": ["2026-12-01"]})
    c.sast()
    assert server.requests[-1][1:] == ("/v1/sast", {})

    assert c.pledges(from_="2026-12-01", limit=5)[0]["event"] == "creation"
    assert server.requests[-1][1:] == ("/v1/pledges", {"from": ["2026-12-01"], "limit": ["5"]})

    with pytest.raises(ValueError):
        c.insider_trades(category="x" * 61)
    with pytest.raises(ValueError):
        c.insider_trades(mode="a<b")
    with pytest.raises(ValueError):
        c.insider_trades(side="both")
    with pytest.raises(ValueError):
        c.sast(date="2026-12-01", to="2026-12-02")
    with pytest.raises(ValueError):
        c.pledges(limit=2001)


def test_indices_and_members(server):
    summary = {
        "index": "NIFTY 50",
        "slug": "nifty-50",
        "size": 50,
        "history_from": "2008-01-01",
        "validation_captures": 10,
        "validation_matched": 10,
        "validation_expected": 10,
        "validation_rate": 1.0,
        "note": None,
    }
    server.route("/v1/index", lambda p, q: (200, _env(summary, as_of="2026-12-19")))
    server.route("/v1/index/NIFTY%2050", lambda p, q: (200, _env(MEMBER, index="NIFTY 50")))
    server.route("/v1/index/nifty50", lambda p, q: (200, _env(MEMBER)))
    change = {"date": "2026-09-29", "action": "in", "symbol": "X", "isin": None}
    server.route("/v1/index/BANKNIFTY/changes", lambda p, q: (200, _env(change)))
    c = _client(server)

    assert c.indices()[0]["slug"] == "nifty-50"
    assert server.requests[-1][1:] == ("/v1/index", {})

    rows = c.index_members(" NIFTY  50 ")
    assert rows[0]["valid_to"] is None
    assert server.requests[-1][1:] == ("/v1/index/NIFTY%2050", {})
    c.index_members("nifty50", date="2015-06-30")
    assert server.requests[-1][1:] == ("/v1/index/nifty50", {"date": ["2015-06-30"]})

    assert c.index_changes("BANKNIFTY")[0]["action"] == "in"
    assert server.requests[-1][1:] == ("/v1/index/BANKNIFTY/changes", {})
    c.index_changes("BANKNIFTY", from_="2020-01-01", to="2026-12-31", limit=100)
    assert server.requests[-1][2] == {
        "from": ["2020-01-01"],
        "to": ["2026-12-31"],
        "limit": ["100"],
    }

    with pytest.raises(ValueError):
        c.index_members("  ")
    with pytest.raises(ValueError):
        c.index_members("x" * 61)
    with pytest.raises(ValueError):
        c.index_members("NIFTY 50", date="today")
    with pytest.raises(ValueError):
        c.index_changes("NIFTY 50", limit=0)


def test_index_membership(server):
    span = {"index": "NIFTY 50", **MEMBER}
    server.route("/v1/index/membership", lambda p, q: (200, _env(span)))
    c = _client(server)
    rows = c.index_membership("reliance")
    assert rows[0]["index"] == "NIFTY 50"
    assert server.requests[-1][1:] == ("/v1/index/membership", {"symbol": ["RELIANCE"]})
    c.index_membership(isin=" ine002a01018 ", limit=50)
    assert server.requests[-1][2] == {"isin": ["INE002A01018"], "limit": ["50"]}
    for kw in ({}, {"symbol": "TCS", "isin": "INE467B01029"}, {"isin": "INE002A0101"}):
        with pytest.raises(ValueError):
            c.index_membership(**kw)


def test_status(server):
    body = {"trading_date": "2026-12-18", "stage": "derived", "run_url": None}
    server.route("/v1/status", lambda p, q: (200, body))
    assert _client(server).status()["trading_date"] == "2026-12-18"
    assert server.requests[-1][1:] == ("/v1/status", {})


def test_async_disclosures_and_index(server):
    server.route("/v1/deals", lambda p, q: (200, _env(DEAL)))
    server.route("/v1/insider", lambda p, q: (200, _env(INSIDER)))
    server.route("/v1/sast", lambda p, q: (200, _env(SAST)))
    server.route("/v1/pledges", lambda p, q: (200, _env(PLEDGE)))
    server.route("/v1/index", lambda p, q: (200, _env({"index": "NIFTY 50"})))
    server.route("/v1/index/NIFTY%2050", lambda p, q: (200, _env(MEMBER)))
    server.route("/v1/index/NIFTY%2050/changes", lambda p, q: (200, _env({"action": "out"})))
    server.route("/v1/index/membership", lambda p, q: (200, _env(MEMBER)))
    server.route("/v1/status", lambda p, q: (200, {"stage": "prices"}))

    async def main():
        async with AsyncClient(base_url=server.base_url, api_key=KEY, max_retries=0) as c:
            return await asyncio.gather(
                c.deals(date="2026-12-12", type_="bulk"),
                c.insider_trades("TCS"),
                c.sast("TCS"),
                c.pledges("TCS"),
                c.indices(),
                c.index_members("NIFTY 50", "2026-01-01"),
                c.index_changes("NIFTY 50", from_="2025-01-01"),
                c.index_membership(symbol="RELIANCE"),
                c.status(),
            )

    res = asyncio.run(main())
    assert res[0][0]["is_prop"] is False
    assert res[1][0]["mode"] == "Market Purchase"
    assert res[2][0]["is_promoter"] is True
    assert res[3][0]["lender"] == "L"
    assert res[4][0]["index"] == "NIFTY 50"
    assert res[5][0]["symbol"] == "RELIANCE"
    assert res[6][0]["action"] == "out"
    assert res[7][0]["isin"] == "INE002A01018"
    assert res[8] == {"stage": "prices"}
    seen = {
        (path, tuple(sorted((k, v[0]) for k, v in q.items()))) for _, path, q in server.requests
    }
    assert ("/v1/deals", (("date", "2026-12-12"), ("type", "bulk"))) in seen
    assert ("/v1/index/NIFTY%2050", (("date", "2026-01-01"),)) in seen
    assert ("/v1/index/NIFTY%2050/changes", (("from", "2025-01-01"),)) in seen

    with pytest.raises(ValueError):
        asyncio.run(AsyncClient().deals())
