#!/usr/bin/env python3
"""Fetch the latest NBA and NFL injury reports and write site/injuries.json.

Source: ESPN's public injuries feed (free, no key). It is unofficial, so if a
request fails the previous injuries.json is kept and the run carries on.

Output:
  {"updated": "2026-12-15T06:30:00Z",
   "nba": [[name, team, status, note, date], ...],
   "nfl": [...]}
"""
import datetime, json, os, sys, urllib.request

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site", "injuries.json")
FEEDS = {
    "nba": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries",
    "nfl": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries",
}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (PropSheet)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def team_of(group, item):
    ath = item.get("athlete") or {}
    t = ath.get("team") or item.get("team") or {}
    return t.get("abbreviation") or t.get("displayName") or group.get("displayName") or ""


def parse(data):
    out = []
    for group in data.get("injuries", []):
        for item in group.get("injuries", []):
            ath = item.get("athlete") or {}
            name = ath.get("displayName") or ath.get("fullName")
            if not name:
                continue
            status = item.get("status") or (item.get("type") or {}).get("description") or ""
            det = item.get("details") or {}
            note = item.get("shortComment") or ""
            if not note:
                bits = [det.get("type"), det.get("location"), det.get("detail")]
                note = " ".join(b for b in bits if b)
            out.append([name, team_of(group, item), status.strip(), note.strip()[:240], (item.get("date") or "")[:25]])
    return out


def main():
    try:
        with open(OUT) as fh:
            prev = json.load(fh)
    except Exception:
        prev = {}
    res = {"updated": prev.get("updated", "")}
    fresh = False
    for lg, url in FEEDS.items():
        try:
            rows = parse(fetch(url))
            if not rows:
                raise ValueError("empty feed")
            res[lg] = rows
            fresh = True
            print(f"{lg}: {len(rows)} injured players")
        except Exception as e:
            res[lg] = prev.get(lg, [])
            print(f"{lg}: kept previous report ({e})", file=sys.stderr)
    if fresh:
        res["updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as fh:
        json.dump(res, fh, separators=(",", ":"))


if __name__ == "__main__":
    main()
