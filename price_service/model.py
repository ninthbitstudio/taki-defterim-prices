"""Constants and small value types shared by all modules. Standard library only."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal

SCHEMA_VERSION = 1

# One ounce (troy) in grams; gram gold = XAU/USD x USD/TRY / OUNCE_GRAMS.
OUNCE_GRAMS = Decimal("31.1034768")

# Calculations use a wide context so no intermediate rounding happens; rounding is HALF_EVEN, only when publishing.
CTX = Context(prec=40, rounding=ROUND_HALF_EVEN)
RATE_PLACES = Decimal("0.000001")  # exchange rates: 6 decimals
GOLD_PLACES = Decimal("0.01")  # gram gold: 2 decimals

EUR_TRY = "eur_try"
USD_TRY = "usd_try"
GOLD_GRAM_24K = "gold_gram_24k"
COLUMNS = ("date", EUR_TRY, USD_TRY, GOLD_GRAM_24K)

SOURCE_ECB = "ecb"
SOURCE_GOLD = "ecb+exchange_api"
QUOTE_SOURCES = {EUR_TRY: SOURCE_ECB, USD_TRY: SOURCE_ECB, GOLD_GRAM_24K: SOURCE_GOLD}

# exchange-api starts on 2024-03-02 (2024-03-01 does not exist). Gold before this date is never published.
GOLD_FIRST_DATE = dt.date(2024, 3, 2)

ARCHIVE_PATH = "history/daily.json"
LATEST_PATH = "latest.json"
RECENT_DAYS = 31  # ECB business days repeated inside latest.json
# exchange-api file date minus ECB date (0 = the file of the same day). One value for `update` and `backfill`; change it
# here only if the backtest-alignment workflow shows that the D+1 file matches the ECB rate better.
GOLD_OFFSET_DAYS = 0
GOLD_BACKFILL_DAYS = 7  # a missing gold value of the last N published days is retried on every run


@dataclass(frozen=True)
class Day:
    """One ECB business day. A missing value is None (gold before 2024-03-02 or a failed cross check)."""

    date: dt.date
    eur_try: Decimal | None
    usd_try: Decimal | None
    gold_gram_24k: Decimal | None

    def value(self, instrument: str) -> Decimal | None:
        return {EUR_TRY: self.eur_try, USD_TRY: self.usd_try, GOLD_GRAM_24K: self.gold_gram_24k}[instrument]


def format_rate(value: Decimal) -> str:
    """Exchange rate as plain decimal text without trailing zeros ('54.8929')."""
    text = format(value.quantize(RATE_PLACES), "f")
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return text


def format_gold(value: Decimal) -> str:
    """Gram gold as plain decimal text with exactly two decimals ('6029.21')."""
    return format(value.quantize(GOLD_PLACES), "f")


def format_value(instrument: str, value: Decimal | None) -> str | None:
    if value is None:
        return None
    return format_gold(value) if instrument == GOLD_GRAM_24K else format_rate(value)


def parse_decimal_text(text: str | None) -> Decimal | None:
    """Reads a published decimal string; None for null."""
    return None if text is None else Decimal(text)


def utc_text(moment: dt.datetime) -> str:
    """ISO-8601 UTC with seconds and trailing Z ('2026-12-17T15:41:07Z')."""
    return moment.astimezone(dt.timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
