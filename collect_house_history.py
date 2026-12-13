"""Fetch Polymarket House odds history; write data/house_odds_history.json (.csv optional)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from polymarket import (
    DEFAULT_BUCKET_SECONDS,
    DEFAULT_END,
    DEFAULT_START,
    PolymarketDataError,
    collect_history,
    write_csv,
)

ET = ZoneInfo("America/New_York")


def parse_when(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=ET)
    return dt.astimezone(ET)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect Polymarket.com House price history for current project districts.",
    )
    parser.add_argument(
        "--out",
        "-o",
        type=Path,
        default=Path("data/house_odds_history.json"),
    )
    parser.add_argument(
        "--csv",
        nargs="?",
        const=Path("data/house_odds_history.csv"),
        default=None,
        type=Path,
    )
    parser.add_argument("--start", default=DEFAULT_START.isoformat())
    parser.add_argument("--end", default=DEFAULT_END.isoformat())
    parser.add_argument(
        "--districts",
        default="",
        help="Optional subset of current dataset districts, e.g. FL-22,IA-02",
    )
    parser.add_argument("--bucket-seconds", type=int, default=DEFAULT_BUCKET_SECONDS)
    parser.add_argument("--sleep", type=float, default=0.02)
    parser.add_argument("--indent", type=int, default=0)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    start = parse_when(args.start)
    end = parse_when(args.end)
    if end <= start:
        print("end must be after start", file=sys.stderr)
        return 2
    if args.bucket_seconds < 600:
        print("bucket-seconds must be at least 600 for full-history requests", file=sys.stderr)
        return 2

    try:
        districts = (
            {value.strip().casefold() for value in args.districts.split(",") if value.strip()}
            or None
        )
        payload = collect_history(
            chamber="house",
            start=start,
            end=end,
            races=districts,
            sleep_s=args.sleep,
            bucket_seconds=args.bucket_seconds,
        )
    except (requests.RequestException, PolymarketDataError, ValueError) as exc:
        print(f"Collection failed: {exc}", file=sys.stderr)
        return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    indent = None if args.indent <= 0 else args.indent
    args.out.write_text(
        json.dumps(payload, indent=indent, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(
        f"Wrote {payload['point_count']} points across "
        f"{payload['market_count']} markets to {args.out}"
    )
    if payload["error_count"]:
        print(f"Warnings: {payload['error_count']} collection errors")

    if args.csv is not None:
        write_csv(args.csv, payload["points"])
        print(f"Wrote CSV to {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
