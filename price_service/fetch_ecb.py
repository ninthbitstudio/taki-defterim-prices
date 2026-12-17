"""ECB euro foreign exchange reference rates (https://www.ecb.europa.eu/stats/eurofxref/).

Only EUR->USD and EUR->TRY are used. Before 2005 the lira is published as TRL (old lira); TRL / 1,000,000 = TRY.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree

ECB_BASE = "https://www.ecb.europa.eu/stats/eurofxref/"
ECB_DAILY_URL = ECB_BASE + "eurofxref-daily.xml"
ECB_90D_URL = ECB_BASE + "eurofxref-hist-90d.xml"
ECB_HIST_ZIP_URL = ECB_BASE + "eurofxref-hist.zip"

TRL_PER_TRY = Decimal(1_000_000)
MAX_UNZIPPED_BYTES = 30 * 1024 * 1024
HttpGet = Callable[[str], bytes]


class EcbFormatError(Exception):
    """The ECB file does not have the expected structure."""


@dataclass(frozen=True)
class EcbDay:
    """EUR->TRY (TRY per euro) and EUR->USD (USD per euro); None if the ECB published nothing for the day."""

    date: dt.date
    eur_try: Decimal | None
    eur_usd: Decimal | None


def _decimal(text: str | None) -> Decimal | None:
    if text is None:
        return None
    text = text.strip()
    if not text or text.upper() == "N/A":
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def parse_xml(data: bytes) -> list[EcbDay]:
    """Parses eurofxref-daily.xml or eurofxref-hist-90d.xml (ascending by date)."""
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise EcbFormatError("DTD is not allowed")  # no entity expansion tricks
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError as error:
        raise EcbFormatError("xml is not well formed") from error
    days: dict[dt.date, dict[str, Decimal | None]] = {}
    for element in root.iter():
        if not element.tag.endswith("}Cube") and element.tag != "Cube":
            continue
        time_attr = element.get("time")
        if time_attr is None:
            continue
        try:
            day = dt.date.fromisoformat(time_attr)
        except ValueError as error:
            raise EcbFormatError("bad date") from error
        rates: dict[str, Decimal | None] = {}
        for child in element:
            currency = child.get("currency")
            if currency in ("USD", "TRY"):
                rates[currency] = _decimal(child.get("rate"))
        days[day] = rates
    if not days:
        raise EcbFormatError("no rates found")
    return [EcbDay(day, days[day].get("TRY"), days[day].get("USD")) for day in sorted(days)]


def parse_hist_zip(data: bytes) -> list[EcbDay]:
    """Parses eurofxref-hist.zip (CSV). TRY from 2005-01-03; before that TRL / 1,000,000."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
            if len(names) != 1:
                raise EcbFormatError("zip must contain exactly one csv")
            if archive.getinfo(names[0]).file_size > MAX_UNZIPPED_BYTES:
                raise EcbFormatError("csv too large")
            text = archive.read(names[0]).decode("utf-8")
    except zipfile.BadZipFile as error:
        raise EcbFormatError("not a zip file") from error
    reader = csv.DictReader(io.StringIO(text))
    fields = reader.fieldnames or []
    if "Date" not in fields or "USD" not in fields or ("TRY" not in fields and "TRL" not in fields):
        raise EcbFormatError("missing columns")
    days: list[EcbDay] = []
    for row in reader:
        try:
            day = dt.date.fromisoformat((row.get("Date") or "").strip())
        except ValueError as error:
            raise EcbFormatError("bad date") from error
        eur_try = _decimal(row.get("TRY"))
        if eur_try is None:
            trl = _decimal(row.get("TRL"))
            eur_try = None if trl is None else trl / TRL_PER_TRY
        days.append(EcbDay(day, eur_try, _decimal(row.get("USD"))))
    days.sort(key=lambda item: item.date)
    return days


def fetch_recent(http_get: HttpGet) -> list[EcbDay]:
    """The last ~90 days (covers missed runs); the daily file is used if that one is unavailable."""
    try:
        return parse_xml(http_get(ECB_90D_URL))
    except Exception:  # noqa: BLE001 - any failure of the primary file falls back to the daily file
        return parse_xml(http_get(ECB_DAILY_URL))


def fetch_history(http_get: HttpGet) -> list[EcbDay]:
    return parse_hist_zip(http_get(ECB_HIST_ZIP_URL))
