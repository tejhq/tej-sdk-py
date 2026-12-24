"""Bulk download methods against the canned server."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from tej import AsyncClient, Client, PlanRequiredError

KEY = "tej_live_" + "a" * 32
PAYLOAD = b"PAR1" + b"x" * 300_000 + b"PAR1"


@pytest.fixture
def files():
    seen: list[dict[str, str]] = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def do_GET(self):  # noqa: N802
            seen.append(dict(self.headers))
            if self.path.startswith("/dl/gone"):
                body = json.dumps({"error": "link_expired", "message": "expired"}).encode()
                self.send_response(403)
            else:
                body = PAYLOAD
                self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    httpd = HTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", seen
    httpd.shutdown()
    httpd.server_close()


def link_body(url: str, dataset: str = "prices_adjusted", file: str = "nse_2025.parquet"):
    return {
        "data": {
            "url": url,
            "expires_at": "2026-12-18T10:15:00Z",
            "bytes": len(PAYLOAD),
            "updated_at": "2026-12-17T20:28:55Z",
            "format": "parquet",
        },
        "meta": {
            "dataset": dataset,
            "exchange": "nse",
            "year": 2025,
            "file": file,
            "note": "n",
            "terms": "t",
        },
    }


def test_bulk_datasets(server):
    server.route(
        "/v1/bulk",
        lambda p, q: (200, {"data": [{"name": "prices", "exchanges": ["bse", "nse"]}], "meta": {}}),
    )
    c = Client(base_url=server.base_url, api_key=KEY, max_retries=0)
    assert c.bulk_datasets()[0]["name"] == "prices"


def test_bulk_link_query_and_shape(server):
    server.route("/v1/bulk/prices_adjusted", lambda p, q: (200, link_body("https://x/dl")))
    c = Client(base_url=server.base_url, api_key=KEY, max_retries=0)
    link = c.bulk_link("PRICES_ADJUSTED", exchange="NSE", year=2025)
    assert server.requests[-1][2] == {"exchange": ["nse"], "year": ["2025"]}
    assert (
        link["url"] == "https://x/dl"
        and link["file"] == "nse_2025.parquet"
        and link["year"] == 2025
    )
    assert "note" not in link and "terms" not in link
    with pytest.raises(ValueError):
        c.bulk_link("prices", year="2025")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        c.bulk_link("../x")


def test_download_streams_without_key(server, files, tmp_path):
    base, seen = files
    server.route(
        "/v1/bulk/prices_adjusted", lambda p, q: (200, link_body(base + "/dl/pub/a.parquet"))
    )
    server.route(
        "/v1/bulk/deals",
        lambda p, q: (200, link_body(base + "/dl/priv/d.parquet", "deals", "deals_2026.parquet")),
    )
    c = Client(base_url=server.base_url, api_key=KEY, max_retries=0)

    p = c.download("prices_adjusted", tmp_path, year=2025)
    assert p == tmp_path / "prices_adjusted_nse_2025.parquet"
    assert p.read_bytes() == PAYLOAD
    assert "Authorization" not in seen[-1]
    assert not list(tmp_path.glob("*.part"))

    assert c.download("deals", tmp_path, year=2026).name == "deals_2026.parquet"
    assert c.download("deals", tmp_path / "x.parquet", year=2026).name == "x.parquet"

    async def main():
        async with AsyncClient(base_url=server.base_url, api_key=KEY, max_retries=0) as ac:
            return await ac.download("prices_adjusted", str(tmp_path / "sub") + "/", year=2025)

    assert asyncio.run(main()).read_bytes() == PAYLOAD


def test_download_expired_link_leaves_nothing(server, files, tmp_path):
    base, _ = files
    server.route("/v1/bulk/prices", lambda p, q: (200, link_body(base + "/dl/gone", "prices")))
    c = Client(base_url=server.base_url, api_key=KEY, max_retries=0)
    with pytest.raises(Exception) as ei:
        c.download("prices", tmp_path, year=2025)
    assert "expired" in str(ei.value)
    assert list(tmp_path.iterdir()) == []


def test_bulk_on_free_key_raises_plan_required(server):
    server.route(
        "/v1/bulk/prices", lambda p, q: (402, {"error": "pro_required", "message": "retail"})
    )
    c = Client(base_url=server.base_url, api_key=KEY, max_retries=0)
    with pytest.raises(PlanRequiredError):
        c.download("prices", year=2025)
