"""Python SDK for `tej-api <https://api.tejhq.dev>`_.

Zero runtime dependencies. Sync + async clients with identical surface.

Quick start::

    from tej import Client

    c = Client()
    rows = c.ohlcv("RELIANCE", "nse", "2025-01-01", "2025-01-31")
    print(len(rows))

Async::

    import asyncio
    from tej import AsyncClient

    async def main():
        async with AsyncClient() as c:
            return await c.ohlcv("RELIANCE", "nse", "2025-01-01", "2025-01-31")

    asyncio.run(main())
"""

from ._version import __version__
from .async_client import AsyncClient
from .client import Client
from .exceptions import (
    AuthError,
    BadRequestError,
    NetworkError,
    NotFoundError,
    PlanRequiredError,
    ProRequiredError,
    RateLimitError,
    ServerError,
    TejError,
    TruncatedWarning,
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
    Exchange,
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

__all__ = [
    "__version__",
    "Action",
    "AdjustedRow",
    "AsyncClient",
    "BulkDataset",
    "BulkLink",
    "Deal",
    "DeliveryRow",
    "AuthError",
    "BadRequestError",
    "Client",
    "Envelope",
    "Exchange",
    "FOExpiry",
    "FORow",
    "FOStatsRow",
    "IndexChange",
    "IndexMember",
    "IndexSpan",
    "IndexSummary",
    "InsiderTrade",
    "MetricsRow",
    "NetworkError",
    "NotFoundError",
    "OHLCV",
    "PlanRequiredError",
    "PledgeEvent",
    "ProRequiredError",
    "QuarterlyResult",
    "RateLimitError",
    "ResolveHit",
    "SASTDisclosure",
    "ScreenerRow",
    "ServerError",
    "Shareholding",
    "SnapshotRow",
    "SymbolInterval",
    "TejError",
    "TruncatedWarning",
    "UniverseMember",
    "UnusualRow",
]
