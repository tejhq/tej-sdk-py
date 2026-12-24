"""Downloads that are cut short must never look complete."""

from __future__ import annotations

import asyncio
import gzip
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from tej import AsyncClient, Client, NetworkError, TejError, _http

PAYLOAD = b"PAR1" + b"x" * 5000 + b"PAR1"
GOOD = b"previous good file"


class Files:
    """Plays one scripted reply per file request and repeats the last."""

    def __init__(self) -> None:
        self.script: list[str] = []
        self.gets: list[str] = []
        self.links = 0
        self.link_bytes: int | None = len(PAYLOAD)
        self.base = ""


@pytest.fixture
def files():
    state = Files()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def reply(self, status, body, **headers):
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k.replace("_", "-"), v)
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True

        def do_GET(self):  # noqa: N802
            if self.path.startswith("/v1/bulk/"):
                state.links += 1
                data = {"url": f"{state.base}/dl/{state.links}"}
                if state.link_bytes is not None:
                    data["bytes"] = state.link_bytes
                body = json.dumps({"data": data, "meta": {"file": "nse_2025.parquet"}}).encode()
                return self.reply(200, body, Content_Length=str(len(body)))
            state.gets.append(self.path)
            kind = state.script.pop(0) if len(state.script) > 1 else state.script[0]
            full = str(len(PAYLOAD))
            if kind == "ok":
                return self.reply(200, PAYLOAD, Content_Length=full)
            if kind == "cut":
                return self.reply(200, PAYLOAD[:1000], Content_Length=full)
            if kind == "cut_no_length":
                return self.reply(200, PAYLOAD[:1000])
            if kind == "cut_chunked":
                part = b"3e8\r\n" + PAYLOAD[:1000] + b"\r\n"
                return self.reply(200, part, Transfer_Encoding="chunked")
            if kind == "gzip":
                z = gzip.compress(PAYLOAD)
                return self.reply(200, z, Content_Length=str(len(z)), Content_Encoding="gzip")
            if kind == "expired":
                body = b'{"error":"link_expired","message":"this download link has expired"}'
                return self.reply(403, body, Content_Length=str(len(body)))
            raise AssertionError(kind)

    H.protocol_version = "HTTP/1.1"
    httpd = HTTPServer(("127.0.0.1", 0), H)
    state.base = f"http://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True).start()
    yield state
    httpd.shutdown()
    httpd.server_close()


@pytest.mark.parametrize("kind", ["cut", "cut_no_length", "cut_chunked"])
def test_cut_download_raises_and_keeps_the_old_file(files, tmp_path, kind):
    files.script = [kind]
    dest = tmp_path / "a.parquet"
    dest.write_bytes(GOOD)
    c = Client(base_url=files.base, max_retries=0)
    with pytest.raises(NetworkError):
        c.download("prices", dest, year=2025)
    assert dest.read_bytes() == GOOD
    assert list(tmp_path.iterdir()) == [dest]


def test_cut_download_async(files, tmp_path):
    files.script = ["cut"]

    async def main():
        async with AsyncClient(base_url=files.base, max_retries=0) as c:
            await c.download("prices", tmp_path / "a.parquet", year=2025)

    with pytest.raises(NetworkError, match="1000 of 5008"):
        asyncio.run(main())
    assert list(tmp_path.iterdir()) == []


def test_cut_download_is_retried(files, tmp_path):
    files.script = ["cut", "ok"]
    p = Client(base_url=files.base, max_retries=1).download("prices", tmp_path, year=2025)
    assert p.read_bytes() == PAYLOAD
    assert files.links == 1
    assert list(tmp_path.iterdir()) == [p]


@pytest.mark.parametrize("kind", ["sync", "async"])
def test_retry_gets_a_new_link_when_the_old_one_expired(files, tmp_path, kind):
    files.script = ["cut", "expired", "ok"]
    if kind == "sync":
        p = Client(base_url=files.base, max_retries=2).download("prices", tmp_path, year=2025)
    else:
        c = AsyncClient(base_url=files.base, max_retries=2)
        p = asyncio.run(c.download("prices", tmp_path, year=2025))
    assert p.read_bytes() == PAYLOAD
    assert files.gets == ["/dl/1", "/dl/1", "/dl/2"]
    assert files.links == 2


def test_encoded_body_is_refused(files, tmp_path):
    files.script = ["gzip"]
    with pytest.raises(TejError, match="gzip"):
        Client(base_url=files.base, max_retries=0).download("prices", tmp_path, year=2025)
    assert list(tmp_path.iterdir()) == []


def test_republished_file_with_a_new_size_is_accepted(files, tmp_path):
    files.script = ["ok"]
    files.link_bytes = 7
    p = Client(base_url=files.base, max_retries=0).download("prices", tmp_path, year=2025)
    assert p.read_bytes() == PAYLOAD


def test_file_errors_are_not_retried(files, tmp_path):
    files.script = ["ok"]
    with pytest.raises(FileNotFoundError):
        _http.download_file(files.base + "/dl/1", str(tmp_path / "no" / "a.parquet"))
    assert len(files.gets) == 1
