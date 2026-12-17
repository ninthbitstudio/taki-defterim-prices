"""Builds the published files: `public/v1/latest.json` and `public/v1/history/daily.json` (sprint-05-design.md 8).

`update` appends new ECB days (and fills missing gold of the last few days); `backfill` rebuilds everything from the
ECB history. Nothing is written unless every check passed (a failed run leaves the previous files untouched).
"""

from __future__ import annotations

import datetime as dt
import json
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from . import derive, fetch_ecb, fetch_xau, validate
from .model import (
    ARCHIVE_PATH,
    COLUMNS,
    CTX,
    EUR_TRY,
    GOLD_BACKFILL_DAYS,
    GOLD_FIRST_DATE,
    GOLD_OFFSET_DAYS,
    GOLD_GRAM_24K,
    LATEST_PATH,
    QUOTE_SOURCES,
    RATE_PLACES,
    RECENT_DAYS,
    SCHEMA_VERSION,
    USD_TRY,
    Day,
    format_value,
    parse_decimal_text,
    utc_text,
)
from .validate import PublishAbort

HttpGet = Callable[[str], bytes]
DATA_DIR = "v1"
INSTRUMENTS = (EUR_TRY, USD_TRY, GOLD_GRAM_24K)


@dataclass
class Report:
    """What a run did. Warnings are printed as GitHub annotations by the command line wrapper."""

    warnings: list[str] = field(default_factory=list)
    added_days: int = 0
    filled_gold_days: int = 0
    revision: int = 0
    wrote_history: bool = False


# ---- files ---------------------------------------------------------------------------------------------------------


def _data_root(public_dir: Path) -> Path:
    return public_dir / DATA_DIR


def history_text(days: list[Day], revision: int, updated_at: str) -> str:
    """One row per line (append-only diffs), otherwise compact JSON."""
    head = (
        '{"schemaVersion":%d,"updatedAt":%s,"revision":%d,"columns":%s,"rows":[\n'
        % (SCHEMA_VERSION, json.dumps(updated_at), revision, json.dumps(list(COLUMNS), separators=(",", ":")))
    )
    lines = [json.dumps(row_cells(day), separators=(",", ":")) for day in days]
    return head + ",\n".join(lines) + "\n]}\n"


def row_cells(day: Day) -> list[str | None]:
    return [day.date.isoformat()] + [format_value(name, day.value(name)) for name in INSTRUMENTS]


def latest_text(days: list[Day], revision: int, history_bytes: bytes, updated_at: str) -> str:
    quotes = []
    for name in INSTRUMENTS:
        newest = next((d for d in reversed(days) if d.value(name) is not None), None)
        if newest is not None:
            quotes.append(
                {
                    "instrument": name,
                    "date": newest.date.isoformat(),
                    "value": format_value(name, newest.value(name)),
                    "source": QUOTE_SOURCES[name],
                }
            )
    gold_first = next((d.date for d in days if d.gold_gram_24k is not None), None)
    payload = {
        "schemaVersion": SCHEMA_VERSION,
        "updatedAt": updated_at,
        "quotes": quotes,
        "recent": {"columns": list(COLUMNS), "rows": [row_cells(d) for d in days[-RECENT_DAYS:]]},
        "archive": {
            "path": ARCHIVE_PATH,
            "revision": revision,
            "firstDate": days[0].date.isoformat(),
            "lastDate": days[-1].date.isoformat(),
            "goldFirstDate": gold_first.isoformat() if gold_first else None,
            "sha256": validate.sha256_hex(history_bytes),
            "sizeBytes": len(history_bytes),
        },
    }
    return json.dumps(payload, indent=2, ensure_ascii=True) + "\n"


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(temp, path)


@dataclass(frozen=True)
class State:
    days: list[Day]
    revision: int


def load_state(public_dir: Path) -> State | None:
    path = _data_root(public_dir) / ARCHIVE_PATH
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    days = [
        Day(
            dt.date.fromisoformat(row[0]),
            parse_decimal_text(row[1]),
            parse_decimal_text(row[2]),
            parse_decimal_text(row[3]),
        )
        for row in payload["rows"]
    ]
    return State(days, int(payload["revision"]))


def _publish(public_dir: Path, days: list[Day], revision: int, now: dt.datetime, write_history: bool) -> None:
    updated_at = utc_text(now)
    root = _data_root(public_dir)
    history_path = root / ARCHIVE_PATH
    if write_history or not history_path.exists():
        _write_atomic(history_path, history_text(days, revision, updated_at))
    history_bytes = history_path.read_bytes()
    _write_atomic(root / LATEST_PATH, latest_text(days, revision, history_bytes, updated_at))


# ---- one day -------------------------------------------------------------------------------------------------------


def rates_for(ecb: fetch_ecb.EcbDay, previous: Day | None, check_change: bool) -> Day:
    """Rates of one ECB day with C3 (and C2 for incremental runs). Raises PublishAbort."""
    if ecb.eur_try is None or ecb.eur_usd is None:
        raise PublishAbort(f"C3: ECB rates for {ecb.date} are missing")
    validate.check_range(EUR_TRY, ecb.eur_try, validate.RATE_RANGE, ecb.date)
    validate.check_range("eur_usd", ecb.eur_usd, validate.RATE_RANGE, ecb.date)
    eur_try = ecb.eur_try.quantize(RATE_PLACES, context=CTX)
    usd_try = derive.usd_try(ecb.eur_try, ecb.eur_usd)
    validate.check_range(USD_TRY, usd_try, validate.RATE_RANGE, ecb.date)
    if check_change and previous is not None:
        validate.check_change(EUR_TRY, eur_try, previous.eur_try, ecb.date)
        validate.check_change(USD_TRY, usd_try, previous.usd_try, ecb.date)
    return Day(ecb.date, eur_try, usd_try, None)


def gold_for(
    day: Day,
    xau: fetch_xau.XauDay | None,
    previous_gold: Decimal | None,
    report: Report,
    check_change: bool = True,
) -> Decimal | None:
    """Gram gold of one day or None (not available / C1 failed). C2/C3 problems raise PublishAbort."""
    if day.date < GOLD_FIRST_DATE:
        return None
    if xau is None:
        report.warnings.append(f"gold for {day.date} not available from the source; left empty")
        return None
    validate.check_range("xau_usd", xau.xau_usd, validate.XAU_USD_RANGE, day.date)
    assert day.usd_try is not None  # rates_for always sets it
    if not validate.c1_passes(xau.usd_try, day.usd_try):
        report.warnings.append(f"C1: gold for {day.date} not published (USD/TRY sources disagree)")
        return None
    gold = derive.gold_gram_24k(xau.xau_usd, day.usd_try)
    validate.check_range(GOLD_GRAM_24K, gold, validate.GOLD_RANGE, day.date)
    if check_change:
        validate.check_change(GOLD_GRAM_24K, gold, previous_gold, day.date)
    return gold


def _with_gold(day: Day, gold: Decimal | None) -> Day:
    return Day(day.date, day.eur_try, day.usd_try, gold)


def _previous_gold(days: list[Day], index: int) -> Decimal | None:
    return next((d.gold_gram_24k for d in reversed(days[:index]) if d.gold_gram_24k is not None), None)


# ---- update --------------------------------------------------------------------------------------------------------


def update(
    http_get: HttpGet,
    public_dir: Path,
    now: dt.datetime,
    gold_offset_days: int = GOLD_OFFSET_DAYS,
    accept_change_on: dt.date | None = None,
) -> Report:
    """Appends ECB days newer than the archive and retries missing gold of the last days. Raises PublishAbort.

    `accept_change_on`: the one day for which the C2 check (move of more than 15 %) is skipped, after the owner has
    confirmed that a real market move happened. Every other day is still checked.
    """
    state = load_state(public_dir)
    if state is None or not state.days:
        raise PublishAbort("no archive yet: run the backfill workflow first")
    report = Report(revision=state.revision)
    days = list(state.days)

    for ecb in (e for e in fetch_ecb.fetch_recent(http_get) if e.date > days[-1].date):
        days.append(rates_for(ecb, days[-1], check_change=ecb.date != accept_change_on))
        report.added_days += 1

    # Gold for new days and for recent days that still have none (exchange-api publishes late sometimes).
    first_recent = max(0, len(days) - GOLD_BACKFILL_DAYS)
    for index in range(first_recent, len(days)):
        day = days[index]
        if day.gold_gram_24k is not None or day.date < GOLD_FIRST_DATE:
            continue
        xau = fetch_xau.fetch_day(http_get, day.date + dt.timedelta(days=gold_offset_days))
        gold = gold_for(day, xau, _previous_gold(days, index), report, check_change=day.date != accept_change_on)
        if gold is not None:
            days[index] = _with_gold(day, gold)
            if index < len(state.days):
                report.filled_gold_days += 1

    changed = report.added_days > 0 or report.filled_gold_days > 0
    _publish(public_dir, days, state.revision, now, write_history=changed)
    report.wrote_history = changed
    return report


# ---- backfill ------------------------------------------------------------------------------------------------------


def backfill(
    http_get: HttpGet,
    public_dir: Path,
    now: dt.datetime,
    gold_offset_days: int = GOLD_OFFSET_DAYS,
    workers: int = 8,
) -> Report:
    """Rebuilds the whole archive from the ECB history. Historic ECB moves (e.g. 2001) are not C2-checked."""
    report = Report()
    ecb_days = [e for e in fetch_ecb.fetch_history(http_get) if e.eur_try is not None and e.eur_usd is not None]
    if not ecb_days:
        raise PublishAbort("C3: the ECB history has no usable rates")
    days = [rates_for(e, None, check_change=False) for e in ecb_days]

    gold_indexes = [i for i, d in enumerate(days) if d.date >= GOLD_FIRST_DATE]

    def load(index: int) -> fetch_xau.XauDay | None:
        return fetch_xau.fetch_day(http_get, days[index].date + dt.timedelta(days=gold_offset_days))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        xau_days = list(pool.map(load, gold_indexes))
    last_gold: Decimal | None = None
    for index, xau in zip(gold_indexes, xau_days):
        day = days[index]
        try:
            gold = gold_for(day, xau, last_gold, report)
        except PublishAbort as problem:
            # One bad gold value must not block the whole rebuild; the day simply has no gold.
            report.warnings.append(f"{problem}; gold left empty")
            gold = None
        if gold is not None:
            days[index] = _with_gold(day, gold)
            last_gold = gold

    previous = load_state(public_dir)
    revision = 1
    if previous is not None:
        same = [row_cells(d) for d in previous.days] == [row_cells(d) for d in days]
        revision = previous.revision if same else previous.revision + 1
    report.revision = revision
    report.added_days = len(days)
    report.wrote_history = True
    _publish(public_dir, days, revision, now, write_history=True)
    return report
