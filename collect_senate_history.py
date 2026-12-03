"""
Collect Polymarket US Senate candidate odds over time.

Uses only https://gateway.polymarket.us (not polymarket.com).

Default window: 2026-10-26 00:00 → 2026-11-04 12:00 America/New_York
Default resolution: INTERVAL_1M / fidelity=180 (~3-hour points), filtered to window.

Examples:
  python collect_senate_history.py
  python collect_senate_history.py --states Texas,Michigan --csv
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
    fetch_market_book,
    fetch_price_history,
    list_senate_winner_markets,
    make_session,
    notional_traded,
    parse_candidate,
    party_from_slug,
    state_from_question,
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
    states: set[str] | None,
    sleep_s: float,
    fixed_interval: str,
    fidelity: int,
) -> dict[str, Any]:
    session = make_session()
    markets = list_senate_winner_markets(session)

    candidates: list[dict[str, Any]] = []
    for market in markets:
        question = market.get("question") or ""
        state = state_from_question(question)
        if states and (state or "").lower() not in states:
            continue
        title = market.get("title") or market.get("titleShort") or ""
        politician, party = parse_candidate(title)
        slug = market.get("slug") or ""
        candidates.append(
            {
                "state": state,
                "politician": politician,
                "party": party or party_from_slug(slug),
                "market_slug": slug,
                "market": market,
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
                    "race": "senate",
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
        description="Collect Polymarket US Senate odds over a time window.",
    )
    parser.add_argument(
        "--out",
        "-o",
        type=Path,
        default=Path("data/senate_odds_history.json"),
    )
    parser.add_argument(
        "--csv",
        nargs="?",
        const=Path("data/senate_odds_history.csv"),
        default=None,
        type=Path,
    )
    parser.add_argument("--start", default=DEFAULT_START.isoformat())
    parser.add_argument("--end", default=DEFAULT_END.isoformat())
    parser.add_argument(
        "--states",
        default="",
        help="Comma-separated filter, e.g. Texas,Michigan",
    )
    parser.add_argument(
        "--interval",
        default="INTERVAL_1M",
        choices=[
            "INTERVAL_1H",
            "INTERVAL_6H",
            "INTERVAL_1D",
            "INTERVAL_1W",
            "INTERVAL_1M",
            "INTERVAL_ALL",
        ],
        help="US API fixedInterval (default INTERVAL_1M covers Oct 26–Nov 4)",
    )
    parser.add_argument(
        "--fidelity",
        type=int,
        default=180,
        help="Fidelity in minutes (use 180 with INTERVAL_1M)",
    )
    parser.add_argument("--sleep", type=float, default=0.05)
    parser.add_argument("--indent", type=int, default=2)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    start = parse_when(args.start)
    end = parse_when(args.end)
    if end <= start:
        print("end must be after start", file=sys.stderr)
        return 2

    states = {s.strip().lower() for s in args.states.split(",") if s.strip()} or None

    try:
        payload = collect_history(
            start=start,
            end=end,
            states=states,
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
