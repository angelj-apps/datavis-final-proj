"""Polymarket.com event discovery and historical price collection."""

from __future__ import annotations

import csv
import json
import math
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

GAMMA_API = "https://gamma-api.polymarket.com"
DATA_API = "https://data-api.polymarket.com"
HISTORY_API = f"{DATA_API}/v2/prices-history"
ET = ZoneInfo("America/New_York")

HOUSE_RACES = (
    "FL-22",
    "IA-02",
    "KY-06",
    "MI-04",
    "MI-07",
    "MT-01",
    "NC-01",
    "NY-17",
    "OH-07",
    "PA-08",
    "TX-15",
    "TX-35",
    "VA-01",
)
SENATE_RACES = (
    "Alaska",
    "Iowa",
    "Kansas",
    "Maine",
    "Michigan",
    "Ohio",
    "Texas",
)
HOUSE_CANDIDATES = {
    "FL-22": {"D": "Pia Dandiya", "R": "Casey Askar"},
    "IA-02": {"D": "Lindsay James", "R": "Joe Mitchell"},
    "KY-06": {"D": "Zach Dembo", "R": "Ralph Alvarado"},
    "MI-04": {"D": "Sean McCann", "R": "Bill Huizenga"},
    "MI-07": {"D": "William Lawrence", "R": "Tom Barrett"},
    "MT-01": {"D": "Sam Forstag", "R": "Aaron Flint"},
    "NC-01": {"D": "Don Davis", "R": "Laurie Buckhout"},
    "NY-17": {"D": "Cait Conley", "R": "Mike Lawler"},
    "OH-07": {"D": "Brian Poindexter", "R": "Max Miller"},
    "PA-08": {"D": "Paige Cognetti", "R": "Rob Bresnahan"},
    "TX-15": {"D": "Bobby Pulido", "R": "Monica De La Cruz"},
    "TX-35": {"D": "Johnny Garcia", "R": "Carlos De La Cruz"},
    "VA-01": {"D": "Shannon Taylor", "R": "Rob Wittman"},
}
SENATE_CANDIDATES = {
    "Alaska": {"D": "Mary Peltola", "R": "Dan Sullivan"},
    "Iowa": {"D": "Josh Turek", "R": "Ashley Hinson"},
    "Kansas": {"D": "Adam Hamilton", "R": "Roger Marshall"},
    "Maine": {"D": "Troy Jackson", "R": "Susan Collins"},
    "Michigan": {"D": "Abdul El-Sayed", "R": "Mike Rogers"},
    "Ohio": {"D": "Sherrod Brown", "R": "Jon Husted"},
    "Texas": {"D": "James Talarico", "R": "Ken Paxton"},
}
DEFAULT_START = datetime(2026, 9, 1, 0, 0, tzinfo=ET)
DEFAULT_END = datetime(2026, 11, 4, 12, 0, tzinfo=ET)
DEFAULT_BUCKET_SECONDS = 86_400


class PolymarketDataError(ValueError):
    """Raised when an API response is missing required market data."""


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": "polymarket-election-data-collector/1.0"})
    return session


def get_json(
    session: requests.Session,
    url: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    response = session.get(url, params=params, timeout=60)
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as exc:
        raise PolymarketDataError(f"Invalid JSON from {response.url}") from exc
    if not isinstance(payload, dict):
        raise PolymarketDataError(f"Expected a JSON object from {response.url}")
    return payload


def event_slug(race: str, chamber: str) -> str:
    if chamber == "house":
        return f"{race.lower()}-house-election-winner"
    if chamber == "senate":
        return f"{race.lower().replace(' ', '-')}-senate-election-winner"
    raise ValueError(f"Unsupported chamber: {chamber}")


def select_target_races(
    allowed: tuple[str, ...],
    requested: set[str] | None,
) -> list[str]:
    if requested is None:
        return list(allowed)
    allowed_by_key = {race.casefold(): race for race in allowed}
    requested_keys = {race.casefold() for race in requested}
    unknown = requested_keys - allowed_by_key.keys()
    if unknown:
        raise ValueError(
            "Race filter includes races outside the existing datasets: "
            + ", ".join(sorted(unknown))
        )
    return [race for race in allowed if race.casefold() in requested_keys]


def _as_list(value: Any, label: str) -> list[Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise PolymarketDataError(f"Invalid {label} JSON") from exc
    if not isinstance(value, list):
        raise PolymarketDataError(f"Missing or invalid {label}")
    return value


def _yes_index(market: dict[str, Any]) -> int:
    outcomes = _as_list(market.get("outcomes"), "outcomes")
    for index, outcome in enumerate(outcomes):
        if str(outcome).casefold() == "yes":
            return index
    raise PolymarketDataError("Market has no YES outcome")


def yes_token_id(market: dict[str, Any]) -> str:
    version = str(market.get("version") or "v1").lower()
    key = "positionIds" if version == "v2" else "clobTokenIds"
    identifiers = market.get(key)
    if identifiers is None:
        identifiers = market.get("positionIds") or market.get("clobTokenIds")
    identifiers = _as_list(identifiers, key)
    index = _yes_index(market)
    if index >= len(identifiers) or not identifiers[index]:
        raise PolymarketDataError("Market has no YES outcome identifier")
    return str(identifiers[index])


def market_volume(market: dict[str, Any]) -> float | None:
    value = market.get("volume")
    if value is None or value == "":
        return None
    try:
        volume = float(value)
    except (TypeError, ValueError) as exc:
        raise PolymarketDataError("Invalid market volume") from exc
    if not math.isfinite(volume) or volume < 0:
        raise PolymarketDataError(f"Market volume is out of range: {volume}")
    return volume


def _market_candidates(
    race: str,
    chamber: str,
) -> dict[str, str]:
    candidate_sets = {"house": HOUSE_CANDIDATES, "senate": SENATE_CANDIDATES}
    try:
        return candidate_sets[chamber][race]
    except KeyError as exc:
        raise PolymarketDataError(
            f"No candidate names configured for {chamber} race {race}"
        ) from exc


def select_event_markets(
    event: dict[str, Any],
    race: str,
    chamber: str,
) -> list[dict[str, Any]]:
    event_markets = event.get("markets")
    if not isinstance(event_markets, list):
        raise PolymarketDataError(f"Event for {race} has no market list")
    candidates = _market_candidates(race, chamber)

    party_questions: dict[str, str] = {}
    if chamber == "house":
        party_questions = {
            f"Will the Democratic Party win the {race} House seat?": "D",
            f"Will the Republican Party win the {race} House seat?": "R",
        }
    elif chamber == "senate":
        party_questions = {
            f"Will the Democrats win the {race} Senate race in 2026?": "D",
            f"Will the Republicans win the {race} Senate race in 2026?": "R",
        }
    else:
        raise ValueError(f"Unsupported chamber: {chamber}")

    selected: list[tuple[dict[str, Any], str, str]] = []
    for market in event_markets:
        party = party_questions.get(market.get("question"))
        if party:
            selected.append((market, candidates[party], party))

    if not selected and chamber == "senate":
        candidate_questions = {
            f"Will {name} win the {race} Senate race in 2026?": (name, party)
            for party, name in candidates.items()
        }
        for market in event_markets:
            candidate = candidate_questions.get(market.get("question"))
            if candidate:
                name, party = candidate
                selected.append((market, name, party))

    if len(selected) != 2 or {row[2] for row in selected} != {"D", "R"}:
        raise PolymarketDataError(
            f"Expected one D and one R market for {race}, found {len(selected)}"
        )

    result: list[dict[str, Any]] = []
    for market, politician, party in selected:
        slug = market.get("slug")
        question = market.get("question")
        if not isinstance(slug, str) or not slug:
            raise PolymarketDataError(f"Market for {race} has no slug")
        if not isinstance(question, str) or not question:
            raise PolymarketDataError(f"Market for {race} has no question")
        result.append(
            {
                "state": race,
                "race": chamber,
                "politician": politician,
                "party": party,
                "market_slug": slug,
                "market_question": question,
                "token_id": yes_token_id(market),
                "market_volume": market_volume(market),
            }
        )
    return result


def list_race_markets(
    session: requests.Session,
    race: str,
    chamber: str,
) -> list[dict[str, Any]]:
    slug = event_slug(race, chamber)
    event = get_json(session, f"{GAMMA_API}/events/slug/{slug}")
    return select_event_markets(event, race, chamber)


def fetch_price_history(
    session: requests.Session,
    token_id: str,
    *,
    bucket_seconds: int = DEFAULT_BUCKET_SECONDS,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "token_id": token_id,
        "interval": "max",
        "bucket_seconds": bucket_seconds,
    }
    points: list[dict[str, Any]] = []
    seen_cursors: set[str] = set()
    while True:
        payload = get_json(session, HISTORY_API, params)
        page = payload.get("data")
        if not isinstance(page, list):
            raise PolymarketDataError("Price history response has no data list")
        points.extend(page)

        pagination = payload.get("pagination") or {}
        if not isinstance(pagination, dict):
            raise PolymarketDataError("Invalid price history pagination")
        if not pagination.get("has_more"):
            return points
        cursor = pagination.get("next_cursor")
        if not isinstance(cursor, str) or not cursor:
            raise PolymarketDataError(
                "Price history indicates more data without a cursor"
            )
        if cursor in seen_cursors:
            raise PolymarketDataError("Price history returned a repeated cursor")
        seen_cursors.add(cursor)
        params["cursor"] = cursor


def _normalize_history_point(point: dict[str, Any]) -> tuple[float, float]:
    try:
        timestamp = float(point["timestamp"])
        price = float(point["price"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PolymarketDataError("Invalid price history point") from exc
    if not math.isfinite(timestamp):
        raise PolymarketDataError("Price history timestamp is not finite")
    if not math.isfinite(price) or not 0 <= price <= 1:
        raise PolymarketDataError(f"Historical price is out of range: {price}")
    return timestamp, price


def collect_history(
    *,
    chamber: str,
    start: datetime,
    end: datetime,
    races: set[str] | None = None,
    sleep_s: float = 0.02,
    bucket_seconds: int = DEFAULT_BUCKET_SECONDS,
) -> dict[str, Any]:
    if chamber not in {"house", "senate"}:
        raise ValueError(f"Unsupported chamber: {chamber}")
    if not 600 <= bucket_seconds <= 86_400:
        raise ValueError("bucket_seconds must be between 600 and 86400")
    allowed = HOUSE_RACES if chamber == "house" else SENATE_RACES
    selected_races = select_target_races(allowed, races)
    session = make_session()
    points: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    start_ts = start.timestamp()
    end_ts = end.timestamp()
    market_count = 0

    for race in selected_races:
        try:
            markets = list_race_markets(session, race, chamber)
        except (requests.RequestException, PolymarketDataError) as exc:
            errors.append({"state": race, "error": str(exc)})
            continue

        for market in markets:
            market_count += 1
            print(
                f"[{market_count}] {race} / {market['politician']}",
                flush=True,
            )
            try:
                history = fetch_price_history(
                    session,
                    market["token_id"],
                    bucket_seconds=bucket_seconds,
                )
                for raw_point in history:
                    timestamp, odds = _normalize_history_point(raw_point)
                    if timestamp < start_ts or timestamp >= end_ts:
                        continue
                    when = datetime.fromtimestamp(timestamp, tz=ET)
                    points.append(
                        {
                            "state": race,
                            "race": chamber,
                            "timestamp": when.isoformat(),
                            "politician": market["politician"],
                            "party": market["party"],
                            "odds": odds,
                            "market_volume": market["market_volume"],
                            "market_slug": market["market_slug"],
                            "market_question": market["market_question"],
                        }
                    )
            except (requests.RequestException, PolymarketDataError) as exc:
                errors.append(
                    {
                        "state": race,
                        "politician": market["politician"],
                        "market_slug": market["market_slug"],
                        "error": str(exc),
                    }
                )
            if sleep_s:
                time.sleep(sleep_s)

    points.sort(
        key=lambda row: (
            row["state"],
            row["politician"],
            row["timestamp"],
        )
    )
    return {
        "collected_at": datetime.now(tz=ET).isoformat(),
        "source": HISTORY_API,
        "platform": "polymarket.com",
        "chamber": chamber,
        "window": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "timezone": "America/New_York",
            "interval": "max",
            "bucket_seconds": bucket_seconds,
        },
        "race_count": len(selected_races),
        "market_count": market_count,
        "point_count": len(points),
        "error_count": len(errors),
        "errors": errors,
        "points": points,
    }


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
        "market_question",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(points)
