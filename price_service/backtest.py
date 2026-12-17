"""One-off measurement for the exchange-api date alignment (sprint-05-design.md 9.2).

For every ECB business day D since 2024-03-04 the C1 deviation (exchange-api USD/TRY vs ECB USD/TRY) is computed with
the exchange-api file of D and of D+1. The alignment with the smaller distribution wins; the C1 threshold is chosen
from the 99.9th percentile. Needs network access: run it from the `backtest-alignment` workflow only.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from . import derive, fetch_ecb, fetch_xau, validate
from .model import GOLD_FIRST_DATE

HttpGet = Callable[[str], bytes]
OFFSETS = (0, 1)


def percentile(sorted_values: list[Decimal], fraction: float) -> Decimal:
    index = min(len(sorted_values) - 1, max(0, int(round(fraction * (len(sorted_values) - 1)))))
    return sorted_values[index]


def summarize(deviations: list[Decimal]) -> dict:
    ordered = sorted(deviations)
    if not ordered:
        return {"count": 0}
    return {
        "count": len(ordered),
        "median": str(percentile(ordered, 0.5)),
        "p99": str(percentile(ordered, 0.99)),
        "p999": str(percentile(ordered, 0.999)),
        "max": str(ordered[-1]),
        "above_2_percent": sum(1 for value in ordered if value > validate.C1_MAX_DEVIATION),
    }


def run(http_get: HttpGet, workers: int = 8) -> dict:
    ecb = [e for e in fetch_ecb.fetch_history(http_get) if e.date >= GOLD_FIRST_DATE]
    ecb = [e for e in ecb if e.eur_try is not None and e.eur_usd is not None]
    dates = sorted({e.date + dt.timedelta(days=offset) for e in ecb for offset in OFFSETS})
    with ThreadPoolExecutor(max_workers=workers) as pool:
        fetched = dict(zip(dates, pool.map(lambda day: fetch_xau.fetch_day(http_get, day), dates)))
    result: dict = {"days": len(ecb), "offsets": {}}
    for offset in OFFSETS:
        deviations: list[Decimal] = []
        for e in ecb:
            xau = fetched.get(e.date + dt.timedelta(days=offset))
            if xau is None:
                continue
            deviations.append(validate.c1_deviation(xau.usd_try, derive.usd_try(e.eur_try, e.eur_usd)))
        result["offsets"][f"D+{offset}"] = summarize(deviations)
    return result


def report_text(result: dict) -> str:
    return json.dumps(result, indent=2, sort_keys=True)
