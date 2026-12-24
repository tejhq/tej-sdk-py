"""Asynchronous client for tej-api.

>>> import asyncio
>>> from tej import AsyncClient
>>>
>>> async def main():
...     async with AsyncClient() as c:
...         rows = await c.ohlcv("RELIANCE", "nse", "2025-01-01", "2025-01-31")
...         return len(rows)
>>> asyncio.run(main())
21

The zero-runtime-dependency rule means we cannot pull in ``httpx`` or
``aiohttp``. ``asyncio.to_thread`` runs the blocking stdlib ``urllib`` call in
the default executor, which still gives real parallelism for ``gather``-style
concurrent fan-out (each in-flight request occupies one worker thread). For
ten or so concurrent EOD requests this is indistinguishable from native async
I/O. If you need to fan out hundreds of requests, raise the loop's executor
size with ``loop.set_default_executor(ThreadPoolExecutor(max_workers=N))``.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import TracebackType
from typing import Any, cast

from . import _http
from .client import (
    _deals_query,
    _event_limit,
    _event_query,
    _event_side,
    _event_text,
    _fo_contract_query,
    _fo_day_query,
    _fo_stats_query,
    _index_membership_query,
    _index_name,
    _results_history_query,
    _results_query,
    _screener_query,
    _shp_query,
    _unusual_day_query,
    _unusual_exchange,
    _unusual_range_query,
)
from .models import (
    OHLCV,
    Action,
    AdjustedRow,
    BulkDataset,
    BulkLink,
    Deal,
    DeliveryRow,
    Envelope,
    FOExpiry,
    FORow,
    FOStatsRow,
    IndexChange,
    IndexMember,
    IndexSpan,
    IndexSummary,
    InsiderTrade,
    MetricsRow,
    PledgeEvent,
    QuarterlyResult,
    ResolveHit,
    SASTDisclosure,
    ScreenerRow,
    Shareholding,
    SnapshotRow,
    SymbolInterval,
    UniverseMember,
    UnusualRow,
)


class AsyncClient:
    """Asynchronous client. Same surface as :class:`Client` with `await`."""

    def __init__(
        self,
        *,
        base_url: str = _http.DEFAULT_BASE_URL,
        api_key: str | None = None,
        timeout: float = _http.DEFAULT_TIMEOUT,
        max_retries: int = _http.DEFAULT_MAX_RETRIES,
        user_agent_suffix: str | None = None,
        default_headers: Mapping[str, str] | None = None,
    ) -> None:
        self.base_url = base_url
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries

        headers: dict[str, str] = {}
        if default_headers:
            headers.update(default_headers)
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        if user_agent_suffix:
            headers["User-Agent"] = f"{_http.USER_AGENT} {user_agent_suffix}"
        self._headers = headers

    async def __aenter__(self) -> AsyncClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        return None

    async def _get(self, path: str, query: Mapping[str, Any] | None = None) -> Any:
        url = _http.build_url(self.base_url, path, query)
        result = await asyncio.to_thread(
            _http.request_json,
            "GET",
            url,
            headers=self._headers,
            timeout=self.timeout,
            max_retries=self.max_retries,
        )
        _, body, _ = result
        return body

    # ---- system probes -------------------------------------------------

    async def health(self) -> dict[str, Any]:
        body = await self._get("/health")
        return body if isinstance(body, dict) else {}

    async def ready(self) -> dict[str, Any]:
        body = await self._get("/ready")
        return body if isinstance(body, dict) else {}

    async def status(self) -> dict[str, Any]:
        """Pipeline freshness: last ``trading_date`` published and when. Keyless."""
        body = await self._get("/v1/status")
        return body if isinstance(body, dict) else {}

    # ---- market data ---------------------------------------------------

    async def ohlcv(
        self,
        symbol: str,
        exchange: str,
        from_: str | None = None,
        to: str | None = None,
    ) -> list[OHLCV]:
        ex = _http.normalize_exchange(exchange)
        sym = _http.normalize_symbol(symbol)
        query: dict[str, str] = {}
        if from_ is not None:
            query["from"] = _http.validate_date(from_, "from_")
        if to is not None:
            query["to"] = _http.validate_date(to, "to")
        body = await self._get(f"/v1/ohlcv/{ex}/{sym}", query or None)
        return _http.envelope_data(body)  # type: ignore[return-value]

    async def snapshot(self, exchange: str, date: str) -> list[SnapshotRow]:
        ex = _http.normalize_exchange(exchange)
        d = _http.validate_date(date, "date")
        body = await self._get(f"/v1/snapshot/{ex}", {"date": d})
        return _http.envelope_data(body)  # type: ignore[return-value]

    async def actions(self, symbol: str) -> list[Action]:
        sym = _http.normalize_symbol(symbol)
        body = await self._get(f"/v1/actions/{sym}")
        return _http.envelope_data(body)  # type: ignore[return-value]

    # ---- free key tier -------------------------------------------------

    async def adjusted(
        self,
        symbol: str,
        exchange: str,
        from_: str | None = None,
        to: str | None = None,
    ) -> list[AdjustedRow]:
        """Back-adjusted prices for one symbol. Needs a free API key.

        Same range semantics as :meth:`ohlcv`. Adds ``adj_factor_cumulative``
        and ``adj_close``, continuous through splits, bonuses and dividends.
        """
        ex = _http.normalize_exchange(exchange)
        sym = _http.normalize_symbol(symbol)
        body = await self._get(f"/v1/adjusted/{ex}/{sym}", _range_query(from_, to))
        return _http.envelope_data(body)  # type: ignore[return-value]

    async def delivery(
        self,
        symbol: str,
        exchange: str = "nse",
        from_: str | None = None,
        to: str | None = None,
    ) -> list[DeliveryRow]:
        """Delivery quantity and % for one symbol, NSE or BSE. Needs a free API key.

        Same range semantics as :meth:`ohlcv`. ``delivery_pct`` is deliverable
        quantity over traded volume. NSE is the EQ series from 2010-01-04, BSE
        is from 2024-07-08. Dates outside coverage return no rows.
        """
        ex = _http.normalize_exchange(exchange)
        sym = _http.normalize_symbol(symbol)
        body = await self._get(f"/v1/delivery/{ex}/{sym}", _range_query(from_, to))
        return _http.envelope_data(body)  # type: ignore[return-value]

    async def symbols(
        self,
        exchange: str,
        *,
        symbol: str | None = None,
        isin: str | None = None,
    ) -> list[SymbolInterval]:
        """Symbol history by ``symbol`` or ``isin``. Needs a free API key.

        One row per contiguous run of an ISIN under a symbol.
        """
        if symbol is None and isin is None:
            raise ValueError("pass symbol= or isin=")
        ex = _http.normalize_exchange(exchange)
        query: dict[str, str] = {}
        if symbol is not None:
            query["symbol"] = _http.normalize_symbol(symbol)
        if isin is not None:
            query["isin"] = isin.strip().upper()
        body = await self._get(f"/v1/symbols/{ex}", query)
        return _http.envelope_data(body)  # type: ignore[return-value]

    async def me(self) -> dict[str, Any]:
        """Account, keys and today's usage for the calling key."""
        body = await self._get("/v1/me")
        return body if isinstance(body, dict) else {}

    # ---- retail tier ---------------------------------------------------

    async def metrics(
        self,
        symbol: str,
        exchange: str,
        from_: str | None = None,
        to: str | None = None,
    ) -> list[MetricsRow]:
        """Per-day derived metrics on adjusted close. Needs a Retail or Quant key.

        Returns at 1/5/21/63/126/252 days and YTD, 52-week high and low with
        distance, average volume and turnover. Rolling fields are ``None``
        until a full window of history exists.
        """
        ex = _http.normalize_exchange(exchange)
        sym = _http.normalize_symbol(symbol)
        body = await self._get(f"/v1/metrics/{ex}/{sym}", _range_query(from_, to))
        return _http.envelope_data(body)  # type: ignore[return-value]

    async def universe(
        self,
        name: str = "liquid500",
        exchange: str = "nse",
        as_of: str | None = None,
    ) -> list[UniverseMember]:
        """Point-in-time liquidity universe. Needs a Retail or Quant key.

        ``name`` is ``liquid100``, ``liquid250`` or ``liquid500``: the top N
        by trailing 63-day turnover at the latest monthly rebalance on or
        before ``as_of`` (default today). Delisted names stay in the months
        they qualified for, so there is no survivorship bias.
        """
        n = name.strip().lower()
        if n not in ("liquid100", "liquid250", "liquid500"):
            raise ValueError("name must be liquid100, liquid250 or liquid500")
        query: dict[str, str] = {"exchange": _http.normalize_exchange(exchange)}
        if as_of is not None:
            query["as_of"] = _http.validate_date(as_of, "as_of")
        body = await self._get(f"/v1/universe/{n}", query)
        return _http.envelope_data(body)  # type: ignore[return-value]

    async def batch(
        self,
        symbols: Iterable[str],
        exchange: str = "nse",
        from_: str | None = None,
        to: str | None = None,
    ) -> dict[str, list[OHLCV]]:
        """OHLCV for up to 50 symbols in one request. Needs a Retail or Quant key.

        Returns a dict keyed by symbol; unknown symbols map to ``[]``.
        """
        syms = [_http.normalize_symbol(s) for s in symbols]
        if not syms:
            raise ValueError("symbols must not be empty")
        if len(syms) > 50:
            raise ValueError("at most 50 symbols per batch")
        query = _range_query(from_, to) or {}
        query["symbols"] = ",".join(syms)
        query["exchange"] = _http.normalize_exchange(exchange)
        body = await self._get("/v1/batch", query)
        data = body.get("data") if isinstance(body, dict) else None
        return data if isinstance(data, dict) else {}

    async def resolve(
        self,
        q: str,
        exchange: str = "both",
        limit: int = 5,
    ) -> list[ResolveHit]:
        """Resolve free text to symbols. Needs a Retail or Quant key.

        ``"Reliance Industries"``, ``"tata mot"``, ``"infosis"`` or a former
        ticker like ``"ZOMATO"`` all resolve. Best match first, with
        ``score`` and ``matched_on``.
        """
        q = q.strip()
        if not 2 <= len(q) <= 80:
            raise ValueError("q must be 2 to 80 characters")
        if not 1 <= limit <= 25:
            raise ValueError("limit must be 1 to 25")
        ex = "both" if exchange.lower() == "both" else _http.normalize_exchange(exchange)
        body = await self._get("/v1/resolve", {"q": q, "exchange": ex, "limit": str(limit)})
        return _http.envelope_data(body)  # type: ignore[return-value]

    async def screener(
        self,
        exchange: str = "nse",
        *,
        date: str | None = None,
        universe: str | None = None,
        filters: Mapping[str, float] | None = None,
        sort: str | None = None,
        order: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[ScreenerRow]:
        """Screen the whole market on one trading day. Needs a Retail or Quant key.

        See :meth:`tej.Client.screener` for the argument semantics.
        """
        body = await self._get(
            "/v1/screener",
            _screener_query(
                exchange,
                date,
                universe,
                filters,
                sort,
                order,
                50 if limit is None else limit,
                offset,
            ),
        )
        return _http.screener_data(body, limit, offset)

    async def screener_envelope(
        self,
        exchange: str = "nse",
        *,
        date: str | None = None,
        universe: str | None = None,
        filters: Mapping[str, float] | None = None,
        sort: str | None = None,
        order: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Envelope:
        """:meth:`screener` with the ``meta`` block: ``date`` used, ``total`` matches."""
        body = await self._get(
            "/v1/screener",
            _screener_query(
                exchange,
                date,
                universe,
                filters,
                sort,
                order,
                limit,
                offset,
            ),
        )
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])

    # ---- F&O (Retail and Quant) --------------------------------------

    async def fo_chain(
        self,
        symbol: str,
        date: str | None = None,
        expiry: str | None = None,
    ) -> list[FORow]:
        """NSE option chain for one expiry on one day. Needs a Retail or Quant key.

        Defaults to the latest F&O day on or before ``date`` and the nearest
        option expiry. Use :meth:`fo_chain_envelope` for the resolved date,
        expiry and underlying.
        """
        env = await self.fo_chain_envelope(symbol, date, expiry)
        return env.get("data", [])  # type: ignore[return-value]

    async def fo_chain_envelope(
        self,
        symbol: str,
        date: str | None = None,
        expiry: str | None = None,
    ) -> Envelope:
        """:meth:`fo_chain` with ``meta``: ``date``, ``expiry``, ``underlying``."""
        sym = _http.normalize_symbol(symbol)
        body = await self._get(f"/v1/fo/chain/{sym}", _fo_day_query(date, expiry))
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])

    async def fo_expiries(self, symbol: str, date: str | None = None) -> list[FOExpiry]:
        """Expiries traded for ``symbol`` on a day, per instrument. Retail or Quant."""
        sym = _http.normalize_symbol(symbol)
        body = await self._get(f"/v1/fo/expiries/{sym}", _fo_day_query(date, None))
        return _http.envelope_data(body)  # type: ignore[return-value]

    async def fo_futures(
        self,
        symbol: str,
        from_: str | None = None,
        to: str | None = None,
    ) -> list[FORow]:
        """Every futures expiry of ``symbol`` per day. Retail or Quant.

        Same range semantics as :meth:`ohlcv`.
        """
        sym = _http.normalize_symbol(symbol)
        body = await self._get(f"/v1/fo/futures/{sym}", _range_query(from_, to))
        return _http.envelope_data(body)  # type: ignore[return-value]

    async def fo_contract(
        self,
        symbol: str,
        expiry: str,
        strike: float | None = None,
        option_type: str | None = None,
        from_: str | None = None,
        to: str | None = None,
    ) -> list[FORow]:
        """One contract's daily history. Retail or Quant.

        With ``strike`` and ``option_type`` (CE or PE) it is that option;
        without both, the future for ``expiry``. ``to`` defaults to the
        expiry and ``from_`` to six months before ``to``.
        """
        sym = _http.normalize_symbol(symbol)
        body = await self._get(
            f"/v1/fo/contract/{sym}", _fo_contract_query(expiry, strike, option_type, from_, to)
        )
        return _http.envelope_data(body)  # type: ignore[return-value]

    async def fo_stats(
        self,
        symbol: str,
        from_: str | None = None,
        to: str | None = None,
        expiry: str | None = None,
    ) -> list[FOStatsRow]:
        """Daily F&O stats per expiry: PCR, max pain, buildup, basis, rollover. Retail or Quant.

        Same range semantics as :meth:`ohlcv`. Pass ``expiry`` for one expiry.
        """
        sym = _http.normalize_symbol(symbol)
        body = await self._get(f"/v1/fo/stats/{sym}", _fo_stats_query(from_, to, expiry))
        return _http.envelope_data(body)  # type: ignore[return-value]

    # ---- unusual activity (Retail and Quant) -------------------------

    async def unusual(
        self,
        date: str | None = None,
        signal: str | None = None,
        exchange: str = "nse",
    ) -> list[UnusualRow]:
        """Stocks far outside their own normal on one day, strongest first. Retail or Quant.

        ``date`` defaults to the latest day. ``signal`` is one of volume, move,
        gap, delivery, fut_oi, high_52w, low_52w. Use :meth:`unusual_envelope`
        for the resolved date.
        """
        env = await self.unusual_envelope(date, signal, exchange)
        return env.get("data", [])  # type: ignore[return-value]

    async def unusual_envelope(
        self,
        date: str | None = None,
        signal: str | None = None,
        exchange: str = "nse",
    ) -> Envelope:
        """:meth:`unusual` with ``meta``: ``date``, ``count``."""
        ex = _unusual_exchange(exchange)
        body = await self._get(f"/v1/unusual/{ex}", _unusual_day_query(date, signal))
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])

    async def unusual_history(
        self,
        symbol: str,
        from_: str | None = None,
        to: str | None = None,
        signal: str | None = None,
        exchange: str = "nse",
    ) -> list[UnusualRow]:
        """One stock's unusual days over a range, back to 2010. Retail or Quant."""
        ex = _unusual_exchange(exchange)
        sym = _http.normalize_symbol(symbol)
        body = await self._get(f"/v1/unusual/{ex}/{sym}", _unusual_range_query(from_, to, signal))
        return _http.envelope_data(body)  # type: ignore[return-value]

    # ---- shareholding (Retail and Quant) -----------------------------

    async def shareholding(
        self,
        symbol: str | None = None,
        isin: str | None = None,
        from_: str | None = None,
        to: str | None = None,
        quarter_end_only: bool | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[Shareholding]:
        """NSE shareholding pattern summaries since December 2015. Retail or Quant.

        ``from_`` and ``to`` match ``period_end``. With ``symbol`` or ``isin``
        the default is all history; without, at most 184 days, default the
        last 92. Use ``submitted_on`` as the point-in-time date.
        """
        q = _shp_query(symbol, isin, quarter_end_only, limit, offset)
        q.update(_range_query(from_, to) or {})
        body = await self._get("/v1/shareholding", q or None)
        return _http.list_data(body, "shareholding", q, _http.PAGE_ADVICE)

    async def shareholding_envelope(
        self,
        symbol: str | None = None,
        isin: str | None = None,
        from_: str | None = None,
        to: str | None = None,
        quarter_end_only: bool | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> Envelope:
        """:meth:`shareholding` with ``meta``: ``count``, ``limit``, ``truncated``."""
        q = _shp_query(symbol, isin, quarter_end_only, limit, offset)
        q.update(_range_query(from_, to) or {})
        body = await self._get("/v1/shareholding", q or None)
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])

    async def shareholding_latest(
        self,
        symbol: str | None = None,
        isin: str | None = None,
        as_of: str | None = None,
        quarter_end_only: bool | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[Shareholding]:
        """Newest shareholding period per symbol. Retail or Quant.

        ``as_of`` keeps only filings submitted on or before it.
        """
        q = _shp_query(symbol, isin, quarter_end_only, limit, offset)
        if as_of is not None:
            q["as_of"] = _http.validate_date(as_of, "as_of")
        body = await self._get("/v1/shareholding/latest", q or None)
        return _http.list_data(body, "shareholding_latest", q, _http.PAGE_ADVICE)

    async def shareholding_latest_envelope(
        self,
        symbol: str | None = None,
        isin: str | None = None,
        as_of: str | None = None,
        quarter_end_only: bool | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> Envelope:
        """:meth:`shareholding_latest` with ``meta``: ``count``, ``limit``, ``truncated``."""
        q = _shp_query(symbol, isin, quarter_end_only, limit, offset)
        if as_of is not None:
            q["as_of"] = _http.validate_date(as_of, "as_of")
        body = await self._get("/v1/shareholding/latest", q or None)
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])

    # ---- quarterly results (free key, more on Retail and Quant) --------

    async def results(
        self,
        symbol: str | None = None,
        *,
        isin: str | None = None,
        nature: str | None = None,
        period: str | None = None,
        from_: str | None = None,
        to: str | None = None,
        as_of: str | None = None,
        revisions: bool = False,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[QuarterlyResult]:
        """Results one company filed with NSE, newest period first. Needs a free API key.

        A Free key gets the latest reported period per nature, Retail the last
        4 period ends, Quant everything. ``as_of`` and ``revisions=True`` need
        Quant. Use :meth:`results_envelope` to see whether the plan cut rows.

        Values are as filed; ``flags`` marks suspicious ones, nothing is corrected.

        Args:
            symbol: NSE symbol. Pass this or ``isin``, exactly one.
            isin: 12-character ISIN.
            nature: ``"consolidated"`` or ``"standalone"``. Default both.
            period: ``"reporting"`` (server default), ``"ytd"`` or ``"all"``.
            from_: Inclusive start on ``period_end``, ``YYYY-MM-DD``.
            to: Inclusive end on ``period_end``, ``YYYY-MM-DD``.
            as_of: Only versions broadcast on or before this IST day.
            revisions: Every filed version, not only the newest per period.
            limit: 1 to 2000.
            offset: 0 to 100000.
        """
        env = await self.results_envelope(
            symbol,
            isin=isin,
            nature=nature,
            period=period,
            from_=from_,
            to=to,
            as_of=as_of,
            revisions=revisions,
            limit=limit,
            offset=offset,
        )
        q = _http.page_args(limit, offset)
        return _http.list_data(env, "results", q, _http.PAGE_ADVICE)

    async def results_envelope(
        self,
        symbol: str | None = None,
        *,
        isin: str | None = None,
        nature: str | None = None,
        period: str | None = None,
        from_: str | None = None,
        to: str | None = None,
        as_of: str | None = None,
        revisions: bool = False,
        limit: int | None = None,
        offset: int | None = None,
    ) -> Envelope:
        """:meth:`results` with ``meta``: ``count``, ``truncated``, ``plan``, ``history``.

        ``history`` is ``latest`` (Free), ``last_4`` (Retail) or ``full``
        (Quant). When older rows exist outside the plan, ``clipped`` is true
        and ``hint`` and ``upgrade_url`` are set.
        """
        q = _results_query(symbol, isin, nature, as_of, limit, offset)
        q.update(_results_history_query(symbol, isin, period, from_, to, revisions))
        body = await self._get("/v1/results", q)
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])

    async def results_latest(
        self,
        symbol: str | None = None,
        *,
        isin: str | None = None,
        nature: str | None = None,
        as_of: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[QuarterlyResult]:
        """Newest reporting period per company and nature, by symbol. Needs a free API key.

        A Free key must pass ``symbol`` or ``isin``. Without either it covers
        the whole market, on Retail or Quant. ``as_of`` needs Quant and keeps
        only versions broadcast on or before that IST day.

        Values are as filed; ``flags`` marks suspicious ones, nothing is corrected.
        """
        env = await self.results_latest_envelope(
            symbol, isin=isin, nature=nature, as_of=as_of, limit=limit, offset=offset
        )
        q = _http.page_args(limit, offset)
        return _http.list_data(env, "results_latest", q, _http.PAGE_ADVICE)

    async def results_latest_envelope(
        self,
        symbol: str | None = None,
        *,
        isin: str | None = None,
        nature: str | None = None,
        as_of: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> Envelope:
        """:meth:`results_latest` with ``meta``, same keys as :meth:`results_envelope`.

        To page the whole market, raise ``offset`` by the rows received while
        ``meta["truncated"]`` is true.
        """
        q = _results_query(symbol, isin, nature, as_of, limit, offset)
        body = await self._get("/v1/results/latest", q or None)
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])

    # ---- disclosures (Retail and Quant) ------------------------------

    async def deals(
        self,
        symbol: str | None = None,
        date: str | None = None,
        from_: str | None = None,
        to: str | None = None,
        type_: str | None = None,
        side: str | None = None,
        client: str | None = None,
        exclude_prop: bool | None = None,
        limit: int | None = None,
    ) -> list[Deal]:
        """NSE bulk and block deals since 2010, newest first. Retail or Quant.

        Pass ``symbol``, or ``date``, or ``from_`` and ``to``. Without ``symbol``
        the range is at most 366 days; with only ``symbol`` the last 90 days.
        ``type_`` is bulk or block, ``side`` buy or sell, ``client`` part of the
        client name. ``exclude_prop`` drops known prop and HFT clients. ``limit``
        1 to 2000, default 500.
        """
        q = _deals_query(symbol, date, from_, to, type_, side, client, exclude_prop, limit)
        body = await self._get("/v1/deals", q)
        return _http.list_data(body, "deals", q, _http.EVENT_ADVICE)

    async def deals_envelope(
        self,
        symbol: str | None = None,
        date: str | None = None,
        from_: str | None = None,
        to: str | None = None,
        type_: str | None = None,
        side: str | None = None,
        client: str | None = None,
        exclude_prop: bool | None = None,
        limit: int | None = None,
    ) -> Envelope:
        """:meth:`deals` with ``meta``: ``count``, ``limit``, ``truncated``."""
        q = _deals_query(symbol, date, from_, to, type_, side, client, exclude_prop, limit)
        body = await self._get("/v1/deals", q)
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])

    async def insider_trades(
        self,
        symbol: str | None = None,
        date: str | None = None,
        from_: str | None = None,
        to: str | None = None,
        category: str | None = None,
        side: str | None = None,
        mode: str | None = None,
        limit: int | None = None,
    ) -> list[InsiderTrade]:
        """SEBI PIT Reg 7 insider trades on NSE since December 2015, newest first. Retail or Quant.

        Dates match ``broadcast_at`` (IST). With ``symbol`` any range, default the
        last 90 days; without, at most 31 days, default the last 7. ``category``
        matches the start (``"Promoter"``), ``mode`` part of the mode.
        """
        q = _event_query(symbol, date, from_, to, limit)
        if category is not None:
            q["category"] = _event_text(category, "category")
        if side is not None:
            q["side"] = _event_side(side)
        if mode is not None:
            q["mode"] = _event_text(mode, "mode")
        body = await self._get("/v1/insider", q or None)
        return _http.list_data(body, "insider_trades", q, _http.EVENT_ADVICE)

    async def insider_trades_envelope(
        self,
        symbol: str | None = None,
        date: str | None = None,
        from_: str | None = None,
        to: str | None = None,
        category: str | None = None,
        side: str | None = None,
        mode: str | None = None,
        limit: int | None = None,
    ) -> Envelope:
        """:meth:`insider_trades` with ``meta``: ``count``, ``limit``, ``truncated``."""
        q = _event_query(symbol, date, from_, to, limit)
        if category is not None:
            q["category"] = _event_text(category, "category")
        if side is not None:
            q["side"] = _event_side(side)
        if mode is not None:
            q["mode"] = _event_text(mode, "mode")
        body = await self._get("/v1/insider", q or None)
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])

    async def sast(
        self,
        symbol: str | None = None,
        date: str | None = None,
        from_: str | None = None,
        to: str | None = None,
        limit: int | None = None,
    ) -> list[SASTDisclosure]:
        """SAST Reg 29 acquisition and sale disclosures since December 2015. Retail or Quant.

        Same symbol, date and range rules as :meth:`insider_trades`.
        """
        q = _event_query(symbol, date, from_, to, limit)
        body = await self._get("/v1/sast", q or None)
        return _http.list_data(body, "sast", q, _http.EVENT_ADVICE)

    async def sast_envelope(
        self,
        symbol: str | None = None,
        date: str | None = None,
        from_: str | None = None,
        to: str | None = None,
        limit: int | None = None,
    ) -> Envelope:
        """:meth:`sast` with ``meta``: ``count``, ``limit``, ``truncated``."""
        q = _event_query(symbol, date, from_, to, limit)
        body = await self._get("/v1/sast", q or None)
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])

    async def pledges(
        self,
        symbol: str | None = None,
        date: str | None = None,
        from_: str | None = None,
        to: str | None = None,
        limit: int | None = None,
    ) -> list[PledgeEvent]:
        """SAST Reg 31 promoter pledge events since 2014: create, release, invoke. Retail or Quant.

        Same symbol, date and range rules as :meth:`insider_trades`.
        """
        q = _event_query(symbol, date, from_, to, limit)
        body = await self._get("/v1/pledges", q or None)
        return _http.list_data(body, "pledges", q, _http.EVENT_ADVICE)

    async def pledges_envelope(
        self,
        symbol: str | None = None,
        date: str | None = None,
        from_: str | None = None,
        to: str | None = None,
        limit: int | None = None,
    ) -> Envelope:
        """:meth:`pledges` with ``meta``: ``count``, ``limit``, ``truncated``."""
        q = _event_query(symbol, date, from_, to, limit)
        body = await self._get("/v1/pledges", q or None)
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])

    # ---- index membership (Retail and Quant) -------------------------

    async def indices(self) -> list[IndexSummary]:
        """NSE indices with size today, first date of history and validation. Retail or Quant."""
        body = await self._get("/v1/index")
        return _http.envelope_data(body)  # type: ignore[return-value]

    async def index_members(self, name: str, date: str | None = None) -> list[IndexMember]:
        """Members of one index on ``date`` (default today). Retail or Quant.

        ``name`` in any case or slug form: ``"NIFTY 50"``, ``"nifty50"``, ``"BANKNIFTY"``.
        """
        q = {"date": _http.validate_date(date, "date")} if date is not None else None
        body = await self._get(f"/v1/index/{_index_name(name)}", q)
        return _http.envelope_data(body)  # type: ignore[return-value]

    async def index_changes(
        self,
        name: str,
        from_: str | None = None,
        to: str | None = None,
        limit: int | None = None,
    ) -> list[IndexChange]:
        """Inclusions and exclusions of one index, newest first. Retail or Quant.

        ``to`` defaults to today and ``from_`` to 365 days before it.
        """
        q = _range_query(from_, to) or {}
        if limit is not None:
            q["limit"] = _event_limit(limit)
        body = await self._get(f"/v1/index/{_index_name(name)}/changes", q or None)
        return _http.list_data(body, "index_changes", q, _http.EVENT_ADVICE)

    async def index_changes_envelope(
        self,
        name: str,
        from_: str | None = None,
        to: str | None = None,
        limit: int | None = None,
    ) -> Envelope:
        """:meth:`index_changes` with ``meta``: ``count``, ``limit``, ``truncated``."""
        q = _range_query(from_, to) or {}
        if limit is not None:
            q["limit"] = _event_limit(limit)
        body = await self._get(f"/v1/index/{_index_name(name)}/changes", q or None)
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])

    async def index_membership(
        self,
        symbol: str | None = None,
        isin: str | None = None,
        limit: int | None = None,
    ) -> list[IndexSpan]:
        """Every index a stock was in, and when. Retail or Quant.

        Pass ``symbol`` (current or former) or ``isin``, not both.
        """
        q = _index_membership_query(symbol, isin, limit)
        body = await self._get("/v1/index/membership", q)
        return _http.list_data(body, "index_membership", q, _http.SPAN_ADVICE)

    async def index_membership_envelope(
        self,
        symbol: str | None = None,
        isin: str | None = None,
        limit: int | None = None,
    ) -> Envelope:
        """:meth:`index_membership` with ``meta``: ``count``, ``limit``, ``truncated``."""
        q = _index_membership_query(symbol, isin, limit)
        body = await self._get("/v1/index/membership", q)
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])

    # ---- bulk parquet downloads (Retail and Quant) --------------------

    async def bulk_datasets(self) -> list[BulkDataset]:
        """Datasets you can download whole, with exchanges and first years. Retail or Quant."""
        return _http.envelope_data(await self._get("/v1/bulk"))  # type: ignore[return-value]

    async def bulk_link(
        self, name: str, exchange: str | None = None, year: int | None = None
    ) -> BulkLink:
        """A 15-minute link to one whole parquet file. See :meth:`Client.bulk_link`."""
        body = await self._get(
            f"/v1/bulk/{_http.bulk_name(name)}", _http.bulk_query(exchange, year)
        )
        return _http.bulk_link(body)  # type: ignore[return-value]

    async def download(
        self,
        name: str,
        dest: str | os.PathLike[str] | None = None,
        exchange: str | None = None,
        year: int | None = None,
    ) -> Path:
        """Download one whole parquet file. See :meth:`Client.download`."""
        link = await self.bulk_link(name, exchange, year)
        path = _http.bulk_dest(dest, _http.bulk_filename(link, name))
        await asyncio.to_thread(
            _http.download_file,
            link["url"],
            path,
            timeout=max(self.timeout, 300.0),
            max_retries=self.max_retries,
            link_bytes=link.get("bytes"),
            refresh=lambda: self._bulk_link_sync(name, exchange, year),
        )
        return Path(path)

    def _bulk_link_sync(
        self, name: str, exchange: str | None, year: int | None
    ) -> dict[str, Any]:
        url = _http.build_url(
            self.base_url, f"/v1/bulk/{_http.bulk_name(name)}", _http.bulk_query(exchange, year)
        )
        _, body, _ = _http.request_json(
            "GET", url, headers=self._headers, timeout=self.timeout, max_retries=self.max_retries
        )
        return _http.bulk_link(body)

    async def ohlcv_envelope(
        self,
        symbol: str,
        exchange: str,
        from_: str | None = None,
        to: str | None = None,
    ) -> Envelope:
        ex = _http.normalize_exchange(exchange)
        sym = _http.normalize_symbol(symbol)
        query: dict[str, str] = {}
        if from_ is not None:
            query["from"] = _http.validate_date(from_, "from_")
        if to is not None:
            query["to"] = _http.validate_date(to, "to")
        body = await self._get(f"/v1/ohlcv/{ex}/{sym}", query or None)
        return cast(Envelope, body) if isinstance(body, dict) else Envelope(data=[])


def _range_query(from_: str | None, to: str | None) -> dict[str, str] | None:
    query: dict[str, str] = {}
    if from_ is not None:
        query["from"] = _http.validate_date(from_, "from_")
    if to is not None:
        query["to"] = _http.validate_date(to, "to")
    return query or None
