"""Test helpers: a fake `http_get` (no network ever) and builders for source files."""

from __future__ import annotations

import datetime as dt
import io
import json
import zipfile
from decimal import Decimal
from pathlib import Path

from price_service import build, fetch_ecb, fetch_xau
from price_service.http import SourceError
from price_service.model import Day

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SOURCES = FIXTURES / "sources"
SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schema" / "v1"
NOW = dt.datetime(2026, 12, 17, 15, 41, 7, tzinfo=dt.timezone.utc)


class FakeHttp:
    """Maps exact URLs to bytes; anything else raises SourceError like an unreachable host. Records requests."""

    def __init__(self) -> None:
        self.routes: dict[str, bytes] = {}
        self.requests: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.requests.append(url)
        if url not in self.routes:
            raise SourceError("no route")
        return self.routes[url]

    def add_ecb_90d(self, days: dict[dt.date, tuple[str, str]]) -> None:
        self.routes[fetch_ecb.ECB_90D_URL] = ecb_xml(days)

    def add_ecb_hist(self, csv_text: str) -> None:
        self.routes[fetch_ecb.ECB_HIST_ZIP_URL] = zip_bytes(csv_text)

    def add_xau(self, day: dt.date, xau_usd: str, usd_try: str, *, fallback_only: bool = False) -> None:
        for name, body in (
            ("xau", {"date": day.isoformat(), "xau": {"usd": Decimal(xau_usd), "try": Decimal("1")}}),
            ("usd", {"date": day.isoformat(), "usd": {"try": Decimal(usd_try)}}),
        ):
            text = json.dumps(body, default=str).replace(f'"{xau_usd}"', xau_usd).replace(f'"{usd_try}"', usd_try)
            template = fetch_xau.PAGES_URL if fallback_only else fetch_xau.CDN_URL
            self.routes[template.format(date=day.isoformat(), name=name)] = text.encode()


def ecb_xml(days: dict[dt.date, tuple[str, str]]) -> bytes:
    """days: date -> (TRY per EUR, USD per EUR) in the structure of eurofxref-hist-90d.xml."""
    cubes = "".join(
        f'<Cube time="{day.isoformat()}"><Cube currency="USD" rate="{usd}"/><Cube currency="JPY" rate="1"/>'
        f'<Cube currency="TRY" rate="{try_}"/></Cube>'
        for day, (try_, usd) in sorted(days.items())
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?><gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01" '
        'xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref"><gesmes:subject>Reference rates</gesmes:subject>'
        f"<Cube>{cubes}</Cube></gesmes:Envelope>"
    ).encode()


def zip_bytes(csv_text: str, name: str = "eurofxref-hist.csv") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, csv_text)
    return buffer.getvalue()


def day(iso: str, eur_try: str | None, usd_try: str | None, gold: str | None = None) -> Day:
    return Day(
        dt.date.fromisoformat(iso),
        None if eur_try is None else Decimal(eur_try),
        None if usd_try is None else Decimal(usd_try),
        None if gold is None else Decimal(gold),
    )


def write_archive(public: Path, days: list[Day], revision: int = 1, now: dt.datetime = NOW) -> None:
    """Writes a published state exactly like the service does."""
    build._publish(public, days, revision, now, write_history=True)  # noqa: SLF001 - test helper
