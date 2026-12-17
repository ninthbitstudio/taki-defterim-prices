"""Command line: `python -m price_service update|backfill|check|backtest` (run from the repository root).

Network calls happen only in update, backfill and backtest, and only through price_service.http.http_get.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

from . import backtest, build, validate
from .fetch_ecb import EcbFormatError
from .http import SourceError, http_get
from .model import ARCHIVE_PATH, LATEST_PATH

ROOT = Path(__file__).resolve().parent.parent


def _annotate(report: build.Report) -> None:
    for warning in report.warnings:
        print(f"::warning::{warning}")
    print(
        f"added_days={report.added_days} filled_gold_days={report.filled_gold_days} "
        f"revision={report.revision} wrote_history={report.wrote_history}"
    )


def _iso_date(text: str) -> dt.date:
    """Strict YYYY-MM-DD (the value comes from a workflow input)."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise argparse.ArgumentTypeError("expected YYYY-MM-DD")
    try:
        return dt.date.fromisoformat(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError("not a valid date") from error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="price_service")
    parser.add_argument("command", choices=["update", "backfill", "check", "backtest"])
    parser.add_argument("--public", default="public", type=Path, help="published directory (default: public)")
    parser.add_argument(
        "--accept-change-on",
        default=None,
        type=_iso_date,
        metavar="YYYY-MM-DD",
        help="update only: skip the C2 check (move > 15 %%) for this one day after a confirmed real market move",
    )
    args = parser.parse_args(argv)
    if args.accept_change_on is not None and args.command != "update":
        parser.error("--accept-change-on is only valid for update")
    now = dt.datetime.now(dt.timezone.utc)
    try:
        if args.command == "update":
            _annotate(build.update(http_get, args.public, now, accept_change_on=args.accept_change_on))
        elif args.command == "backfill":
            _annotate(build.backfill(http_get, args.public, now))
        elif args.command == "backtest":
            print(backtest.report_text(backtest.run(http_get)))
        else:
            root = args.public / build.DATA_DIR
            problems = validate.check_published(
                (root / LATEST_PATH).read_bytes(), (root / ARCHIVE_PATH).read_bytes(), ROOT / "schema" / "v1"
            )
            for problem in problems:
                print(f"::error::{problem}")
            return 1 if problems else 0
    except validate.PublishAbort as abort:
        print(f"::error::{abort}")
        return 1
    except EcbFormatError:
        print("::error::the ECB file has an unexpected structure")
        return 1
    except SourceError as error:
        print(f"::error::source unavailable: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
