"""
Collect Polymarket US Senate race snapshots as flat JSON.

Uses only the public Polymarket US API:
  https://gateway.polymarket.us

Examples:
  python collect_senate.py
  python collect_senate.py --out data/senate_races.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

from polymarket_us import (
    US_API,
    current_yes_price,
    fetch_market_book,
    list_senate_winner_markets,
    make_session,
    notional_traded,
    parse_candidate,
    party_from_slug,
    state_from_question,
)

ET = ZoneInfo("America/New_York")


def collect(*, sleep_s: float) -> dict[str, Any]:
    session = make_session()
    markets = list_senate_winner_markets(session)
    collected_at = datetime.now(tz=ET).isoformat()

    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for i, market in enumerate(markets, start=1):
        slug = market.get("slug") or ""
        question = market.get("question") or ""
        title = market.get("title") or market.get("titleShort") or ""
        politician, party = parse_candidate(title)
        party = party or party_from_slug(slug)
        state = state_from_question(question)

        print(f"[{i}/{len(markets)}] {state} / {politician}", flush=True)
        try:
            book = fetch_market_book(session, slug)
        except requests.RequestException as exc:
            errors.append({"slug": slug, "error": str(exc)})
            book = {}

        rows.append(
            {
                "state": state,
                "race": "senate",
                "timestamp": collected_at,
                "politician": politician,
                "party": party,
                "odds": current_yes_price(book, market),
                "market_volume": notional_traded(book),
                "market_slug": slug,
                "market_id": market.get("id"),
                "closed": market.get("closed"),
                "active": market.get("active"),
                "source": "polymarket_us",
            }
        )
        if sleep_s:
            time.sleep(sleep_s)

    by_state: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_state[row.get("state") or ""].append(row)
    for state_rows in by_state.values():
        total = sum(r["market_volume"] or 0.0 for r in state_rows) or None
        for row in state_rows:
            row["race_volume"] = total

    rows.sort(
        key=lambda r: (
            r.get("state") or "",
            -(r.get("odds") or -1.0),
            r.get("politician") or "",
        )
    )

    return {
        "collected_at": collected_at,
        "source": US_API,
        "platform": "polymarket_us",
        "race": "senate",
        "candidate_count": len(rows),
        "error_count": len(errors),
        "errors": errors,
        "rows": rows,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect Polymarket US Senate race snapshots.",
    )
    parser.add_argument(
        "--out",
        "-o",
        type=Path,
        default=Path("data/senate_races.json"),
    )
    parser.add_argument("--sleep", type=float, default=0.05)
    parser.add_argument("--indent", type=int, default=2)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        payload = collect(sleep_s=args.sleep)
    except requests.RequestException as exc:
        print(f"Request failed: {exc}", file=sys.stderr)
        return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    indent = None if args.indent <= 0 else args.indent
    args.out.write_text(
        json.dumps(payload, indent=indent, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {payload['candidate_count']} candidates to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
