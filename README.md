# Midterm odds, Oct 26–Nov 4 2026

A static chart of Polymarket.com Senate and House win probabilities from October 26 through November 4, 2026, noon Eastern. Pick a race, hover a day, and click it for that day’s headlines.

The page is `viz/`. The collectors use Polymarket.com’s public Gamma and Data APIs. The `politician` field retains the candidate names from the earlier datasets; for House races and most Senate races, those names label party-winner market prices. Alaska Senate uses candidate-winner markets. Refreshed history data also includes the exact market question for each point. Headlines are precollected Google News results, four or five per race per day.

## Open it

From the repo root:

```bash
python -m http.server 8000
```

Then open http://127.0.0.1:8000/viz/. Opening the HTML file directly will not load the JSON.

On Vercel the site is static. `/` redirects to `/viz/`.

## Data

| File | Contents |
| --- | --- |
| `data/senate_odds_history.json` | Senate market prices, about every 3 hours |
| `data/house_odds_history.json` | House prices for the same window |
| `data/silver_bulletin.csv` | Daily Silver Bulletin D/R averages |
| `data/headlines.json` | Senate headlines (day click on the odds chart) |
| `data/race_results_2026.json` | Resolved winners for the accuracy chart |

The collectors are restricted to the House districts and Senate states already represented in the existing odds datasets. History uses Polymarket’s `max` interval with 3-hour buckets, then filters points to the requested dates.

Refresh the odds files with `collect_senate_history.py` and `collect_house_history.py`. The odds collectors are restricted to races already in the checked-in datasets. Headlines use `collect_headlines.py`. These scripts are for local collection. The deployed site does not run them.
