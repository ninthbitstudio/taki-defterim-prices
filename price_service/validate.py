"""Publication checks (sprint-05-design.md 9.2) and a minimal JSON Schema subset validator.

C1  exchange-api USD/TRY vs ECB USD/TRY differ by more than 2 %  -> that day's gold is not published (job succeeds)
C2  a value moved more than 15 % against the previous published day -> NOTHING is published, job fails
C3  value missing, <= 0 or outside a plausible range              -> NOTHING is published, job fails
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

from .model import COLUMNS, GOLD_GRAM_24K, SCHEMA_VERSION, parse_decimal_text

C1_MAX_DEVIATION = Decimal("0.02")
C2_MAX_CHANGE = Decimal("0.15")
XAU_USD_RANGE = (Decimal(500), Decimal(20000))
RATE_RANGE = (Decimal("0.1"), Decimal(1000))
GOLD_RANGE = (Decimal(1), Decimal(1_000_000))


class PublishAbort(Exception):
    """A check failed that must stop the whole run: nothing is published and the job is marked failed."""


def check_range(name: str, value: Decimal | None, bounds: tuple[Decimal, Decimal], day: dt.date) -> None:
    """C3."""
    if value is None or not value.is_finite() or value <= 0:
        raise PublishAbort(f"C3: {name} on {day} is missing or not positive")
    if not bounds[0] <= value <= bounds[1]:
        raise PublishAbort(f"C3: {name} on {day} is outside the plausible range")


def check_change(name: str, new: Decimal, previous: Decimal | None, day: dt.date) -> None:
    """C2. No previous value (first publication) means nothing to compare with."""
    if previous is None or previous <= 0:
        return
    change = abs(new / previous - 1)
    if change > C2_MAX_CHANGE:
        raise PublishAbort(f"C2: {name} on {day} moved more than 15 % against the previous day")


def c1_deviation(exchange_api_usd_try: Decimal, ecb_usd_try: Decimal) -> Decimal:
    """Relative difference of the two USD/TRY values (0.013 = 1.3 %)."""
    return abs(exchange_api_usd_try / ecb_usd_try - 1)


def c1_passes(exchange_api_usd_try: Decimal, ecb_usd_try: Decimal) -> bool:
    if exchange_api_usd_try <= 0 or ecb_usd_try <= 0:
        return False
    return c1_deviation(exchange_api_usd_try, ecb_usd_try) <= C1_MAX_DEVIATION


# ---- schema validation (JSON Schema subset: type, required, properties, items, enum, const, pattern, ...) -------

_TYPES = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
    "null": lambda v: v is None,
}


def schema_errors(instance: object, schema: dict, path: str = "$") -> list[str]:
    """Returns a list of violations (empty = valid). Supports the keywords the v1 schemas use."""
    errors: list[str] = []
    expected = schema.get("type")
    if expected is not None:
        names = expected if isinstance(expected, list) else [expected]
        if not any(_TYPES[name](instance) for name in names):
            return [f"{path}: expected {names}"]
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: expected constant {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: not one of {schema['enum']}")
    if isinstance(instance, str) and "pattern" in schema and not re.search(schema["pattern"], instance):
        errors.append(f"{path}: does not match {schema['pattern']}")
    if isinstance(instance, (int, float)) and not isinstance(instance, bool) and "minimum" in schema:
        if instance < schema["minimum"]:
            errors.append(f"{path}: below minimum")
    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errors.append(f"{path}: missing '{key}'")
        for key, sub in schema.get("properties", {}).items():
            if key in instance:
                errors.extend(schema_errors(instance[key], sub, f"{path}.{key}"))
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: too few items")
        if "items" in schema:
            for index, item in enumerate(instance):
                errors.extend(schema_errors(item, schema["items"], f"{path}[{index}]"))
    return errors


def load_schema(schema_dir: Path, name: str) -> dict:
    return json.loads((schema_dir / name).read_text(encoding="utf-8"))


# ---- checks of the published files (used by CI and `check`) --------------------------------------------------------


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_published(latest_bytes: bytes, history_bytes: bytes, schema_dir: Path) -> list[str]:
    """Structural and consistency problems of latest.json + history/daily.json (empty list = fine)."""
    problems: list[str] = []
    latest = json.loads(latest_bytes)
    history = json.loads(history_bytes)
    problems += schema_errors(latest, load_schema(schema_dir, "latest.schema.json"), "latest")
    problems += schema_errors(history, load_schema(schema_dir, "history-daily.schema.json"), "history")
    if problems:
        return problems
    archive = latest["archive"]
    if archive["sha256"] != sha256_hex(history_bytes):
        problems.append("archive.sha256 does not match history/daily.json")
    if archive["sizeBytes"] != len(history_bytes):
        problems.append("archive.sizeBytes does not match history/daily.json")
    if archive["revision"] != history["revision"]:
        problems.append("archive.revision differs from history revision")
    if history["columns"] != list(COLUMNS):
        problems.append("history columns are not the expected ones")
    previous = ""
    for row in history["rows"]:
        if len(row) != len(COLUMNS):
            problems.append(f"row {row[0]} has the wrong length")
        if row[0] <= previous:
            problems.append(f"row {row[0]} is not in ascending order")
        previous = row[0]
        for column, cell in zip(COLUMNS[1:], row[1:]):
            value = parse_decimal_text(cell)
            if value is not None and (value <= 0 or -value.as_tuple().exponent > 6):
                problems.append(f"row {row[0]} has an invalid {column}")
    if latest["schemaVersion"] != SCHEMA_VERSION:
        problems.append("unexpected schemaVersion")
    if history["rows"] and archive["lastDate"] != history["rows"][-1][0]:
        problems.append("archive.lastDate is not the last row")
    gold_dates = [row[0] for row in history["rows"] if row[COLUMNS.index(GOLD_GRAM_24K)] is not None]
    if gold_dates and archive.get("goldFirstDate") != gold_dates[0]:
        problems.append("archive.goldFirstDate is not the first gold row")
    return problems
