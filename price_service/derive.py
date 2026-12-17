"""Derived values. Published (rounded) inputs are used so anyone can reproduce a number from the published files."""

from __future__ import annotations

from decimal import Decimal

from .model import CTX, GOLD_PLACES, OUNCE_GRAMS, RATE_PLACES


def usd_try(eur_try: Decimal, eur_usd: Decimal) -> Decimal:
    """ECB cross rate: TRY per USD = (TRY per EUR) / (USD per EUR), 6 decimals."""
    return CTX.divide(eur_try, eur_usd).quantize(RATE_PLACES, context=CTX)


def gold_gram_24k(xau_usd: Decimal, published_usd_try: Decimal) -> Decimal:
    """TRY per gram of 24 karat gold = XAU/USD x USD/TRY / 31.1034768, 2 decimals."""
    return CTX.divide(CTX.multiply(xau_usd, published_usd_try), OUNCE_GRAMS).quantize(GOLD_PLACES, context=CTX)
