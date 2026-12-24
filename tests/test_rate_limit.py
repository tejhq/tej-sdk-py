"""429 handling: wait for a rate limit, stop at the daily quota."""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
from email.message import Message

import pytest

from tej import Client, RateLimitError, _http

QUOTA = {
    "error": "quota_exceeded",
    "message": "This free key has used its 1,000 calls for today. It resets at 05:30 IST.",
    "resets_at": "2026-12-25T00:00:00Z",
}
MINUTE = {"error": "rate_limited", "message": "per-minute limit reached"}


@pytest.fixture
def api(monkeypatch):
    """Scripted (status, body, headers) replies; records calls and sleeps."""

    class Api:
        script: list = []
        calls = 0
        sleeps: list = []

        def get(self, **kw):
            return _http.request_json("GET", "http://x/v1", sleep=self.sleeps.append, **kw)[1]

    a = Api()
    a.sleeps = []

    def urlopen(req, timeout=None):
        a.calls += 1
        status, body, headers = a.script.pop(0) if len(a.script) > 1 else a.script[0]
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        msg = Message()
        for k, v in headers.items():
            msg[k] = v
        if status >= 400:
            raise urllib.error.HTTPError(req.full_url, status, "x", msg, io.BytesIO(raw))
        resp = io.BytesIO(raw)
        resp.status, resp.headers = status, msg
        return resp

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return a


def test_waits_for_retry_after(api):
    api.script = [(429, MINUTE, {"Retry-After": "7"}), (200, {"data": []}, {})]
    assert api.get() == {"data": []}
    assert len(api.sleeps) == 1 and 7 <= api.sleeps[0] < 8


def test_cloudflare_text_429_waits_too(api):
    api.script = [
        (429, b"error code: 1015", {"Retry-After": "9"}),
        (200, {"data": []}, {}),
    ]
    api.get()
    assert api.sleeps[0] >= 9


@pytest.mark.parametrize(
    ("body", "headers"),
    [
        (QUOTA, {"Retry-After": "60000", "X-RateLimit-Remaining-Day": "0"}),
        (QUOTA, {"Retry-After": "5"}),
        (b"", {"X-RateLimit-Remaining-Day": "0"}),
    ],
)
def test_daily_quota_raises_at_once(api, body, headers):
    api.script = [(429, body, headers)]
    with pytest.raises(RateLimitError) as ei:
        api.get()
    assert api.calls == 1 and api.sleeps == []
    if body:
        assert QUOTA["message"] in str(ei.value)
        assert ei.value.error_code == "quota_exceeded"


def test_retries_and_total_wait_are_bounded(api):
    api.script = [(429, MINUTE, {"Retry-After": "25"})]
    with pytest.raises(RateLimitError) as ei:
        api.get(max_retries=10)
    assert api.calls == 3
    assert sum(api.sleeps) < 65
    assert ei.value.retry_after == 25

    api.calls, api.sleeps = 0, []
    api.script = [(429, MINUTE, {"Retry-After": "1"})]
    with pytest.raises(RateLimitError):
        api.get(max_retries=3)
    assert api.calls == 4


def test_long_wait_is_not_slept(api):
    api.script = [(429, b"error code: 1015", {"Retry-After": "3600"})]
    with pytest.raises(RateLimitError, match="retry after 3600 seconds"):
        api.get()
    assert api.calls == 1 and api.sleeps == []


@pytest.mark.parametrize("headers", [{}, {"Retry-After": "soon"}])
def test_429_without_a_usable_header_backs_off(api, headers):
    api.script = [(429, MINUTE, headers), (200, {"data": []}, {})]
    api.get()
    assert len(api.sleeps) == 1 and api.sleeps[0] < 1


def test_client_uses_it(api):
    api.script = [(429, QUOTA, {"Retry-After": "60000"})]
    with pytest.raises(RateLimitError, match="05:30 IST"):
        Client(max_retries=3).ohlcv("TCS", "nse")
    assert api.calls == 1


def test_download_waits_for_retry_after(api, tmp_path):
    api.script = [
        (429, b"error code: 1015", {"Retry-After": "9"}),
        (200, b"abcd", {"Content-Length": "4"}),
    ]
    dest = tmp_path / "a"
    assert _http.download_file("http://x/dl", str(dest), sleep=api.sleeps.append) == 4
    assert api.sleeps[0] >= 9
