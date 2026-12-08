"""
Collect Polymarket US House district odds over time.

Same window and resolution as the Senate collector:
  2026-10-26 00:00 → 2026-11-04 12:00 America/New_York
  INTERVAL_ALL / fidelity=180

Each row uses `state` as the district code (e.g. AL-01) so the viz
can key races the same way it keys Senate states.

Examples:
  python collect_house_history.py
  python collect_house_history.py --districts AZ-01,CA-13 --csv

Ran following command to filter for only races in our dataset.
    python3 collect_house_history.py --districts 'IA-02,KY-06,MI-04,
    MI-07,MT-01,NC-01,NY-17, OH-07,PA-08,TX-15,TX-35,VA-01'  
    

"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

from polymarket_us import (
    US_API,
    district_from_question,
    fetch_market_book,
    fetch_price_history,
    list_house_winner_markets,
    make_session,
    notional_traded,
    parse_candidate,
    party_from_slug,
)

ET = ZoneInfo("America/New_York")
DEFAULT_START = datetime(2026, 10, 26, 0, 0, tzinfo=ET)
DEFAULT_END = datetime(2026, 11, 4, 12, 0, tzinfo=ET)


def parse_when(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=ET)
    return dt.astimezone(ET)


def write_csv(path: Path, points: list[dict[str, Any]]) -> None:
    fields = [
        "state",
        "race",
        "timestamp",
        "politician",
        "party",
        "odds",
        "market_volume",
        "market_slug",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(points)


def collect_history(
    *,
    start: datetime,
    end: datetime,
    districts: set[str] | None,
    sleep_s: float,
    fixed_interval: str,
    fidelity: int,
) -> dict[str, Any]:
    session = make_session()
    markets = list_house_winner_markets(session)

    candidates: list[dict[str, Any]] = []
    for market in markets:
        question = market.get("question") or ""
        district = district_from_question(question)
        if districts and (district or "").lower() not in districts:
            continue
        title = market.get("title") or market.get("titleShort") or ""
        politician, party = parse_candidate(title)
        slug = market.get("slug") or ""
        candidates.append(
            {
                "state": district,
                "politician": politician,
                "party": party or party_from_slug(slug),
                "market_slug": slug,
            }
        )

    points: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    start_ts = start.timestamp()
    end_ts = end.timestamp()

    for i, cand in enumerate(candidates, start=1):
        slug = cand["market_slug"]
        label = f"{cand.get('state')} / {cand.get('politician')}"
        print(f"[{i}/{len(candidates)}] {label}", flush=True)

        volume = None
        try:
            book = fetch_market_book(session, slug)
            volume = notional_traded(book)
        except requests.RequestException:
            pass

        try:
            history = fetch_price_history(
                session,
                slug,
                fixed_interval=fixed_interval,
                fidelity=fidelity,
            )
        except requests.RequestException as exc:
            errors.append({**cand, "error": str(exc)})
            continue

        for pt in history:
            ts_raw = pt.get("timestamp")
            if ts_raw is None:
                continue
            ts = float(ts_raw)
            if ts < start_ts or ts >= end_ts:
                continue
            odds = pt.get("longPrice")
            if odds is None:
                continue
            when = datetime.fromtimestamp(ts, tz=ET)
            points.append(
                {
                    "state": cand["state"],
                    "race": "house",
                    "timestamp": when.isoformat(),
                    "politician": cand["politician"],
                    "party": cand["party"],
                    "odds": float(odds),
                    "market_volume": volume,
                    "market_slug": slug,
                }
            )

        if sleep_s:
            time.sleep(sleep_s)

    points.sort(
        key=lambda r: (
            r.get("state") or "",
            r.get("politician") or "",
            r.get("timestamp") or "",
        )
    )

    return {
        "collected_at": datetime.now(tz=ET).isoformat(),
        "source": US_API,
        "platform": "polymarket_us",
        "chamber": "house",
        "window": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "timezone": "America/New_York",
            "fixed_interval": fixed_interval,
            "fidelity_minutes": fidelity,
        },
        "candidate_count": len(candidates),
        "point_count": len(points),
        "error_count": len(errors),
        "errors": [
            {
                "state": e.get("state"),
                "politician": e.get("politician"),
                "market_slug": e.get("market_slug"),
                "error": e.get("error"),
            }
            for e in errors
        ],
        "points": points,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect Polymarket US House odds over a time window.",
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
        help="Comma-separated filter, e.g. AZ-01,CA-13",
    )
    parser.add_argument("--interval", default="INTERVAL_ALL")
    parser.add_argument("--fidelity", type=int, default=180)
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

    districts = {s.strip().lower() for s in args.districts.split(",") if s.strip()} or None

    try:
        payload = collect_history(
            start=start,
            end=end,
            districts=districts,
            sleep_s=args.sleep,
            fixed_interval=args.interval,
            fidelity=args.fidelity,
        )
    except requests.RequestException as exc:
        print(f"Request failed: {exc}", file=sys.stderr)
        return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    indent = None if args.indent <= 0 else args.indent
    args.out.write_text(
        json.dumps(payload, indent=indent, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(
        f"Wrote {payload['point_count']} points "
        f"across {payload['candidate_count']} candidates to {args.out}"
    )
    if payload["error_count"]:
        print(f"Warnings: {payload['error_count']} history errors")

    if args.csv is not None:
        write_csv(args.csv, payload["points"])
        print(f"Wrote CSV to {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
