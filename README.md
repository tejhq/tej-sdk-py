# tejhq: NSE and BSE historical data in Python

[![PyPI](https://img.shields.io/pypi/v/tejhq.svg)](https://pypi.org/project/tejhq/)
[![Python](https://img.shields.io/pypi/pyversions/tejhq.svg)](https://pypi.org/project/tejhq/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

End-of-day Indian stock market data from the [TejHQ API](https://tejhq.dev), built from files NSE and BSE publish. Daily data, not live quotes.

| Data | From | Access |
| --- | --- | --- |
| Daily prices (OHLCV), corporate actions | NSE 2010, BSE July 2024 | no key, 500 calls a day |
| Prices adjusted for splits, bonuses and dividends | same | free key, 1,000 calls a day |
| Delivery quantity and delivery % | NSE 2010, BSE July 2024 | free key |
| Latest quarterly results of NSE companies | latest quarter | free key |
| Option chain history, futures, IV and Greeks | NSE 2010 | Retail, ₹599 a month |
| Screener, shareholding, insider trades, index members | varies | Retail |
| Full quarterly results history with revisions | June 2018 | Quant, ₹1,499 a month |
| Bulk parquet files of every dataset, to the latest session | varies | Quant |

Free keys need an email address, no card: [tejhq.dev/keys](https://tejhq.dev/keys?utm_source=pypi&utm_medium=readme&utm_campaign=sdk-py).

**Zero runtime dependencies.** Sync and async clients with the same methods. Every call returns a plain `list[dict]`, ready for pandas or polars.

## Install

```bash
pip install tejhq
```

That is the entire install. No `httpx`, no `aiohttp`, no `pydantic`. Just stdlib. Distribution is `tejhq`; import as `tej`.

## Quick start (sync)

```python
from tej import Client

c = Client()

# Last 90 days of RELIANCE (default range)
rows = c.ohlcv("RELIANCE", "nse")
print(rows[-1])
# {'date': '2026-06-05', 'open': 1442.0, 'high': 1455.7, ...}

# Full history since 2010
rows = c.ohlcv("RELIANCE", "nse", "2010-01-04", "2026-06-05")
print(len(rows))  # ~4040

# Full-market snapshot for one trading date
snap = c.snapshot("nse", "2025-05-28")
print(len(snap))  # ~2700 symbols

# Corporate actions (dividends, splits, bonuses)
acts = c.actions("RELIANCE")
print(acts[0])
# {'exchange': 'NSE', 'type': 'dividend', 'ex_date': '2024-10-28', 'cash_amount': 10.0, ...}
```

## Quick start (async)

```python
import asyncio
from tej import AsyncClient

async def main():
    async with AsyncClient() as c:
        # Fan out 10 symbols concurrently
        symbols = ["RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK",
                   "SBIN", "HINDUNILVR", "ITC", "LT", "AXISBANK"]
        results = await asyncio.gather(*[c.ohlcv(s, "nse") for s in symbols])
        for sym, rows in zip(symbols, results):
            print(sym, len(rows))

asyncio.run(main())
```

## Use with polars / pandas

`tej` returns `list[dict]` so you bring your own dataframe library.

```python
import polars as pl
from tej import Client

rows = Client().ohlcv("RELIANCE", "nse", "2010-01-04", "2026-06-05")
df = pl.DataFrame(rows)
df = df.with_columns(pl.col("date").str.to_date())
df.head()
```

```python
import pandas as pd
from tej import Client

rows = Client().ohlcv("RELIANCE", "nse", "2025-01-01", "2025-06-01")
df = pd.DataFrame(rows)
df["date"] = pd.to_datetime(df["date"])
df.set_index("date", inplace=True)
df["close"].plot()
```

Optional extras install the dataframe library alongside the SDK:

```bash
pip install "tejhq[polars]"
pip install "tejhq[pandas]"
```

## Free key endpoints

Get a key at [tejhq.dev/keys](https://tejhq.dev/keys), no card, no password.

```python
from tej import Client

c = Client(api_key="tej_live_...")

# Back-adjusted prices, continuous through splits, bonuses and dividends
adj = c.adjusted("RELIANCE", "nse", "2024-10-01", "2024-11-30")
print(adj[-1]["adj_close"], adj[-1]["adj_factor_cumulative"])

# Delivery quantity and % (NSE since 2010-01-04, BSE since 2024-07-08)
d = c.delivery("RELIANCE", "nse", "2026-10-01", "2026-10-30")
print(d[-1]["delivery_pct"])

# Symbol history by ISIN or symbol
c.symbols("nse", isin="INE040A01034")
c.symbols("nse", symbol="HDFCBANK")

# Account, keys, today's usage
c.me()
```

## Retail and Quant endpoints

```python
c = Client(api_key="tej_live_...")   # a key on the Retail or Quant tier

# Derived metrics per day: returns, 52w high/low, average volume and turnover
m = c.metrics("RELIANCE", "nse", "2026-01-01")

# Point-in-time liquidity universe, survivorship-bias-free
members = c.universe("liquid500", "nse", as_of="2019-03-15")
symbols = [x["symbol"] for x in members]

# Up to 50 symbols in one request, dict keyed by symbol
bars = c.batch(["RELIANCE", "TCS", "INFY"], "nse", "2026-01-01")

# Free text to symbol
c.resolve("tata motors", exchange="nse", limit=3)
c.resolve("zomato")   # former ticker resolves to the current one

# Screen the market: liquid names up more than 5% this month, within 5% of the 52w high
hits = c.screener(
    "nse",
    universe="liquid500",
    filters={"ret_21d.gt": 0.05, "pct_off_52w_high.gte": -0.05, "avg_turnover_20d.gte": 5e7},
    sort="ret_21d",
    limit=20,
)
env = c.screener_envelope(date="2019-03-15", universe="liquid100")
env["meta"]["date"], env["meta"]["total"]   # day actually used, matches before paging
```

## F&O (Retail and Quant)

NSE futures and options, end of day, one row per contract per day since 2010.

```python
c = Client(api_key="tej_live_...")   # Retail or Quant

# Option chain: latest day and nearest expiry by default
env = c.fo_chain_envelope("NIFTY")
env["meta"]["date"], env["meta"]["expiry"], env["meta"]["underlying"]
chain = env["data"]   # strike, option_type, close, settle_price, open_interest, oi_change, iv, delta, gamma, theta, vega, ...

# Any past day and expiry
c.fo_chain("BANKNIFTY", date="2020-03-23", expiry="2020-03-26")

# Expiries traded on a day, futures history, one contract's history
c.fo_expiries("NIFTY", "2026-10-30")
c.fo_futures("RELIANCE", "2026-01-01")
c.fo_contract("NIFTY", "2026-11-24", strike=23000, option_type="CE", from_="2026-10-01")
c.fo_contract("NIFTY", "2026-11-24")   # without strike: the future

# Daily stats per expiry: pcr_oi, pcr_volume, max_pain, buildup, basis, rollover_pct, atm_iv, iv_skew
c.fo_stats("NIFTY", "2026-11-01")
c.fo_stats("RELIANCE", "2026-01-01", expiry="2026-11-24")

# IV history: nearest monthly expiry's ATM IV per day since 2010
rows = c.fo_stats("NIFTY", "2010-01-01")
```

## Unusual activity (Retail and Quant)

NSE stocks far outside their own previous 60 sessions on a day: volume, move, gap, delivery, fut_oi, high_52w, low_52w. Facts about the day, not forecasts.

```python
env = c.unusual_envelope()            # latest day, strongest first
env["meta"]["date"], env["meta"]["count"]
for r in env["data"][:10]:
    print(r["symbol"], r["signal"], r["value"], r["normal"], r["z"])

c.unusual("2026-11-09", signal="fut_oi")
c.unusual_history("DIVISLAB", "2015-01-01")   # one stock's unusual days
```

## Shareholding (Retail and Quant)

NSE shareholding pattern summaries per quarter since December 2015: promoter, public, DR and employee trust percent. Use `submitted_on` as the point-in-time date, not `period_end`.

```python
rows = c.shareholding("INFY")                          # full history, oldest first
for r in rows[-4:]:
    print(r["period_end"], r["promoter_pct"], r["public_pct"], r["submitted_on"])

c.shareholding(from_="2026-04-01", to="2026-06-30", quarter_end_only=True)   # first 500 stocks, see Truncated results
c.shareholding_latest(symbol="INFY", as_of="2026-10-01")   # newest filed by that date
```

## Quarterly results

Quarterly and half-yearly results filed with NSE, consolidated and standalone. Works with a free key; paid plans go deeper:

| | Free | Retail (₹599 a month) | Quant (₹1,499 a month) |
| --- | --- | --- | --- |
| `results()` | latest reported period | last 4 period ends | full history |
| `as_of=`, `revisions=True` | no | no | yes |
| `results_latest()` for the whole market | no | yes | yes, with `as_of=` |

Retail and Quant are for personal use.

```python
c = Client(api_key="tej_live_...")

for r in c.results("INFY", nature="consolidated"):
    print(r["period_end"], r["revenue_from_operations"], r["profit_after_tax"], r["basic_eps"], r["flags"])

env = c.results_envelope("INFY")
env["meta"]["history"]                 # "latest", "last_4" or "full"
if env["meta"].get("clipped"):         # older rows exist outside your plan
    print(env["meta"]["hint"], env["meta"]["upgrade_url"])

c.results_latest("INFY")               # newest period, one row per nature

# Whole market, Retail or Quant: page until truncated is false
rows, offset = [], 0
while True:
    env = c.results_latest_envelope(limit=2000, offset=offset)
    rows += env["data"]
    offset += len(env["data"])
    if not env["data"] or not env["meta"].get("truncated"):
        break

c.results("INFY", as_of="2026-01-31")  # as known that day, Quant
c.results("INFY", revisions=True)      # every filed version, Quant
```

Values are as filed. `flags` lists what looks suspicious in a row, such as `scale_suspect` or `eps_mismatch`, and nothing is corrected. Any number can be `None`. Amounts are full rupees, EPS and face value rupees per share, ratios fractions. Banks report `interest_earned` instead of `revenue_from_operations`. Use `broadcast_at` as the point-in-time date, not `period_end`. `period="ytd"` or `"all"` adds year-to-date rows.

## Truncated results

`shareholding`, `shareholding_latest`, `results`, `results_latest`, `deals`, `insider_trades`, `sast`, `pledges`, `index_changes` and `index_membership` return at most 500 rows unless you pass `limit` (up to 2000). `screener` returns 50 (up to 500). When more rows match than you got, the SDK issues a `tej.TruncatedWarning`. It does not fetch further pages by itself, because each one is a call from your daily quota. There is no warning when you pass a smaller `limit` or an `offset`.

Every one of these methods has an `_envelope` variant whose `meta["truncated"]` is the server's flag (`meta["total"]` for the screener). The shareholding and results methods take `offset`, so you can page:

```python
rows, offset = [], 0
while True:
    env = c.shareholding_envelope(from_="2026-04-01", to="2026-06-30", limit=2000, offset=offset)
    rows += env["data"]
    offset += len(env["data"])
    if not env["data"] or not env["meta"].get("truncated"):
        break
```

The others have no `offset`: raise `limit` or split the date range. To silence the warning, use `warnings.filterwarnings("ignore", category=tej.TruncatedWarning)`.

## Disclosures (Retail and Quant)

NSE bulk and block deals since 2010, SEBI PIT insider trades and SAST Reg 29 disclosures since December 2015, promoter pledges since 2014. Newest first, `limit` 1 to 2000 (default 500).

```python
c = Client(api_key="tej_live_...")   # Retail or Quant

c.insider_trades("TCS", from_="2026-01-01", to="2026-12-31", category="Promoter")
c.deals(from_="2026-12-08", to="2026-12-12", type_="block", exclude_prop=True)
c.deals("RELIANCE", client="Kotak Mahindra")   # last 90 days, client name matched loosely
c.sast("ADANIENT")
c.pledges(date="2026-12-01")                    # every stock, one day
```

Without `symbol`, deals allow up to 366 days and insider, SAST and pledges up to 31 days (default the last 7).

## Index membership (Retail and Quant)

Point-in-time members of 19 NSE indices, rebuilt from NSE Indices press releases and constituent files.

```python
c.indices()                                     # names, size today, history_from, validation
c.index_members("NIFTY 50")                     # today
c.index_members("banknifty", date="2015-06-30") # any case or slug form
c.index_changes("NIFTY 50", from_="2024-01-01") # inclusions ("in") and exclusions ("out")
c.index_membership("RELIANCE")                  # every index it was in, and when
```

## Bulk parquet downloads (Quant)

Whole parquet files up to the latest session: prices, adjusted prices, delivery, metrics, corporate actions, symbol history, universe, F&O, Greeks, F&O stats, deals, insider trades, SAST, pledges, index membership, unusual activity and quarterly results. Each link request is one call.

```python
c = Client(api_key="tej_live_...")   # Quant
c.bulk_datasets()                     # names, exchanges, first years
c.download("prices_adjusted", year=2025)            # saves ./prices_adjusted_nse_2025.parquet
c.download("prices_history", "data/")               # every year in one file, sorted by symbol
c.download("fo", "data/fo_2026.parquet", year=2026)

import pandas as pd
df = pd.read_parquet(c.bulk_link("delivery", year=2026)["url"])   # link works 15 minutes, no key
```

`download()` writes to a `.part` file beside the target and renames it only when every byte arrived. A download that is cut short is retried, then raises `NetworkError`; a file already at that path is left as it was. If a retry finds the 15-minute link expired, it asks for a new one, which is one more call.

## API reference

| Method | Endpoint | Tier | Returns |
| --- | --- | --- | --- |
| `c.ohlcv(symbol, exchange, from_=None, to=None)` | `GET /v1/ohlcv/{exchange}/{symbol}` | keyless | `list[OHLCV]` |
| `c.snapshot(exchange, date)` | `GET /v1/snapshot/{exchange}?date=` | keyless | `list[SnapshotRow]` |
| `c.actions(symbol)` | `GET /v1/actions/{symbol}` | keyless | `list[Action]` |
| `c.adjusted(symbol, exchange, from_=None, to=None)` | `GET /v1/adjusted/{exchange}/{symbol}` | free key | `list[AdjustedRow]` |
| `c.delivery(symbol, exchange="nse", from_=None, to=None)` | `GET /v1/delivery/{exchange}/{symbol}` | free key | `list[DeliveryRow]` |
| `c.symbols(exchange, symbol=None, isin=None)` | `GET /v1/symbols/{exchange}` | free key | `list[SymbolInterval]` |
| `c.me()` | `GET /v1/me` | free key | `dict` |
| `c.metrics(symbol, exchange, from_=None, to=None)` | `GET /v1/metrics/{exchange}/{symbol}` | retail | `list[MetricsRow]` |
| `c.universe(name, exchange="nse", as_of=None)` | `GET /v1/universe/{name}` | retail | `list[UniverseMember]` |
| `c.batch(symbols, exchange="nse", from_=None, to=None)` | `GET /v1/batch` | retail | `dict[str, list[OHLCV]]` |
| `c.resolve(q, exchange="both", limit=5)` | `GET /v1/resolve` | retail | `list[ResolveHit]` |
| `c.screener(exchange="nse", date=None, universe=None, filters=None, sort=None, order=None, limit=50, offset=0)` | `GET /v1/screener` | retail | `list[ScreenerRow]` |
| `c.fo_chain(symbol, date=None, expiry=None)` | `GET /v1/fo/chain/{symbol}` | retail | `list[FORow]` |
| `c.fo_expiries(symbol, date=None)` | `GET /v1/fo/expiries/{symbol}` | retail | `list[FOExpiry]` |
| `c.fo_futures(symbol, from_=None, to=None)` | `GET /v1/fo/futures/{symbol}` | retail | `list[FORow]` |
| `c.fo_contract(symbol, expiry, strike=None, option_type=None, from_=None, to=None)` | `GET /v1/fo/contract/{symbol}` | retail | `list[FORow]` |
| `c.fo_stats(symbol, from_=None, to=None, expiry=None)` | `GET /v1/fo/stats/{symbol}` | retail | `list[FOStatsRow]` |
| `c.unusual(date=None, signal=None, exchange="nse")` | `GET /v1/unusual/{exchange}` | retail | `list[UnusualRow]` |
| `c.unusual_envelope(date=None, signal=None, exchange="nse")` | same, with `meta["date"]` and `meta["count"]` | retail | `Envelope` |
| `c.unusual_history(symbol, from_=None, to=None, signal=None, exchange="nse")` | `GET /v1/unusual/{exchange}/{symbol}` | retail | `list[UnusualRow]` |
| `c.shareholding(symbol=None, isin=None, from_=None, to=None, quarter_end_only=None, limit=None, offset=None)` | `GET /v1/shareholding` | retail | `list[Shareholding]` |
| `c.shareholding_latest(symbol=None, isin=None, as_of=None, quarter_end_only=None, limit=None, offset=None)` | `GET /v1/shareholding/latest` | retail | `list[Shareholding]` |
| `c.results(symbol=None, *, isin=None, nature=None, period=None, from_=None, to=None, as_of=None, revisions=False, limit=None, offset=None)` | `GET /v1/results` | free key, more on retail and quant | `list[QuarterlyResult]` |
| `c.results_envelope(...)` | same, with `meta["history"]` and `meta["clipped"]` | free key, more on retail and quant | `Envelope` |
| `c.results_latest(symbol=None, *, isin=None, nature=None, as_of=None, limit=None, offset=None)` | `GET /v1/results/latest` | free key for one company, retail for all | `list[QuarterlyResult]` |
| `c.results_latest_envelope(...)` | same, with `meta["truncated"]` and `meta["clipped"]` | free key for one company, retail for all | `Envelope` |
| `c.deals(symbol=None, date=None, from_=None, to=None, type_=None, side=None, client=None, exclude_prop=None, limit=None)` | `GET /v1/deals` | retail | `list[Deal]` |
| `c.insider_trades(symbol=None, date=None, from_=None, to=None, category=None, side=None, mode=None, limit=None)` | `GET /v1/insider` | retail | `list[InsiderTrade]` |
| `c.sast(symbol=None, date=None, from_=None, to=None, limit=None)` | `GET /v1/sast` | retail | `list[SASTDisclosure]` |
| `c.pledges(symbol=None, date=None, from_=None, to=None, limit=None)` | `GET /v1/pledges` | retail | `list[PledgeEvent]` |
| `c.indices()` | `GET /v1/index` | retail | `list[IndexSummary]` |
| `c.index_members(name, date=None)` | `GET /v1/index/{name}` | retail | `list[IndexMember]` |
| `c.index_changes(name, from_=None, to=None, limit=None)` | `GET /v1/index/{name}/changes` | retail | `list[IndexChange]` |
| `c.index_membership(symbol=None, isin=None, limit=None)` | `GET /v1/index/membership` | retail | `list[IndexSpan]` |
| `c.screener_envelope(...)` | same, with `meta["total"]` and `meta["date"]` | retail | `Envelope` |
| `c.bulk_datasets()` | `GET /v1/bulk` | quant | `list[BulkDataset]` |
| `c.bulk_link(name, exchange=None, year=None)` | `GET /v1/bulk/{name}` | quant | `BulkLink` |
| `c.download(name, dest=None, exchange=None, year=None)` | same, then fetches the file | quant | `pathlib.Path` |
| `c.status()` | `GET /v1/status` | keyless | `dict` |
| `c.health()`, `c.ready()` | `GET /health`, `GET /ready` | keyless | `dict` |

Need the response envelope (with `meta`)? Use `c.ohlcv_envelope(...)`, or the `_envelope` variant of any method listed under [Truncated results](#truncated-results), which returns the raw `{"data": [...], "meta": {...}}` dict.

`AsyncClient` exposes the same surface with `await`.

## Configuration

```python
from tej import Client

c = Client(
    base_url="https://api.tejhq.dev",   # override for self-hosted or staging
    api_key=None,                        # tej_live_... from https://tejhq.dev/keys; keyless works for ohlcv, snapshot, actions
    timeout=30.0,                        # seconds
    max_retries=3,                       # exponential backoff on 5xx/429/network; a 429 waits for Retry-After
    user_agent_suffix="my-app/1.0",      # for attribution
    default_headers={"X-My-Header": "hi"},
)
```

## Errors

All errors inherit from `tej.TejError`. The specific subclass tells you what happened:

| Exception | When |
| --- | --- |
| `BadRequestError` | HTTP 400, bad path or query parameter (also raised locally on invalid args before the request goes out, as a plain `ValueError`) |
| `AuthError` | HTTP 401, `key_required` when no key was sent to a gated endpoint, `invalid_key` when the key is malformed, unknown, or revoked |
| `NotFoundError` | HTTP 404 |
| `PlanRequiredError` | HTTP 402, the key's plan is too low for this endpoint or option; Retail or Quant is needed. `ProRequiredError` is a deprecated alias |
| `RateLimitError` | HTTP 429. `error_code` is `quota_exceeded` when the daily quota is used up, raised at once without a retry. `retry_after` is the server's wait in seconds |
| `ServerError` | HTTP 5xx |
| `NetworkError` | DNS, connection, TLS, or timeout failure |
| `TejError` | Anything else |

```python
from tej import Client, PlanRequiredError

try:
    Client(api_key="tej_live_...").results_latest()   # whole market, not on a free key
except PlanRequiredError as e:
    print(e.error_code)  # 'pro_required'
    print(e.request_id)  # tej-api request id from response headers
```

## Why a separate package

[tej-api](https://github.com/tejhq/tej-api) is a Go service. [tej-bazaar](https://github.com/tejhq/tej-bazaar) is the Python ingestion pipeline. This repo is the thin client that anyone can `pip install` without dragging in either, and that releases on its own cadence as the API evolves.

## Coverage

- **NSE bhavcopy + corp actions**: 2010-01-04 to today, ~4,100 trading days, ~7M rows
- **BSE bhavcopy + corp actions**: 2024-07-08 to today (the SEBI CMTS cutover), ~530 days, ~1.2M rows
- **NSE delivery %**: 2010-01-04 to today, from the security-wise delivery position (MTO) file (free key)
- **BSE delivery %**: 2024-07-08 to today, from the gross deliverables file (SCBSEALL) (free key)
- **NSE F&O end of day**: 2010 to today, futures and options (Retail and Quant)
- **NSE shareholding pattern summary**: December 2015 to today, per quarter (Retail and Quant)
- **NSE quarterly results**: as filed, every version kept (free key for the latest period, full history on Quant)
- **Cron refresh**: weekdays 18:30 IST, 21:30 IST retry

Keyless endpoints are served at the Cloudflare edge from pre-rendered JSON, so most requests return in well under a second and repeat requests are cache hits. OHLCV, snapshot, actions and status are limited to 5 requests per 10 seconds per IP, with or without a key. Without a key, the first three also share 500 calls a day per IP; the SDK waits for `Retry-After` on a 429, at most 60 seconds per request. Limits on keyed requests are shared by all keys of an account. Keyed requests bypass the edge cache and carry `X-RateLimit-Limit-Day` and `X-RateLimit-Remaining-Day` headers: 1,000 a day and 300 a minute on a free key.

## License

The SDK code is MIT: use it, fork it, ship it. The licence covers this code only, not the data the API returns. Data use is covered by the [data terms](https://tejhq.dev/data-terms).

## Links

- API docs: [tejhq.dev/docs](https://tejhq.dev/docs)
- OpenAPI spec: [api.tejhq.dev/openapi.yaml](https://api.tejhq.dev/openapi.yaml)
- TypeScript SDK, same surface: [github.com/tejhq/tej-sdk-ts](https://github.com/tejhq/tej-sdk-ts) (`npm install tejhq`)
- Bulk parquet history, to the end of the month before last, free: [huggingface.co/datasets/tejhq/indian-markets](https://huggingface.co/datasets/tejhq/indian-markets)
- Issues: [github.com/tejhq/tej-sdk-py/issues](https://github.com/tejhq/tej-sdk-py/issues)
