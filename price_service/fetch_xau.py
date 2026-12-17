"""Ounce gold price and a USD/TRY cross-check value from fawazahmed0/exchange-api (CC0).

Project: https://github.com/fawazahmed0/exchange-api . One file per day and currency:
`xau.min.json` -> {"date": ..., "xau": {"usd": <USD per XAU>}}, `usd.min.json` -> {"usd": {"try": <TRY per USD>}}.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

CDN_URL = "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@{date}/v1/currencies/{name}.min.json"
PAGES_URL = "https://{date}.currency-api.pages.dev/v1/currencies/{name}.min.json"
HttpGet = Callable[[str], bytes]


@dataclass(frozen=True)
class XauDay:
    """XAU/USD and the source's own USD/TRY for one file date. Values are not validated here."""

    file_date: dt.date
    xau_usd: Decimal
    usd_try: Decimal


def _read(http_get: HttpGet, day: dt.date, name: str) -> dict | None:
    """Tries the CDN, then the pages.dev mirror; None if neither works or the content is not the right day."""
    for template in (CDN_URL, PAGES_URL):
        try:
            payload = json.loads(
                http_get(template.format(date=day.isoformat(), name=name)), parse_float=Decimal, parse_int=Decimal
            )
        except Exception:  # noqa: BLE001 - unreadable source: try the next address
            continue
        if isinstance(payload, dict) and payload.get("date") in (None, day.isoformat()):
            return payload
    return None


def _number(payload: dict | None, group: str, key: str) -> Decimal | None:
    value = (payload or {}).get(group)
    value = value.get(key) if isinstance(value, dict) else None
    return value if isinstance(value, Decimal) else None


def fetch_day(http_get: HttpGet, day: dt.date) -> XauDay | None:
    """None means "gold not available for this day" (the day's gold stays empty and is retried later)."""
    xau_usd = _number(_read(http_get, day, "xau"), "xau", "usd")
    usd_try = _number(_read(http_get, day, "usd"), "usd", "try")
    if xau_usd is None or usd_try is None:
        return None
    return XauDay(day, xau_usd, usd_try)
