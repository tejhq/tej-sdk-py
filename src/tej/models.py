"""Row schemas for tej-api responses.

These are `TypedDict`s rather than dataclasses so that values returned by the
SDK are plain `dict`s, usable directly with `polars.DataFrame(rows)`,
`pandas.DataFrame(rows)`, or any other tabular library, without an extra
conversion step.

All date fields are strings formatted as ``YYYY-MM-DD`` (matching the API's
``format: date`` declaration). Parse with ``datetime.date.fromisoformat`` or
``polars.col("date").str.to_date()`` if you need a date object.
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

Exchange = Literal["nse", "bse", "NSE", "BSE"]


class OHLCV(TypedDict):
    date: str
    open: float
    high: float
    low: float
    close: float
    last: float
    prev_close: float
    volume: int
    turnover: float
    trades: int


class SnapshotRow(TypedDict):
    symbol: str
    series: str
    isin: str
    name: str
    open: float
    high: float
    low: float
    close: float
    last: float
    prev_close: float
    volume: int
    turnover: float
    trades: int


class Action(TypedDict, total=False):
    exchange: str
    symbol: str
    isin: str
    company: str
    ex_date: str
    record_date: str | None
    type: str
    ratio_num: int | None
    ratio_den: int | None
    cash_amount: float | None
    face_value_from: float | None
    face_value_to: float | None
    raw_subject: str


class AdjustedRow(TypedDict):
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: int
    turnover: float
    adj_factor_cumulative: float
    adj_close: float


class DeliveryRow(TypedDict):
    date: str
    volume: int
    delivery_qty: int
    delivery_pct: float


class FORow(TypedDict):
    """One F&O contract on one day. ``strike``/``option_type`` are None for
    futures; ``underlying``/``lot_size`` are None before 2024-07-08.
    ``iv`` and the Greeks are set on options that traded that day: Black-76
    on the same-expiry forward, delta and gamma against the forward, theta
    per calendar day, vega per volatility point."""

    date: str
    instrument: str
    expiry: str
    strike: float | None
    option_type: str | None
    open: float
    high: float
    low: float
    close: float
    settle_price: float
    contracts: int
    turnover: float
    open_interest: int
    oi_change: int
    underlying: float | None
    lot_size: int | None
    iv: float | None
    delta: float | None
    gamma: float | None
    theta: float | None
    vega: float | None


class FOExpiry(TypedDict):
    expiry: str
    instrument: str
    contracts: int
    open_interest: int
    strikes: int


class FOStatsRow(TypedDict):
    """Daily F&O figures for one symbol and expiry, computed by TejHQ.

    Option fields are None for an expiry with only futures, and futures
    fields are None for a weekly expiry with only options. ``buildup`` is
    one of long_buildup, short_buildup, short_covering, long_unwinding.
    """

    date: str
    kind: str
    expiry: str
    is_nearest: bool
    ce_oi: int | None
    pe_oi: int | None
    ce_oi_change: int | None
    pe_oi_change: int | None
    ce_contracts: int | None
    pe_contracts: int | None
    pcr_oi: float | None
    pcr_volume: float | None
    max_pain: float | None
    strikes: int | None
    fut_settle: float | None
    fut_settle_change: float | None
    fut_oi: int | None
    fut_oi_change: int | None
    fut_contracts: int | None
    buildup: str | None
    underlying: float | None
    basis: float | None
    rollover_pct: float | None
    atm_iv: float | None
    iv_skew: float | None


class UnusualRow(TypedDict):
    """One stock doing something far outside its own recent normal on a day.

    ``value`` is what happened, ``normal`` what is usual for the stock and
    ``z`` the distance in standard deviations.
    """

    date: str
    symbol: str
    isin: str | None
    signal: str
    value: float | None
    normal: float | None
    z: float | None
    close: float | None
    ret_1d: float | None
    volume_ratio: float | None
    turnover: float | None


class Shareholding(TypedDict):
    """One NSE shareholding pattern summary for a symbol and ``period_end``.

    ``submitted_on`` is the point-in-time date. Values are the latest
    revision; ``is_revised`` flags rows changed after first filing.
    """

    symbol: str
    isin: str | None
    isin_reported: str | None
    company: str | None
    period_end: str
    is_quarter_end: bool
    broadcast_at: str | None
    submitted_on: str
    promoter_pct: float | None
    public_pct: float | None
    dr_pct: float | None
    employee_trust_pct: float | None
    is_revised: bool
    revised_on: str | None
    revision_remark: str | None
    record_id: str
    xbrl_url: str | None
    source: str


class QuarterlyResult(TypedDict):
    """One period of one NSE results filing.

    Values are as filed and nothing is corrected; ``flags`` marks suspicious
    ones. Any number can be ``None``. Amounts are full rupees, EPS and face
    value rupees per share, ratios fractions (0.0111 is 1.11%).
    ``broadcast_at`` (IST) is the point-in-time date.
    ``pat_attributable_to_owners`` is ``None`` when ``flags`` has
    ``owners_pat_zero``.
    """

    isin: str
    isin_reported: str | None
    symbol: str
    company: str | None
    nature: Literal["consolidated", "standalone"]
    format: Literal["indas", "bank", "nbfc", "nonindas"]
    period_start: str | None
    period_end: str
    period_months: int | None
    is_reporting_period: bool
    audited: bool | None
    broadcast_at: str | None
    is_revision: bool
    revenue_from_operations: float | None
    other_income: float | None
    total_income: float | None
    total_expenses: float | None
    finance_costs: float | None
    depreciation: float | None
    exceptional_items: float | None
    profit_before_tax: float | None
    tax_expense: float | None
    profit_after_tax: float | None
    pat_attributable_to_owners: float | None
    basic_eps: float | None
    diluted_eps: float | None
    paid_up_equity_capital: float | None
    face_value: float | None
    interest_earned: float | None
    interest_expended: float | None
    operating_profit_before_provisions: float | None
    provisions: float | None
    impairment_on_financial_instruments: float | None
    gross_npa: float | None
    net_npa: float | None
    gross_npa_ratio: float | None
    net_npa_ratio: float | None
    cet1_ratio: float | None
    additional_tier1_ratio: float | None
    return_on_assets: float | None
    flags: list[str]
    xbrl_url: str | None


class Deal(TypedDict):
    """One NSE bulk or block deal. ``is_prop`` marks known prop and HFT clients."""

    date: str
    symbol: str
    isin: str | None
    deal_type: Literal["bulk", "block"]
    client: str
    client_norm: str | None
    side: Literal["BUY", "SELL"]
    qty: int
    price: float
    value: float | None
    remarks: str | None
    is_prop: bool


class InsiderTrade(TypedDict):
    """One SEBI PIT Reg 7 insider transaction. ``broadcast_at`` is IST."""

    broadcast_at: str
    symbol: str
    isin: str | None
    person: str | None
    category: str | None
    security_type: str | None
    txn_type: str | None
    side: str | None
    mode: str | None
    qty: int | None
    value: float | None
    price: float | None
    pre_qty: int | None
    pre_pct: float | None
    post_qty: int | None
    post_pct: float | None
    trade_from: str | None
    trade_to: str | None
    intimated_on: str | None
    exchange: str | None
    filing_id: str | None
    record_id: str | None
    submission: str | None
    source: str | None


class SASTDisclosure(TypedDict):
    """One SAST Reg 29 acquisition or sale disclosure. ``source`` is reg29 or sdd."""

    broadcast_at: str
    symbol: str
    isin: str | None
    acquirer: str | None
    is_promoter: bool | None
    regulation: str | None
    mode: str | None
    side: str | None
    qty: int | None
    pct: float | None
    post_qty: int | None
    post_pct: float | None
    trade_from: str | None
    trade_to: str | None
    filing_id: str | None
    source: str | None


class PledgeEvent(TypedDict):
    """One SAST Reg 31 promoter pledge or encumbrance event."""

    broadcast_at: str
    symbol: str
    isin: str | None
    promoter: str | None
    lender: str | None
    event: str | None
    encumbrance_type: str | None
    qty: int | None
    pre_pct: float | None
    post_pct: float | None
    event_date: str | None
    filing_id: str | None


class IndexSummary(TypedDict):
    """One NSE index with its size today, first date of history and validation totals."""

    index: str
    slug: str
    size: int
    history_from: str
    validation_captures: int
    validation_matched: int
    validation_expected: int
    validation_rate: float | None
    note: str | None


class IndexMember(TypedDict):
    """One constituent on a date. ``valid_to`` is inclusive, ``None`` while still a member."""

    symbol: str
    isin: str | None
    valid_from: str
    valid_to: str | None


class IndexChange(TypedDict):
    """One inclusion (``in``) or exclusion (``out``), effective on ``date``."""

    date: str
    action: Literal["in", "out"]
    symbol: str
    isin: str | None


class IndexSpan(TypedDict):
    """One continuous stretch of a stock in an index under one symbol and ISIN."""

    index: str
    symbol: str
    isin: str | None
    valid_from: str
    valid_to: str | None


class SymbolInterval(TypedDict):
    isin: str
    symbol: str
    valid_from: str
    valid_to: str
    trading_days: int


class MetricsRow(TypedDict):
    date: str
    isin: str
    adj_close: float
    ret_1d: float | None
    ret_5d: float | None
    ret_21d: float | None
    ret_63d: float | None
    ret_126d: float | None
    ret_252d: float | None
    ret_ytd: float | None
    high_52w: float | None
    low_52w: float | None
    pct_off_52w_high: float | None
    pct_off_52w_low: float | None
    avg_vol_20d: float | None
    avg_vol_60d: float | None
    avg_turnover_20d: float | None


class ScreenerRow(MetricsRow):
    """One instrument on one day with its metrics, from ``/v1/screener``."""

    symbol: str


class UniverseMember(TypedDict):
    rank: int
    symbol: str
    isin: str
    name: str
    avg_turnover_63d: float


class ResolveHit(TypedDict, total=False):
    exchange: str
    symbol: str
    isin: str
    name: str
    score: float
    matched_on: Literal["symbol", "former_symbol", "name", "symbol_prefix", "name_prefix", "fuzzy"]
    former_symbols: list[str]


class BulkDataset(TypedDict, total=False):
    name: str
    description: str
    exchanges: list[str]
    first_year: dict[str, int]


class BulkLink(TypedDict, total=False):
    url: str
    expires_at: str
    bytes: int
    updated_at: str
    format: str
    dataset: str
    exchange: str
    year: int
    file: str


class Envelope(TypedDict, total=False):
    data: list[dict[str, Any]]
    meta: dict[str, Any]


__all__ = [
    "Action",
    "Envelope",
    "Exchange",
    "OHLCV",
    "SnapshotRow",
]
