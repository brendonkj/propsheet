# PropSheet

A free, phone-friendly NFL and NBA player prop research app: hit rates, projections, a Pick Score with a public track record, defense vs position, matchups, injuries and saved picks.

**Live site:** https://brendonkj.github.io/propsheet/

## How it works

```
nflverse + hoopR (free public data)
        │  every 30 minutes
        ▼
GitHub Actions runs build_data.py + injuries.py  ──►  site/nfl.json, site/nba.json, site/injuries.json
        │
        ▼
GitHub Pages serves site/ (index.html reads the JSON)
```

- `build_data.py` downloads box scores, schedules, play-by-play, snap counts, rosters and injury reports, then builds compact JSON files. It picks the current NFL and NBA seasons automatically.
- `site/index.html` is the whole app: plain HTML, CSS and JavaScript with no framework and no server.
- `injuries.py` pulls the latest NBA and NFL injury report (ESPN's public feed).
- `.github/workflows/update.yml` reruns both every 30 minutes and republishes the site. If a download fails, the last live data stays up. Nothing to pay for and no server to keep running.

## Features

- Props board for every stat, sorted by Pick Score, projection vs line, streaks or hit rates
- Player pages: game log, chart, alt-line slider, splits, role and usage trends, teammate on/off filter, opponent filter
- Projection that adjusts for defense, pace or Vegas implied points, minutes or snaps, rest and injured teammates
- Pick Score track record: replays recent games using only earlier data and shows how often each score range hit
- Matchups: game context, key injuries with usage bumps, defense profile, offense vs defense report card, position-by-position breakdown
- Standings with last 10, streak, average total and pace, all sortable
- Injury news: who was just ruled out and which teammate's numbers rise without him
- Saved picks that grade themselves

## Run it yourself

```bash
pip install -r requirements.txt
python build_data.py
cd site && python -m http.server 8000   # open http://localhost:8000
```

## Data

- NFL: [nflverse](https://github.com/nflverse) (CC BY 4.0)
- NBA: [sportsdataverse hoopR](https://github.com/sportsdataverse/hoopR-nba-data) (ESPN box scores)

Lines in the app are its own estimates (each player's median over his last 10 games), not sportsbook lines.

PropSheet is for research. No stat makes a pick a sure thing. Need help? Call 1-800-GAMBLER.
