"""Stdlib HTTP transport shared by the sync and async clients.

Zero runtime deps. Sync uses ``urllib.request``. Async wraps sync calls in
``asyncio.to_thread`` so concurrent fetches via ``asyncio.gather`` still get
real parallelism without dragging in ``httpx``/``aiohttp``.
"""

from __future__ import annotations

import http.client
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import warnings
from collections.abc import Mapping
from typing import Any, Callable

from ._version import __version__
from .exceptions import (
    NetworkError,
    RateLimitError,
    ServerError,
    TejError,
    TruncatedWarning,
    from_status,
)

DEFAULT_BASE_URL = "https://api.tejhq.dev"
DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_BASE = 0.4
DEFAULT_BACKOFF_CAP = 4.0
MAX_RATE_LIMIT_WAIT = 60.0
USER_AGENT = f"tej-sdk-py/{__version__}"

RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})

_SYMBOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-&]{0,29}$")
_EXCHANGE_VALUES = frozenset({"nse", "bse"})
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def normalize_exchange(value: str) -> str:
    """Lowercase + validate against `nse` | `bse`."""
    if not isinstance(value, str):
        raise ValueError(f"exchange must be str, got {type(value).__name__}")
    v = value.strip().lower()
    if v not in _EXCHANGE_VALUES:
        raise ValueError(f"exchange must be 'nse' or 'bse', got {value!r}")
    return v


def normalize_symbol(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"symbol must be str, got {type(value).__name__}")
    v = value.strip().upper()
    if not _SYMBOL_RE.match(v):
        raise ValueError(
            f"symbol must match [A-Z0-9][A-Z0-9-&]{{0,29}}, got {value!r}"
        )
    return v


def validate_date(value: str, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be str (YYYY-MM-DD), got {type(value).__name__}")
    if not _DATE_RE.match(value):
        raise ValueError(f"{field} must be YYYY-MM-DD, got {value!r}")
    return value


def build_url(base_url: str, path: str, query: Mapping[str, Any] | None = None) -> str:
    url = base_url.rstrip("/") + "/" + path.lstrip("/")
    if query:
        items = [(k, str(v)) for k, v in query.items() if v is not None]
        if items:
            url = url + "?" + urllib.parse.urlencode(items)
    return url


def _backoff_sleep(attempt: int, base: float, cap: float) -> float:
    expo = min(cap, base * (2 ** attempt))
    jitter = random.uniform(0, expo / 2)
    return float(expo / 2 + jitter)


def _retry_after(headers: Mapping[str, str]) -> float | None:
    value = headers.get("retry-after", "").strip()
    return float(value) if re.match(r"^[0-9]{1,9}$", value) else None


def _is_daily_quota(body: Any, headers: Mapping[str, str]) -> bool:
    if isinstance(body, dict) and body.get("error") == "quota_exceeded":
        return True
    return headers.get("x-ratelimit-remaining-day", "").strip() == "0"


def _retry_delay(
    status: int,
    body: Any,
    headers: Mapping[str, str],
    attempt: int,
    waited: float,
    base: float = DEFAULT_BACKOFF_BASE,
    cap: float = DEFAULT_BACKOFF_CAP,
) -> float | None:
    """Seconds to wait before retrying this response, or None to raise it now.

    ``waited`` is the time already spent on ``Retry-After`` for this call.
    """
    if status not in RETRYABLE_STATUSES:
        return None
    delay = _backoff_sleep(attempt, base, cap)
    if status != 429:
        return delay
    if _is_daily_quota(body, headers):
        return None
    after = _retry_after(headers)
    if after is None:
        return delay
    return after + delay if waited + after <= MAX_RATE_LIMIT_WAIT else None


def _parse_body(raw: bytes, status: int, request_id: str | None) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        if 200 <= status < 300:
            raise TejError(
                f"failed to decode JSON response: {exc}",
                status_code=status,
                request_id=request_id,
            ) from exc
        return None


def _raise_for_status(
    status: int,
    body: Any,
    request_id: str | None,
    headers: Mapping[str, str] | None = None,
) -> None:
    if 200 <= status < 300:
        return
    error_code: str | None = None
    message = f"HTTP {status}"
    if isinstance(body, dict):
        error_code = body.get("error") if isinstance(body.get("error"), str) else None
        msg = body.get("message")
        if isinstance(msg, str) and msg:
            message = msg
        elif error_code:
            message = error_code
    exc = from_status(status, message, error_code=error_code, request_id=request_id)
    if isinstance(exc, RateLimitError):
        exc.retry_after = _retry_after(headers or {})
        if exc.retry_after is not None and message == f"HTTP {status}":
            exc.args = (f"{message}: rate limited, retry after {exc.retry_after:.0f} seconds",)
    raise exc


def request_json(
    method: str,
    url: str,
    *,
    headers: Mapping[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_retries: int = DEFAULT_MAX_RETRIES,
    backoff_base: float = DEFAULT_BACKOFF_BASE,
    backoff_cap: float = DEFAULT_BACKOFF_CAP,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[int, Any, Mapping[str, str]]:
    """One HTTP round-trip with retry/backoff.

    Returns ``(status, parsed_json_or_none, response_headers)``. Raises
    :class:`TejError` on 4xx/5xx after exhausting retries, or
    :class:`NetworkError` on transport failure. A 429 waits for ``Retry-After``,
    at most ``MAX_RATE_LIMIT_WAIT`` seconds in all; a used up daily quota raises
    at once.
    """
    merged_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        merged_headers.update(headers)

    last_exc: BaseException | None = None
    waited = 0.0
    for attempt in range(max_retries + 1):
        req = urllib.request.Request(url, method=method, headers=dict(merged_headers))
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = resp.status
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                raw = resp.read()
                request_id = resp_headers.get("x-request-id")
                body = _parse_body(raw, status, request_id)
                _raise_for_status(status, body, request_id, resp_headers)
                return status, body, resp_headers
        except urllib.error.HTTPError as exc:
            status = exc.code
            resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
            raw = exc.read() if hasattr(exc, "read") else b""
            request_id = resp_headers.get("x-request-id")
            body = _parse_body(raw, status, request_id)
            delay = _retry_delay(
                status, body, resp_headers, attempt, waited, backoff_base, backoff_cap
            )
            if delay is not None and attempt < max_retries:
                waited += delay if status == 429 else 0.0
                sleep(delay)
                continue
            _raise_for_status(status, body, request_id, resp_headers)
            return status, body, resp_headers  # unreachable; keeps type checker happy
        except urllib.error.URLError as exc:
            last_exc = exc
            if attempt < max_retries:
                sleep(_backoff_sleep(attempt, backoff_base, backoff_cap))
                continue
            raise NetworkError(f"request to {url} failed: {exc.reason}") from exc
        except TimeoutError as exc:
            last_exc = exc
            if attempt < max_retries:
                sleep(_backoff_sleep(attempt, backoff_base, backoff_cap))
                continue
            raise NetworkError(f"request to {url} timed out after {timeout}s") from exc

    raise NetworkError(f"request to {url} failed after {max_retries} retries: {last_exc}")


def _expected_bytes(resp: Any, link_bytes: Any) -> int | None:
    """Body size to check against, None when chunked framing already proves the end."""
    encoding = (resp.headers.get("Content-Encoding") or "identity").strip().lower()
    if encoding != "identity":
        raise TejError(f"download came back with Content-Encoding {encoding}, cannot verify it")
    length = (resp.headers.get("Content-Length") or "").strip()
    if length.isdigit():
        return int(length)
    if "chunked" in (resp.headers.get("Transfer-Encoding") or "").lower():
        return None
    if isinstance(link_bytes, int) and link_bytes > 0:
        return link_bytes
    raise TejError("download has no Content-Length, cannot verify that it is complete")


def _fetch_to(url: str, part: str, link_bytes: Any, timeout: float, chunk_size: int) -> int:
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
    req = urllib.request.Request(url, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError:
        raise
    except (http.client.HTTPException, OSError) as exc:
        raise NetworkError(f"download failed: {exc}") from exc
    n = 0
    with resp, open(part, "xb") as f:
        expected = _expected_bytes(resp, link_bytes)
        while True:
            try:
                chunk = resp.read(chunk_size)
            except (http.client.HTTPException, OSError) as exc:
                raise NetworkError(f"download cut short after {n} bytes: {exc!r}") from exc
            if not chunk:
                break
            f.write(chunk)
            n += len(chunk)
    if expected is not None and n != expected:
        raise NetworkError(f"download incomplete: got {n} of {expected} bytes")
    return n


def download_file(
    url: str,
    dest: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    max_retries: int = DEFAULT_MAX_RETRIES,
    chunk_size: int = 1 << 20,
    sleep: Callable[[float], None] = time.sleep,
    link_bytes: Any = None,
    refresh: Callable[[], Mapping[str, Any]] | None = None,
) -> int:
    """Stream ``url`` to ``dest`` without the API key. Returns bytes.

    Writes to a ``.part`` file beside ``dest`` and renames it only when every
    byte arrived. ``refresh`` returns a new bulk link when a retry finds the
    old one expired.
    """
    waited = 0.0
    for attempt in range(max_retries + 1):
        part = f"{dest}.{uuid.uuid4().hex[:8]}.part"
        try:
            n = _fetch_to(url, part, link_bytes, timeout, chunk_size)
            os.replace(part, dest)
            return n
        except urllib.error.HTTPError as exc:
            headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
            body = _parse_body(exc.read(), exc.code, None)
            if attempt < max_retries:
                expired = isinstance(body, dict) and body.get("error") == "link_expired"
                if expired and attempt > 0 and refresh is not None:
                    link = refresh()
                    url, link_bytes = link["url"], link.get("bytes")
                    continue
                delay = _retry_delay(exc.code, body, headers, attempt, waited)
                if delay is not None:
                    waited += delay if exc.code == 429 else 0.0
                    sleep(delay)
                    continue
            _raise_for_status(exc.code, body, None, headers)
        except NetworkError as exc:
            if attempt >= max_retries:
                raise NetworkError(f"{exc} (after {max_retries} retries)") from exc
            sleep(_backoff_sleep(attempt, DEFAULT_BACKOFF_BASE, DEFAULT_BACKOFF_CAP))
        finally:
            if os.path.exists(part):
                os.remove(part)
    raise NetworkError("download failed")


def bulk_query(exchange: str | None, year: int | None) -> dict[str, str] | None:
    q: dict[str, str] = {}
    if exchange is not None:
        q["exchange"] = exchange.strip().lower()
    if year is not None:
        if isinstance(year, bool) or not isinstance(year, int):
            raise ValueError(f"year must be int, got {year!r}")
        q["year"] = str(year)
    return q or None


def bulk_name(name: str) -> str:
    if not isinstance(name, str) or not re.match(r"^[a-z_]{2,40}$", name.strip().lower()):
        raise ValueError(f"dataset name must be like 'prices_adjusted', got {name!r}")
    return name.strip().lower()


def bulk_link(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict) or not isinstance(body.get("data"), dict):
        raise ServerError("unexpected bulk response shape")
    out = dict(body.get("meta") or {})
    out.pop("note", None)
    out.pop("terms", None)
    out.update(body["data"])
    return out


def bulk_filename(link: Mapping[str, Any], name: str) -> str:
    """Default local name, prefixed with the dataset so sets never collide."""
    ds = str(link.get("dataset") or bulk_name(name))
    file = str(link.get("file") or f"{ds}.parquet")
    return file if file.startswith(ds) else f"{ds}_{file}"


def bulk_dest(dest: Any, file: str) -> str:
    if dest is None:
        return file
    d = str(os.fspath(dest))
    if os.path.isdir(d) or d.endswith(("/", os.sep)):
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, file)
    return d


def envelope_data(body: Any) -> list[dict[str, Any]]:
    """Extract the ``data`` array from a standard envelope response."""
    if not isinstance(body, dict):
        raise ServerError(f"unexpected response shape: {type(body).__name__}")
    data = body.get("data")
    if data is None:
        return []
    if not isinstance(data, list):
        raise ServerError(f"response 'data' must be a list, got {type(data).__name__}")
    return data


def is_truncated(body: Any) -> bool:
    meta = body.get("meta") if isinstance(body, dict) else None
    return isinstance(meta, dict) and meta.get("truncated") is True


def list_data(body: Any, method: str, query: Mapping[str, str], advice: str) -> list[Any]:
    """:func:`envelope_data`, warning when the server cut rows the caller did not ask to cut.

    Silent when the caller is paging (``offset``) or chose a ``limit`` below the maximum.
    """
    rows = envelope_data(body)
    if is_truncated(body) and "offset" not in query and query.get("limit") in (None, "2000"):
        _warn_truncated(method, len(rows), f"but more match. {advice}")
    return rows


def page_args(limit: int | None, offset: int | None) -> dict[str, str]:
    args = {"limit": limit, "offset": offset}
    return {k: str(v) for k, v in args.items() if v is not None}


def screener_data(body: Any, limit: int | None, offset: int) -> list[Any]:
    """The screener has no ``truncated`` flag, so compare with ``meta.total``."""
    rows = envelope_data(body)
    total = (body.get("meta") or {}).get("total")
    if isinstance(total, int) and total > len(rows) and not offset and limit in (None, 500):
        _warn_truncated("screener", len(rows), f"but {total} match. {SCREENER_ADVICE}")
    return rows


def _warn_truncated(method: str, count: int, detail: str) -> None:
    # 4 frames up: list_data or screener_data, the client method, its caller
    warnings.warn(f"{method}() returned {count} rows {detail}", TruncatedWarning, stacklevel=4)


PAGE_ADVICE = (
    "Pass limit=2000 and raise offset by the rows received, until the _envelope "
    "method's meta['truncated'] is false."
)
EVENT_ADVICE = (
    "Raise limit (max 2000) or split the range with from_ and to; the _envelope "
    "method has meta['truncated']."
)
SPAN_ADVICE = "Raise limit (max 2000); the _envelope method has meta['truncated']."
SCREENER_ADVICE = "Pass limit (max 500), and offset for the next page."
