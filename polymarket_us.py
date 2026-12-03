"""Shared helpers for the public Polymarket US gateway API."""

from __future__ import annotations

import re
import time
from typing import Any

import requests

US_API = "https://gateway.polymarket.us"
POLYMARKET_US_EVENT_URL = "https://polymarket.us/event/{slug}"

PARTY_IN_PARENS = re.compile(r"\s*\(([A-Z])\)\s*$")
STATE_FROM_QUESTION = re.compile(
    r"^(.*?)\s+Senate Election Winner\s*$",
    re.IGNORECASE,
)
DISTRICT_FROM_QUESTION = re.compile(
    r"^([A-Z]{2}-\d{2})\s+House Election Winner\s*$",
)
# General-election candidate markets (exclude primaries / counties / 2028 control)
WINNER_QUESTION = re.compile(
    r"^.+ Senate Election Winner$",
    re.IGNORECASE,
)
HOUSE_WINNER_QUESTION = re.compile(
    r"^[A-Z]{2}-\d{2} House Election Winner$",
)


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": "polymarket-us-data-collector/1.0"})
    return session


def _get(
    session: requests.Session,
    path: str,
    params: dict[str, Any] | None = None,
) -> Any:
    resp = session.get(f"{US_API}{path}", params=params, timeout=60)
    resp.raise_for_status()
    return resp.json()


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, dict) and "value" in value:
        return _to_float(value.get("value"))
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_candidate(title: str | None) -> tuple[str | None, str | None]:
    if not title:
        return None, None
    cleaned = title.strip().replace("\t", " ")
    match = PARTY_IN_PARENS.search(cleaned)
    if match:
        return PARTY_IN_PARENS.sub("", cleaned).strip(), match.group(1)
    return cleaned, None


def state_from_question(question: str | None) -> str | None:
    if not question:
        return None
    match = STATE_FROM_QUESTION.match(question.strip())
    return match.group(1).strip() if match else None


def district_from_question(question: str | None) -> str | None:
    if not question:
        return None
    match = DISTRICT_FROM_QUESTION.match(question.strip())
    return match.group(1) if match else None


def party_from_slug(slug: str | None) -> str | None:
    if not slug:
        return None
    lower = slug.lower()
    if lower.endswith("-dem"):
        return "D"
    if lower.endswith("-rep"):
        return "R"
    if lower.endswith("-ind"):
        return "I"
    return None


def is_house_winner_market(market: dict[str, Any]) -> bool:
    question = (market.get("question") or "").strip()
    return bool(HOUSE_WINNER_QUESTION.match(question))


def is_senate_winner_market(market: dict[str, Any]) -> bool:
    question = (market.get("question") or "").strip()
    if not WINNER_QUESTION.match(question):
        return False
    if "Primary" in question or "County" in question:
        return False
    if question.startswith("2028") or question.startswith("U.S"):
        return False
    return True


def list_politics_markets(
    session: requests.Session,
    *,
    page_size: int = 100,
    sleep_s: float = 0.02,
) -> list[dict[str, Any]]:
    markets: list[dict[str, Any]] = []
    offset = 0
    while True:
        payload = _get(
            session,
            "/v1/markets",
            {
                "categories": "politics",
                "limit": page_size,
                "offset": offset,
            },
        )
        page = payload.get("markets") or []
        if not page:
            break
        markets.extend(page)
        if len(page) < page_size:
            break
        offset += page_size
        if sleep_s:
            time.sleep(sleep_s)
    return markets


def list_senate_winner_markets(session: requests.Session) -> list[dict[str, Any]]:
    return [m for m in list_politics_markets(session) if is_senate_winner_market(m)]


def list_house_winner_markets(session: requests.Session) -> list[dict[str, Any]]:
    return [m for m in list_politics_markets(session) if is_house_winner_market(m)]


def fetch_market_book(session: requests.Session, slug: str) -> dict[str, Any]:
    payload = _get(session, f"/v1/markets/{slug}/book")
    return payload.get("marketData") or {}


def fetch_market_bbo(session: requests.Session, slug: str) -> dict[str, Any]:
    payload = _get(session, f"/v1/markets/{slug}/bbo")
    return payload.get("marketData") or {}


def notional_traded(book_or_bbo: dict[str, Any]) -> float | None:
    stats = book_or_bbo.get("stats") or {}
    value = stats.get("notionalTraded")
    if value is None:
        value = book_or_bbo.get("notionalTraded")
    return _to_float(value)


def current_yes_price(book_or_bbo: dict[str, Any], market: dict[str, Any]) -> float | None:
    """Prefer live BBO/last trade; fall back to market outcomePrices."""
    stats = book_or_bbo.get("stats") or {}
    for source in (book_or_bbo, stats):
        for key in ("currentPx", "lastTradePx", "settlementPx"):
            px = _to_float(source.get(key))
            if px is not None:
                return px
    sample = book_or_bbo.get("lastPriceSample") or {}
    px = _to_float(sample.get("longPx"))
    if px is not None:
        return px

    outcomes = market.get("outcomes")
    prices = market.get("outcomePrices")
    if isinstance(outcomes, str):
        try:
            import json

            outcomes = json.loads(outcomes)
        except json.JSONDecodeError:
            outcomes = []
    if isinstance(prices, str):
        try:
            import json

            prices = json.loads(prices)
        except json.JSONDecodeError:
            prices = []
    if isinstance(outcomes, list) and isinstance(prices, list):
        for outcome, price in zip(outcomes, prices):
            if str(outcome).lower() == "yes":
                return _to_float(price)

    sides = market.get("marketSides") or []
    for side in sides:
        if side.get("long") or str(side.get("description") or "").lower() == "yes":
            return _to_float(side.get("price"))
    return None


def fetch_price_history(
    session: requests.Session,
    symbol: str,
    *,
    fixed_interval: str = "INTERVAL_1M",
    fidelity: int = 180,
) -> list[dict[str, Any]]:
    payload = _get(
        session,
        "/v1/price-history",
        {
            "symbol": symbol,
            "fixedInterval": fixed_interval,
            "fidelity": fidelity,
        },
    )
    return payload.get("history") or []
