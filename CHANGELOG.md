# Changelog

## 0.11.3

- Documentation only: bulk parquet downloads are part of the Quant plan. Accounts on Retail before 27 December 2026 keep them. No code changes.

## 0.11.2

- Documentation only: new package description, keywords and README introduction. No code changes.

## 0.11.1

- Fixed: `download()` saved a file that was cut short as if it were complete. It now checks the byte count, retries, raises `NetworkError` if the file is still incomplete, and leaves a file already at that path untouched. A retry gets a new link when the old one has expired.
- Fixed: a 429 now waits for the server's `Retry-After`, at most 60 seconds per request, within `max_retries`. When the daily quota is used up `RateLimitError` is raised at once with the server's message. `RateLimitError.retry_after` is new.
- List methods and `screener()` now issue `TruncatedWarning` when more rows match than were returned. No warning when you pass a smaller `limit` or an `offset`.
- `shareholding_envelope()`, `shareholding_latest_envelope()`, `deals_envelope()`, `insider_trades_envelope()`, `sast_envelope()`, `pledges_envelope()`, `index_changes_envelope()` and `index_membership_envelope()` on both clients, with `meta["truncated"]`.

## 0.11.0

- NSE quarterly results: `results()`, `results_envelope()`, `results_latest()` and `results_latest_envelope()` on both clients. The envelope methods return `meta`, so you can page on `truncated` and see `clipped` and `hint`. A Free key gets the latest reported period of one company, Retail the last 4 period ends and the whole market's latest, Quant full history, `as_of` and `revisions=True`. Values are as filed; `flags` marks suspicious ones.
- `QuarterlyResult` model.
- `PlanRequiredError` for HTTP 402. `ProRequiredError` is now a deprecated alias of the same class, so existing `except` clauses still work; the class name string is now `PlanRequiredError`. `error_code` stays `pro_required`.
- Docs: the paid plans are Retail and Quant. Pro is retired.

## 0.10.0

- NSE disclosures, Retail and Pro: `deals()` (bulk and block deals since 2010), `insider_trades()` (SEBI PIT Reg 7 since December 2015), `sast()` (SAST Reg 29) and `pledges()` (SAST Reg 31 promoter pledges) on both clients.
- NSE index membership, Retail and Pro: `indices()`, `index_members(name, date=None)`, `index_changes(name, from_=None, to=None)` and `index_membership(symbol=None, isin=None)`.
- `status()`: pipeline freshness from `/v1/status`, keyless.
- `Deal`, `InsiderTrade`, `SASTDisclosure`, `PledgeEvent`, `IndexSummary`, `IndexMember`, `IndexChange` and `IndexSpan` models.
- Docs: metrics, universe, batch, resolve and screener need a Retail or Pro key, not only Pro.

## 0.9.0

- NSE shareholding pattern summaries since December 2015, Retail and Pro: `shareholding()` and `shareholding_latest()` on both clients. `shareholding_latest(as_of=...)` keeps only filings submitted by that date.
- `Shareholding` model.

## 0.8.0

- Bulk parquet downloads, Retail and Pro: `bulk_datasets()`, `bulk_link()` and `download()` on both clients. `download("prices_adjusted", year=2025)` saves the whole file up to the latest session; the link itself needs no key and lasts 15 minutes.
- `BulkDataset` and `BulkLink` models.

## 0.7.0

- `FORow` gains `iv`, `delta`, `gamma`, `theta`, `vega` (options that traded that day), returned by `fo_chain()` and `fo_contract()`.
- `FOStatsRow` gains `atm_iv` and `iv_skew`.

## 0.6.0

- `fo_stats()`: daily F&O figures per expiry (put-call ratio by OI and volume, max pain, futures buildup, basis, rollover %) since 2010. Retail and Pro.
- Unusual activity, NSE, Retail and Pro: `unusual()` and `unusual_envelope()` for one day, strongest first, and `unusual_history()` for one stock since 2010. Signals: volume, move, gap, delivery, fut_oi, high_52w, low_52w.
- `FOStatsRow` and `UnusualRow` models.

## 0.5.0

- F&O (NSE futures and options, end of day, since 2010), Retail and Pro: `fo_chain()`, `fo_chain_envelope()`, `fo_expiries()`, `fo_futures()`, `fo_contract()` on both clients.
- `FORow` and `FOExpiry` models.

## 0.4.0

- `delivery()` on both clients: NSE delivery quantity and % per day since 2010. Free key.
- `DeliveryRow` model.

## 0.3.0

- `screener()` and `screener_envelope()` on both clients: cross-sectional filters on the metrics tree, point-in-time universe restriction, sort and paging. Pro tier.
- `ScreenerRow` model.

## 0.2.0

- Free key endpoints: `adjusted()`, `symbols()`, `me()`.
- Pro endpoints: `metrics()`, `universe()`, `batch()`, `resolve()`.
- `AuthError` for HTTP 401 with `error_code` `key_required` or `invalid_key`.
- PEP 604 unions throughout, mypy target 3.10.

## 0.1.0

- First release: `ohlcv()`, `snapshot()`, `actions()`, sync and async clients, zero runtime dependencies.
