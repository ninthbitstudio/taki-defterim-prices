"""Regenerates the service-output example files that the Android client tests also read (KK5.8.4).

Run from tools/price-service:  python -I -c "import sys; sys.path.insert(0, '.'); from tests import regenerate_fixtures as r; r.main()"
`tests/test_fixtures.py` fails if the committed files differ from what this module produces.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import tempfile
from pathlib import Path

from price_service import build

from .support import FIXTURES, day

UPDATED = dt.datetime(2026, 12, 17, 10, 30, 0, tzinfo=dt.timezone.utc)

# Test archive of KK5.5.2-5.5.4: 14.06.2018 is priced; 15, 16, 17.06.2018 and everything up to 26.06.2018 is not.
ARCHIVE_DAYS = [
    day("1999-01-04", "0.33", "0.280000", None),
    day("2018-06-13", "5.4400", "4.600000", None),
    day("2018-06-14", "5.4500", "4.650000", None),
    day("2018-06-26", "5.3800", "4.520000", None),
    day("2024-03-04", "34.0000", "31.363636", "2130.00"),
    day("2026-12-14", "54.6500", "51.025723", "6000.00"),
    day("2026-12-15", "54.7700", "51.235480", "6015.50"),
    day("2026-12-16", "54.8929", "51.282605", "6029.21"),
]


def _write(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8", newline="\n")


def build_all(target: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        public = Path(tmp)
        build._publish(public, ARCHIVE_DAYS, 1, UPDATED, write_history=True)  # noqa: SLF001
        root = public / "v1"
        (target / "history_daily_valid.json").write_bytes((root / "history/daily.json").read_bytes())
        latest_bytes = (root / "latest.json").read_bytes()
    (target / "latest_valid.json").write_bytes(latest_bytes)
    latest = json.loads(latest_bytes)

    def variant(name: str, change) -> None:
        copy_ = copy.deepcopy(latest)
        change(copy_)
        _write(target / name, copy_)

    variant("latest_schema_v2.json", lambda d: d.update(schemaVersion=2))
    variant("latest_missing_updated_at.json", lambda d: d.pop("updatedAt"))
    variant("latest_bad_updated_at.json", lambda d: d.update(updatedAt="yesterday"))

    def non_positive(d: dict) -> None:
        for quote in d["quotes"]:
            if quote["instrument"] == "usd_try":
                quote["value"] = "0"
            if quote["instrument"] == "eur_try":
                quote["value"] = "-54.8929"

    variant("latest_non_positive_values.json", non_positive)

    def missing_gold(d: dict) -> None:
        d["quotes"] = [q for q in d["quotes"] if q["instrument"] != "gold_gram_24k"]

    variant("latest_missing_gold.json", missing_gold)

    def odd_values(d: dict) -> None:
        d["quotes"][0]["value"] = "1.1234567"  # more than 6 decimals: that instrument is skipped
        d["quotes"][1]["value"] = 51.28  # a number instead of a string: skipped
        d["quotes"].append({"instrument": "silver_gram", "date": "2026-12-16", "value": "70", "source": "x"})
        d["somethingNew"] = {"ignored": True}

    variant("latest_odd_values_and_unknown_fields.json", odd_values)
    variant("latest_wrong_archive_sha.json", lambda d: d["archive"].update(sha256="0" * 64))
    variant("latest_unsafe_archive_path.json", lambda d: d["archive"].update(path="//evil.example/x.json"))
    (target / "latest_malformed.json").write_text(
        latest_bytes.decode("utf-8")[:120], encoding="utf-8", newline="\n"
    )
    (target / "latest_not_an_object.json").write_text("[1, 2, 3]\n", encoding="utf-8", newline="\n")


def main() -> None:
    build_all(FIXTURES)
