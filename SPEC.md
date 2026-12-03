# Spec: Midterm Odds Timeline Viz

## 1. Goal

Build an interactive visualization that shows how **Polymarket US** election odds moved over the final stretch of the 2026 midterms, and lets viewers relate those moves to **news headlines** on a given day.

Primary question the viz answers:

> On this day, what did the market think about this race — and what was in the news?

---

## 2. Users & use cases

| Who | What they do |
| --- | --- |
| Viewer / classmate | Pick a House or Senate race, scrub the timeline, compare candidate odds |
| Viewer | Click a date to read top headlines for that day (optionally filtered by race/state) |
| Author (you) | Refresh Polymarket + headline datasets offline; ship a static or lightly hosted viz |

---

## 3. Product requirements

### 3.1 Race selector (dropdown)

- One control to choose the active race.
- Options include **Senate** and **House** races.
- Suggested grouping in the menu:

  ```
  Senate
    ├─ Texas Senate
    ├─ Michigan Senate
    └─ …
  House
    ├─ NY-17
    ├─ CA-13
    └─ …
  ```

- Selecting a race reloads the odds chart for that race’s candidates only.
- Default race: highest Polymarket US `race_volume` among Senate races (or a curated “featured” list for MVP).

### 3.2 Odds over time (main view)

- **X-axis:** time (America/New_York), window **2026-10-26 00:00 → 2026-11-04 12:00**.
- **Y-axis:** implied win probability (`odds`, 0–1 or 0–100%).
- **Series:** one line (or mark) per candidate in the selected race, colored by party (D/R/I/other).
- Tooltip on hover: date/time, politician, party, odds, optional market volume.
- Support comparing “what odds were on day X” — either via:
  - hover/crosshair on the chart, and/or
  - a date scrubber / clickable day ticks under the chart.

### 3.3 Click date → headlines panel

- Clicking a **day** (not necessarily an individual 3-hour point) opens a panel/modal: **Top headlines for that date**.
- **Count:** **min 4, max 5** headlines per day × race (query like `Senate {state}` + that calendar date). Prefer a mix of outlets when available.
- Panel contents (MVP):
  - Date label (e.g. `Tue Nov 3, 2026`)
  - Ranked list of headline cards: title, source, time, link (click opens article URL)
  - Close / Esc to dismiss
- Headline relevance (MVP → better):
  1. **MVP:** national top headlines for that calendar day
  2. **Better:** filter/boost by selected race keywords (state, candidate names, “Senate”/“House”)
  3. **Best:** race-specific query stored per race + day

### 3.4 Non-goals (for v1)

- Live trading / order placement
- Polymarket.com (international) data — **Polymarket US only**
- Intra-minute charting
- Full news article bodies (headlines + links only)
- Predicting winners beyond showing market odds

---

## 4. Data

### 4.1 Odds time series (exists for Senate)

**Source:** Polymarket US public API `https://gateway.polymarket.us`  
**Collector:** `collect_senate_history.py`  
**Artifact:** `data/senate_odds_history.json` (+ CSV)

Flat row shape:

| Field | Meaning |
| --- | --- |
| `state` | Race geography (e.g. Texas) |
| `race` | `senate` (later also `house`) |
| `timestamp` | Observation time (ET) |
| `politician` | Candidate name |
| `party` | `D` / `R` / `I` / null |
| `odds` | YES price = implied win probability |
| `market_volume` | Lifetime notional traded on that candidate market (USD), snapshot at collect time — **not** historical volume |
| `market_slug` | Polymarket US market id |

**Resolution today:** ~3-hour buckets (`INTERVAL_1M`, `fidelity=180`), filtered to the window.

**Race key for the UI:** for Senate, use `state` + `race` (e.g. `senate:Texas`). For House, use district id (e.g. `house:NY-17`).

### 4.2 Odds snapshots (exists for Senate)

**Collector:** `collect_senate.py` → `data/senate_races.json`  
Useful for dropdown metadata (candidates, parties, volumes), not for the time series itself.

### 4.3 House races (needed)

Not collected yet. Spec for parity with Senate:

- Discover Polymarket US markets whose question matches House general-election winners (e.g. `* House Election Winner` / district patterns — confirm against live US catalog).
- Emit the **same flat schema** with `race: "house"` and a `district` (or encode district in `state` carefully — prefer a dedicated `district` field).
- New collectors (suggested names):
  - `collect_house.py`
  - `collect_house_history.py`
- Or generalize to `collect_races.py --chamber senate|house|both`.

Merged viz dataset:

```text
data/odds_history.json   # senate + house points
data/races_index.json    # one row per race for the dropdown
```

### 4.4 Headlines by day (needed)

**Required shape** (one file or many):

```json
{
  "date": "2026-11-03",
  "timezone": "America/New_York",
  "headlines": [
    {
      "rank": 1,
      "title": "...",
      "source": "AP",
      "url": "https://...",
      "published_at": "2026-11-03T14:22:00-05:00",
      "summary": optional,
      "tags": ["politics", "senate", "Texas"]
    }
  ]
}
```

**Suggested approach for a class project:**

| Option | Pros | Cons |
| --- | --- | --- |
| Pre-collect with NewsAPI / GDELT / Mediastack offline into JSON | Works in static hosting; reproducible | Needs API key; rate limits |
| Curated manual JSON for key days | Full control, no deps | Not scalable |
| Client-side live news API | Always fresh | Keys in frontend are bad; CORS; flaky for grading |

**Recommendation:** offline collector → `data/headlines/YYYY-MM-DD.json` (and optional `data/headlines_by_race/{race_key}/YYYY-MM-DD.json`).

**Query strategy (better tier):** for each day × selected race, search:

`"{state} OR {candidate1} OR {candidate2} Senate|House election"`

Fallback to national politics top stories if fewer than N results.

---

## 5. Interaction design

```text
┌──────────────────────────────────────────────────────────┐
│  [ Race ▾  Texas Senate ]          window label / legend │
├──────────────────────────────────────────────────────────┤
│                                                          │
│   odds %                                                 │
│    100 ┤        ╭──────── Dem                            │
│        │    ╭───╯                                        │
│     50 ┤────╯         ╲                                  │
│        │               ╲──── Rep                         │
│      0 ┼──────────────────────────────────────────       │
│        Oct 26         Nov 1          Nov 4 noon          │
│              ▲ clickable day markers                     │
├──────────────────────────────────────────────────────────┤
│  Headlines — Tue Nov 3, 2026                         [×] │
│  1. …                                                    │
│  2. …                                                    │
└──────────────────────────────────────────────────────────┘
```

### Behavior rules

1. Changing the dropdown clears the headlines panel (or refreshes it for the same date with race-scoped headlines if available).
2. Clicking a day sets a vertical guide on the chart and opens/updates the headlines panel.
3. Hovering a point does **not** open headlines (avoid accidental opens); click does.
4. Keyboard: Left/Right move selected day; Esc closes panel.

---

## 6. Technical architecture (suggested)

### 6.1 Repo layout

```text
polymarket-data/
  SPEC.md
  polymarket_us.py
  collect_senate.py
  collect_senate_history.py
  collect_house*.py          # TODO
  collect_headlines.py       # TODO
  data/
    senate_odds_history.json
    senate_races.json
    odds_history.json        # TODO merged
    races_index.json         # TODO
    headlines/               # TODO
  viz/                       # TODO front-end
```

### 6.2 Front-end

- Static page under `viz/` (Vite + React, or plain HTML + Observable Plot / D3 / Chart.js — pick what the course stack uses).
- Load JSON at build time or via `fetch('./data/...')`.
- No backend required if headlines are pre-collected.

### 6.3 Dropdown data contract (`races_index.json`)

```json
[
  {
    "race_key": "senate:Texas",
    "chamber": "senate",
    "label": "Texas Senate",
    "state": "Texas",
    "district": null,
    "candidates": [
      { "politician": "James Talarico", "party": "D" },
      { "politician": "Ken Paxton", "party": "R" }
    ],
    "race_volume": 1234567.89
  }
]
```

---

## 7. Acceptance criteria (v1)

- [ ] Dropdown lists multiple Senate races from Polymarket US data
- [ ] Selecting a race shows only that race’s candidate odds over Oct 26–Nov 4 noon ET
- [ ] Chart encodes party clearly; tooltip shows odds at a timestamp
- [ ] Clicking a day opens a headlines panel for that date
- [ ] Headlines include title + source + working link (or clear “no data” empty state)
- [ ] README or this spec documents how to regenerate odds + headlines JSON
- [ ] (Stretch) House races appear in the same dropdown
- [ ] (Stretch) Headlines are race-scoped, not only national

---

## 8. Implementation phases

| Phase | Deliverable |
| --- | --- |
| **A – Spec & Senate viz** | Odds chart + race dropdown (Senate only) using existing history JSON |
| **B – Headlines** | Offline headline collector + click-day panel |
| **C – House** | House collectors + merge into shared schema / dropdown |
| **D – Polish** | Race-scoped headlines, featured races, accessibility, writeup |

---

## 9. Open decisions

1. **Headline provider** — NewsAPI, GDELT, NYT Archive, manual curation, or mix?
2. **House market discovery** — exact Polymarket US slug/question patterns still need a quick catalog pass (same as Senate’s `* Senate Election Winner`).
3. **Which races in the dropdown** — all available, or a curated competitive set (recommended for readability)?
4. **Odds display** — probability (0–100%) vs price in cents?
5. **Hosting** — GitHub Pages / course server / local only?

---

## 10. Current status (as of data collect)

| Piece | Status |
| --- | --- |
| Polymarket US Senate odds history | Done (`data/senate_odds_history.*`) |
| Polymarket US Senate snapshot | Done (`data/senate_races.json`) |
| House odds | Not started |
| Headlines by day | In progress (`collect_headlines.py` → `data/headlines.json`, Google News RSS, 4–5/day/race) |
| Front-end viz | Senate odds chart + race dropdown + click-day headlines panel (`viz/`) |

Data platform constraint: **Polymarket US only** (`gateway.polymarket.us`), not polymarket.com.
