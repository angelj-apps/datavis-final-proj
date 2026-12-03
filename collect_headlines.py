"""
Collect 4–5 news headlines per Senate race × day via Google News RSS.

Query pattern: "Senate {state}" with after:/before: date operators.
No API key required. Output: data/headlines.json

Examples:
  python collect_headlines.py
  python collect_headlines.py --states Iowa,Kansas,Texas
  python collect_headlines.py --min 4 --max 5
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ET_TZ = ZoneInfo("America/New_York")
DEFAULT_START = date(2026, 10, 26)
DEFAULT_END = date(2026, 11, 4)
MIN_HEADLINES = 4
MAX_HEADLINES = 5


def load_states(odds_path: Path, states_arg: str) -> list[str]:
    if states_arg.strip():
        return [s.strip() for s in states_arg.split(",") if s.strip()]
    payload = json.loads(odds_path.read_text(encoding="utf-8"))
    states = sorted(
        {
            p.get("state")
            for p in payload.get("points") or []
            if p.get("state")
        }
    )
    return states


def daterange(start: date, end: date):
    cur = start
    while cur <= end:
        yield cur
        cur += timedelta(days=1)


def google_news_rss_url(query: str) -> str:
    q = urllib.parse.quote(query)
    return (
        "https://news.google.com/rss/search?"
        f"q={q}&hl=en-US&gl=US&ceid=US:en"
    )


def fetch_rss(url: str, timeout: int = 60, retries: int = 5) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; polymarket-data-headline-collector/1.0)",
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
        },
    )
    delay = 2.0
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code not in {429, 503} or attempt == retries - 1:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 60)
        except urllib.error.URLError as exc:
            last_exc = exc
            if attempt == retries - 1:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 60)
    assert last_exc is not None
    raise last_exc


def parse_items(xml_bytes: bytes) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    items = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        source = (item.findtext("source") or "").strip()
        pub = item.findtext("pubDate")
        published_at = None
        pub_day = None
        if pub:
            try:
                dt = parsedate_to_datetime(pub)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                local = dt.astimezone(ET_TZ)
                published_at = local.isoformat()
                pub_day = local.date().isoformat()
            except (TypeError, ValueError, IndexError):
                pass
        if not title or not link:
            continue
        # Google often appends " - Outlet" in the title even when <source> exists
        if " - " in title:
            maybe = title.rsplit(" - ", 1)[-1].strip()
            if 1 < len(maybe) < 80:
                if not source:
                    source = maybe
                if not source or maybe.lower() == source.lower() or len(maybe) < 60:
                    title = title.rsplit(" - ", 1)[0].strip()
        items.append(
            {
                "title": title,
                "source": source or "Unknown",
                "url": link,
                "published_at": published_at,
                "pub_day": pub_day,
            }
        )
    return items


def normalize_title(title: str) -> str:
    t = title.lower()
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def dedupe(items: list[dict]) -> list[dict]:
    seen_titles: set[str] = set()
    seen_urls: set[str] = set()
    out = []
    for item in items:
        nt = normalize_title(item["title"])
        url = item["url"]
        if nt in seen_titles or url in seen_urls:
            continue
        seen_titles.add(nt)
        seen_urls.add(url)
        out.append(item)
    return out


def diversify_sources(items: list[dict], limit: int) -> list[dict]:
    """Prefer spreading across outlets, then fill remaining slots."""
    by_source: dict[str, list[dict]] = {}
    for item in items:
        by_source.setdefault(item["source"].lower(), []).append(item)

    picked: list[dict] = []
    # Round-robin one per source
    sources = list(by_source.keys())
    idx = 0
    while len(picked) < limit and sources:
        src = sources[idx % len(sources)]
        bucket = by_source[src]
        if bucket:
            picked.append(bucket.pop(0))
        if not bucket:
            sources = [s for s in sources if by_source[s]]
            idx = 0
            continue
        idx += 1
    return picked


def collect_for_day(
    state: str,
    day: date,
    *,
    max_n: int,
    chamber: str = "senate",
) -> tuple[list[dict], str]:
    """
    Return (headlines, query_used).
    Broaden query if needed to try to reach min later in caller.
    """
    # after:D before:D+1 ≈ that calendar day in Google News
    nxt = day + timedelta(days=1)
    window = f"after:{day.isoformat()} before:{nxt.isoformat()}"
    if chamber == "house":
        primary = f"House {state} {window}"
        fallback = f'"{state}" House election {window}'
    else:
        primary = f"Senate {state} {window}"
        fallback = f"{state} election OR midterms {window}"

    combined: list[dict] = []
    query_used = primary
    for query in (primary, fallback):
        xml_bytes = fetch_rss(google_news_rss_url(query))
        items = parse_items(xml_bytes)
        # Prefer items whose pub day matches; keep others as backup
        same_day = [i for i in items if i.get("pub_day") == day.isoformat()]
        other = [i for i in items if i.get("pub_day") != day.isoformat()]
        combined.extend(same_day + other)
        query_used = query
        combined = dedupe(combined)
        if len(combined) >= max_n:
            break

    ranked = diversify_sources(combined, max_n)
    # strip helper field
    for h in ranked:
        h.pop("pub_day", None)
    return ranked, query_used


def collect(
    *,
    states: list[str],
    start: date,
    end: date,
    min_n: int,
    max_n: int,
    sleep_s: float,
    chamber: str = "senate",
) -> dict:
    by_state: dict[str, dict[str, dict]] = {}
    shortfalls = []

    days = list(daterange(start, end))
    total = len(states) * len(days)
    n = 0

    for state in states:
        by_state[state] = {}
        for day in days:
            n += 1
            key = day.isoformat()
            print(f"[{n}/{total}] {state} {key}", flush=True)
            try:
                headlines, query = collect_for_day(
                    state, day, max_n=max_n, chamber=chamber
                )
            except Exception as exc:  # noqa: BLE001 - keep collecting
                print(f"  error: {exc}", flush=True)
                headlines, query = [], f"Senate {state}"
            if len(headlines) < min_n:
                shortfalls.append(
                    {"state": state, "date": key, "count": len(headlines)}
                )
            by_state[state][key] = {
                "query": query,
                "headlines": [
                    {
                        "rank": i + 1,
                        "title": h["title"],
                        "source": h["source"],
                        "url": h["url"],
                        "published_at": h.get("published_at"),
                    }
                    for i, h in enumerate(headlines)
                ],
            }
            if sleep_s:
                time.sleep(sleep_s)

    return {
        "collected_at": datetime.now(tz=ET_TZ).isoformat(),
        "source": "Google News RSS",
        "chamber": chamber,
        "window": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "timezone": "America/New_York",
        },
        "min_headlines": min_n,
        "max_headlines": max_n,
        "shortfall_count": len(shortfalls),
        "shortfalls": shortfalls,
        "races": by_state,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Collect race headlines by day.")
    p.add_argument(
        "--chamber",
        choices=["senate", "house"],
        default="senate",
        help="Senate uses state names; house uses district codes like AL-01",
    )
    p.add_argument(
        "--odds",
        type=Path,
        default=None,
        help="Odds history JSON (used to discover states or districts)",
    )
    p.add_argument("--out", "-o", type=Path, default=None)
    p.add_argument("--states", default="", help="Comma-separated subset")
    p.add_argument("--start", default=DEFAULT_START.isoformat())
    p.add_argument("--end", default=DEFAULT_END.isoformat())
    p.add_argument("--min", type=int, default=MIN_HEADLINES)
    p.add_argument("--max", type=int, default=MAX_HEADLINES)
    p.add_argument(
        "--sleep",
        type=float,
        default=1.25,
        help="Pause between day requests (raise if Google returns 429)",
    )
    p.add_argument(
        "--merge",
        action="store_true",
        help="Merge into existing --out file instead of replacing",
    )
    p.add_argument("--indent", type=int, default=2)
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    if end < start:
        print("end before start", file=sys.stderr)
        return 2
    if args.min > args.max:
        print("min cannot exceed max", file=sys.stderr)
        return 2

    if args.odds is None:
        args.odds = (
            Path("data/house_odds_history.json")
            if args.chamber == "house"
            else Path("data/senate_odds_history.json")
        )
    if args.out is None:
        args.out = (
            Path("data/house_headlines.json")
            if args.chamber == "house"
            else Path("data/headlines.json")
        )

    states = load_states(args.odds, args.states)
    if not states:
        print("No states found", file=sys.stderr)
        return 1

    payload = collect(
        states=states,
        start=start,
        end=end,
        min_n=args.min,
        max_n=args.max,
        sleep_s=args.sleep,
        chamber=args.chamber,
    )
    if args.merge and args.out.exists():
        existing = json.loads(args.out.read_text(encoding="utf-8"))
        merged_races = dict(existing.get("races") or {})
        for state, days in (payload.get("races") or {}).items():
            merged_races.setdefault(state, {}).update(days)
        payload["races"] = merged_races
        payload["shortfalls"] = (existing.get("shortfalls") or []) + (
            payload.get("shortfalls") or []
        )
        payload["shortfall_count"] = len(payload["shortfalls"])

    args.out.parent.mkdir(parents=True, exist_ok=True)
    indent = None if args.indent <= 0 else args.indent
    args.out.write_text(
        json.dumps(payload, indent=indent, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(
        f"Wrote headlines for {len(states)} states "
        f"× {(end - start).days + 1} days to {args.out}"
    )
    if payload["shortfall_count"]:
        print(
            f"Warning: {payload['shortfall_count']} day/race cells "
            f"have fewer than {args.min} headlines"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
