# Midterm odds, Sep 1–Nov 4 2026

A static chart of Polymarket.com Senate and House win probabilities from October 26 through November 4, 2026, noon Eastern. Pick a race, hover a day, and click it for that day’s headlines.

The page is static. Collectors below refresh some of the JSON under `data/`; the deployed site does not run them.

## Open the viz

From the repo root:

```bash
python -m http.server 8000
```

Then open http://127.0.0.1:8000/viz/. Opening the HTML file directly will not load the JSON.

On Vercel the site is static. `/` redirects to `/viz/`.

## Data files the viz loads

| File | Contents |
| --- | --- |
| `data/senate_odds_history.json` | Senate market prices (default: daily buckets) |
| `data/house_odds_history.json` | House prices for the same window |
| `data/silver_bulletin.csv` | Daily Silver Bulletin D/R averages (checked in; not from these scripts) |
| `data/headlines.json` | Senate headlines for day-click on the odds chart |
| `data/race_results_2026.json` | Resolved winners for the accuracy chart (checked in; not from these scripts) |

## Rebuild / refresh the collected data

These scripts filter Polymarket and Google News down to the races and date window used by the viz. Run them from the **repo root**.

### Setup

```bash
pip install -r requirements.txt
```

That installs `requests` (used by the Polymarket collectors). Headlines use only the Python standard library.

Shared logic lives in `polymarket.py` (event discovery, price history, race lists). The `collect_*.py` scripts are thin CLIs around it.

### Polymarket odds

Defaults use the project’s start/end window and only the Senate states / House districts already listed in `polymarket.py` (same set as the checked-in datasets). History requests use Polymarket’s full-history interval with daily buckets by default (`--bucket-seconds`), then keep points inside `--start` / `--end`.

```bash
# Senate -> data/senate_odds_history.json
python collect_senate_history.py

# House -> data/house_odds_history.json
python collect_house_history.py

# Optional: subset of races, custom window, also write CSV
python collect_senate_history.py --states Iowa,Texas --start 2026-09-01T00:00:00-04:00 --end 2026-11-04T12:00:00-05:00 --csv
python collect_house_history.py --states FL-22,NY-17 --csv
```

Useful flags: `--out` / `-o` (output path), `--states` (comma-separated subset), `--start` / `--end`, `--csv` (also write a CSV next to the JSON defaults).

### Senate headlines

Queries Google News RSS for each Senate race × calendar day (about 4-5 headlines), writes `data/headlines.json`. Race list comes from `data/senate_odds_history.json` unless you pass `--states`.

```bash
python collect_headlines.py

# Subset of states, or slower if Google rate-limits (429)
python collect_headlines.py --states Iowa,Kansas,Texas
python collect_headlines.py --sleep 2.0
```

Useful flags: `--start` / `--end` (dates), `--min` / `--max` (headlines per day), `--merge` (merge into an existing output file), `--out`.

The odds chart only loads `data/headlines.json` (Senate day clicks).

### Not produced by these scripts

- `data/silver_bulletin.csv` - curated Silver Bulletin series used by the overlay and accuracy chart  
- `data/race_results_2026.json` - resolved race winners for the accuracy strips  
- Nov 2 bar values in `viz/difference.js` - hardcoded snapshot table, not reloaded from the JSON histories  
