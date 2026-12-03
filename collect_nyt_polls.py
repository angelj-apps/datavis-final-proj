"""
Download 2026 Senate and House polls mirrored from the New York Times.

The Times publishes these files under CC BY 4.0. This script reads the
PollResults.org API, which refreshes from those CSVs, and keeps cycle 2026.

  python collect_nyt_polls.py
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://api.pollresults.org/v1.0/politics/results"
SOURCE_PAGE = "https://www.nytimes.com/interactive/polls/latest-polls.html"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"


def fetch(path: str, params: dict) -> dict:
    qs = urllib.parse.urlencode(params)
    req = urllib.request.Request(
        f"{API}/{path}?{qs}",
        headers={"User-Agent": "polymarket-data-collector/1.0"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def paginate(kind: str) -> list[dict]:
    rows: list[dict] = []
    cursor = None
    page = 0
    while True:
        params = {"limit": 100}
        if cursor:
            params["cursor"] = cursor
        payload = fetch(kind, params)
        batch = payload.get("results") or []
        rows.extend(batch)
        page += 1
        print(
            f"{kind} page {page}: +{len(batch)} (total {len(rows)}/{payload.get('total')})",
            flush=True,
        )
        cursor = payload.get("cursor")
        if not cursor or not batch:
            break
        time.sleep(0.7)
    return rows


def flatten(polls: list[dict], chamber: str) -> list[dict]:
    out: list[dict] = []
    for poll in polls:
        if str(poll.get("cycle")) != "2026":
            continue
        for question in poll.get("questions") or []:
            seat = question.get("seatNumber") or question.get("seatName") or ""
            for answer in question.get("answers") or []:
                out.append(
                    {
                        "chamber": chamber,
                        "state": poll.get("state"),
                        "district": str(seat) if seat not in (None, "") else None,
                        "stage": question.get("stage"),
                        "cycle": poll.get("cycle"),
                        "pollster": poll.get("displayName") or poll.get("pollster"),
                        "sponsors": poll.get("sponsors") or None,
                        "partisan": poll.get("partisan") or None,
                        "start_date": poll.get("startDate"),
                        "end_date": poll.get("endDate"),
                        "sample_size": question.get("sampleSize"),
                        "population": question.get("populationFull")
                        or question.get("population"),
                        "candidate": answer.get("candidateName") or answer.get("answer"),
                        "party": answer.get("party"),
                        "pct": answer.get("pct"),
                        "url": poll.get("url") or None,
                        "poll_id": poll.get("pollId"),
                    }
                )
    return out


def write(path: Path, chamber: str, rows: list[dict], raw_count: int) -> None:
    general = [r for r in rows if r.get("stage") == "general"]
    states = sorted({r["state"] for r in general if r.get("state")})
    districts = sorted(
        {
            f"{r['state']}-{r['district']}"
            for r in general
            if r.get("district") and r.get("state") not in (None, "US")
        }
    )
    payload = {
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "source": SOURCE_PAGE,
        "mirror": "https://api.pollresults.org/v1.0",
        "license": LICENSE,
        "attribution": "Poll data from The New York Times",
        "chamber": chamber,
        "cycle": 2026,
        "raw_poll_count": raw_count,
        "row_count": len(rows),
        "general_row_count": len(general),
        "states": states,
        "districts": districts,
        "rows": rows,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"Wrote {path}: {len(rows)} rows, {len(general)} general, "
        f"{len(states)} states, {len(districts)} districts",
        flush=True,
    )


def main() -> None:
    senate_raw = paginate("senate")
    house_raw = paginate("house")
    senate = flatten(senate_raw, "senate")
    house = flatten(house_raw, "house")
    write(Path("data/nyt_senate_polls_2026.json"), "senate", senate, len(senate_raw))
    write(Path("data/nyt_house_polls_2026.json"), "house", house, len(house_raw))


if __name__ == "__main__":
    main()
