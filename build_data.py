#!/usr/bin/env python3
"""Build compact NFL and NBA data files for the Stat Sheet app.

Sources: nflverse (CC BY 4.0) and sportsdataverse hoopR (ESPN box scores).
Writes site/nfl.json and site/nba.json.
"""
import csv, datetime, io, json, os, re, urllib.request
from collections import Counter, defaultdict

import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site")
os.makedirs(OUT, exist_ok=True)
NDEF = 20   # games kept per defense
NLOG = 22   # games kept per NFL player


def exists(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD")) as r:
            return r.status == 200
    except Exception:
        return False


# Seasons pick themselves: the newest one whose files are published.
# NFL season Y runs Sep Y to Feb Y+1. hoopR names an NBA season by the year it ends (2026-27 = 2027).
_T = datetime.date.today()
CYI = _T.year if _T.month >= 8 else _T.year - 1
if not exists(f"https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{CYI}.csv"):
    CYI -= 1
CY, PY = str(CYI), str(CYI - 1)
NB = _T.year + 1 if _T.month >= 10 else _T.year
if not exists(f"https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-data/main/nba/player_box/parquet/player_box_{NB}.parquet"):
    NB -= 1


def get(url):
    with urllib.request.urlopen(url) as r:
        return r.read()


def rows(url):
    return list(csv.DictReader(io.StringIO(get(url).decode())))


def f(v, nd=0):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return 0
    if x != x:
        return 0
    return round(x, nd) if nd else int(round(x))


def norm(n):
    return re.sub(r"[^a-z]", "", re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", (n or "").lower()))


def pq_read(raw, cols):
    import pyarrow.parquet as pq
    return pq.read_table(io.BytesIO(raw), columns=cols).to_pandas()


def avg_of(log, i):
    return sum(g[i] for g in log) / max(1, len(log))


# =================================================================== NFL
# Offense log:  0 season 1 week 2 opp 3 home 4 role | 5 cmp 6 att 7 pass yds 8 pass td 9 int 10 sacks taken
#               11 carries 12 rush yds 13 rush td 14 targets 15 rec 16 rec yds 17 rec td 18 fumbles lost
#               19 fantasy std 20 fantasy ppr
# Kicker log:   0-4 head | 5 fg made 6 fg att 7 fg long 8 pat made 9 pat att
# Defender log: 0-4 head | 5 solo 6 assists 7 sacks 8 int 9 passes defended 10 tackles for loss 11 qb hits
# Defense allowed per group per game (16): 0 std 1 ppr 2 cmp 3 att 4 pass yds 5 pass td 6 int 7 sacks
#   8 carries 9 rush yds 10 rush td 11 targets 12 rec 13 rec yds 14 rec td 15 kick pts
NFL_GROUPS = ["QB", "RB", "RB1", "RB2", "WR", "WR1", "WR2", "WR3", "TE", "TE1", "K"]
NFL_W = 16


def build_nfl():
    B = "https://github.com/nflverse/nflverse-data/releases/download"
    sched = [g for g in rows(f"{B}/schedules/games.csv") if g["season"] in (PY, CY)]
    teams_raw = rows("https://raw.githubusercontent.com/nflverse/nflverse-pbp/master/teams_colors_logos.csv")
    stats = rows(f"{B}/stats_player/stats_player_week_{PY}.csv") + rows(f"{B}/stats_player/stats_player_week_{CY}.csv")

    gmeta = {g["game_id"]: g for g in sched}
    abbrs = {g["home_team"] for g in sched} | {g["away_team"] for g in sched}
    teams = {}
    for t in teams_raw:
        if t["team_abbr"] in abbrs and t["team_abbr"] not in teams:
            teams[t["team_abbr"]] = {"name": t["team_name"], "nick": t["team_nick"], "div": t["team_division"], "color": t["team_color"]}

    sc = lambda v: None if v in ("", "NA") else int(v)
    fl = lambda v: None if v in ("", "NA") else float(v)
    games = [[g["game_id"], int(g["week"]), g["game_type"], g["gameday"], g["gametime"], g["away_team"], g["home_team"],
              sc(g["away_score"]), sc(g["home_score"]), fl(g["total_line"]), fl(g["spread_line"]), g["roof"], g["surface"],
              fl(g["temp"]), fl(g["wind"])] for g in sched if g["season"] == CY]

    stats = [r for r in stats if r["game_id"] in gmeta and r["opponent_team"]]

    snaps = {}
    for yr in (PY, CY):
        for r in rows(f"{B}/snap_counts/snap_counts_{yr}.csv"):
            snaps[(r["game_id"], r["team"], norm(r["player"]))] = round(100 * f(r["offense_pct"], 3))
    team_car = defaultdict(int)
    plays = defaultdict(int)
    for r in stats:
        team_car[(r["team"], r["game_id"])] += f(r["carries"])
        if r["position"] in ("QB", "RB", "WR", "TE"):
            plays[(r["team"], r["game_id"])] += f(r["attempts"]) + f(r["sacks_suffered"]) + f(r["carries"])
    pace = defaultdict(list)
    for (team, gid), n in plays.items():
        pace[team].append([gid, n, plays.get((gmeta[gid]["home_team"] if gmeta[gid]["away_team"] == team else gmeta[gid]["away_team"], gid), 0)])
    pace = {t: sorted(v, key=lambda x: gmeta[x[0]]["gameday"], reverse=True)[:NDEF] for t, v in pace.items()}

    # usage roles per team-game: RB1/RB2 by touches, WR1-3 and TE1 by targets
    role = {}
    by_tg = defaultdict(list)
    for r in stats:
        by_tg[(r["team"], r["game_id"])].append(r)
    for lst in by_tg.values():
        rbs = sorted([r for r in lst if r["position"] == "RB"], key=lambda r: -(f(r["carries"]) + f(r["targets"])))
        wrs = sorted([r for r in lst if r["position"] == "WR"], key=lambda r: -(f(r["targets"]) * 1000 + f(r["receiving_yards"])))
        tes = sorted([r for r in lst if r["position"] == "TE"], key=lambda r: -(f(r["targets"]) * 1000 + f(r["receiving_yards"])))
        for i, r in enumerate(rbs[:2]):
            role[(r["player_id"], r["game_id"])] = f"RB{i+1}"
        for i, r in enumerate(wrs[:3]):
            role[(r["player_id"], r["game_id"])] = f"WR{i+1}"
        for r in tes[:1]:
            role[(r["player_id"], r["game_id"])] = "TE1"

    defense = defaultdict(lambda: defaultdict(lambda: [0.0] * (len(NFL_GROUPS) * NFL_W)))
    for r in stats:
        pos = r["position"]
        if pos not in ("QB", "RB", "WR", "TE", "K"):
            continue
        groups = [pos]
        rl = role.get((r["player_id"], r["game_id"]))
        if rl:
            groups.append(rl)
        vals = [f(r["fantasy_points"], 2), f(r["fantasy_points_ppr"], 2), f(r["completions"]), f(r["attempts"]),
                f(r["passing_yards"]), f(r["passing_tds"]), f(r["passing_interceptions"]), f(r["sacks_suffered"]),
                f(r["carries"]), f(r["rushing_yards"]), f(r["rushing_tds"]), f(r["targets"]), f(r["receptions"]),
                f(r["receiving_yards"]), f(r["receiving_tds"]), 3 * f(r["fg_made"]) + f(r["pat_made"])]
        a = defense[r["opponent_team"]][r["game_id"]]
        for g in groups:
            o = NFL_GROUPS.index(g) * NFL_W
            for i, v in enumerate(vals):
                a[o + i] += v
    dfn = {}
    for team, gm in defense.items():
        lst = sorted(gm.items(), key=lambda kv: gmeta[kv[0]]["gameday"], reverse=True)[:NDEF]
        dfn[team] = [[gid] + [round(x, 1) for x in a] for gid, a in lst]

    # quarter splits from play-by-play: per (game, player) -> [pass yds x4, rush yds x4, rec yds x4, receptions x4]
    import pyarrow.parquet as pq
    qsplit = defaultdict(lambda: [0] * 16)
    for yr in (PY, CY):
        t = pq.read_table(io.BytesIO(get(f"{B}/pbp/play_by_play_{yr}.parquet")),
                          columns=["game_id", "qtr", "passer_player_id", "passing_yards", "rusher_player_id", "rushing_yards",
                                   "receiver_player_id", "receiving_yards", "complete_pass"]).to_pandas()
        t = t[t.qtr.between(1, 4)]
        for r in t.itertuples():
            q = int(r.qtr) - 1
            if isinstance(r.passer_player_id, str) and r.passing_yards == r.passing_yards:
                qsplit[(r.game_id, r.passer_player_id)][q] += r.passing_yards
            if isinstance(r.rusher_player_id, str) and r.rushing_yards == r.rushing_yards:
                qsplit[(r.game_id, r.rusher_player_id)][4 + q] += r.rushing_yards
            if isinstance(r.receiver_player_id, str):
                if r.receiving_yards == r.receiving_yards:
                    qsplit[(r.game_id, r.receiver_player_id)][8 + q] += r.receiving_yards
                if r.complete_pass == 1:
                    qsplit[(r.game_id, r.receiver_player_id)][12 + q] += 1

    by_player = defaultdict(list)
    for r in stats:
        by_player[r["player_id"]].append(r)
    players = []
    for pid, lst in by_player.items():
        lst.sort(key=lambda r: gmeta[r["game_id"]]["gameday"], reverse=True)
        if not any(r["season"] == CY for r in lst):
            continue
        m = lst[0]
        pos, grp = m["position"], m["position_group"]
        head = lambda r, tag: [int(r["season"]), int(r["week"]), r["opponent_team"],
                               1 if gmeta[r["game_id"]]["home_team"] == r["team"] else 0, tag]
        if pos in ("QB", "RB", "WR", "TE"):
            kind = "o"
            log = [head(r, role.get((pid, r["game_id"]), pos)) + [
                f(r["completions"]), f(r["attempts"]), f(r["passing_yards"]), f(r["passing_tds"]),
                f(r["passing_interceptions"]), f(r["sacks_suffered"]), f(r["carries"]), f(r["rushing_yards"]),
                f(r["rushing_tds"]), f(r["targets"]), f(r["receptions"]), f(r["receiving_yards"]), f(r["receiving_tds"]),
                f(r["fumbles_lost_total"]), f(r["fantasy_points"], 1), f(r["fantasy_points_ppr"], 1),
                round(100 * f(r["target_share"], 3)), snaps.get((r["game_id"], r["team"], norm(r["player_display_name"])), -1),
                round(100 * f(r["carries"]) / team_car[(r["team"], r["game_id"])]) if team_car[(r["team"], r["game_id"])] else 0]
                for r in lst[:NLOG]]
            if pos == "QB" and avg_of(log, 6) < 8:
                continue
            if pos != "QB" and avg_of(log, 11) + avg_of(log, 14) < 1.5:
                continue
        elif pos == "K":
            kind = "k"
            log = [head(r, "K") + [f(r["fg_made"]), f(r["fg_att"]), f(r["fg_long"]), f(r["pat_made"]), f(r["pat_att"])]
                   for r in lst[:NLOG]]
        elif grp in ("LB", "DB", "DL"):
            kind = "d"
            log = [head(r, grp) + [f(r["def_tackles_solo"]), f(r["def_tackle_assists"]), f(r["def_sacks"], 1),
                                   f(r["def_interceptions"]), f(r["def_pass_defended"]), f(r["def_tackles_for_loss"]),
                                   f(r["def_qb_hits"])] for r in lst[:NLOG]]
            if sum(g[5] + g[6] + g[7] for g in log[:10]) < 3:
                continue
            pos = grp
        else:
            continue
        if len(log) < 3:
            continue
        roles = Counter(g[4] for g in log[:5] if g[0] == CYI)
        pl = {"id": pid, "n": m["player_display_name"] or m["player_name"], "p": pos, "k": kind,
              "t": m["team"], "r": roles.most_common(1)[0][0] if roles else pos, "g": log}
        if kind == "o":
            pl["q"] = [[int(round(x)) for x in qsplit[(r["game_id"], pid)]] if (r["game_id"], pid) in qsplit else None
                       for r in lst[:len(log)]]
        players.append(pl)

    # ---- injuries: latest official injury report + roster status + missed games
    inj = rows(f"{B}/injuries/injuries_{CY}.csv")
    last_wk = defaultdict(int)
    for r in inj:
        last_wk[r["team"]] = max(last_wk[r["team"]], int(r["week"]))
    report = {r["gsis_id"]: r for r in inj if int(r["week"]) == last_wk[r["team"]]}
    ros = rows(f"{B}/weekly_rosters/roster_weekly_{CY}.csv")
    rwk = max(int(r["week"]) for r in ros)
    rstatus = {r["gsis_id"]: r["status"] for r in ros if int(r["week"]) == rwk}
    team_dates = defaultdict(list)
    for g in sched:
        if g["season"] == CY and g["home_score"] not in ("", "NA"):
            team_dates[g["home_team"]].append(g["gameday"]); team_dates[g["away_team"]].append(g["gameday"])
    for pl in players:
        mine = [gmeta[gid]["gameday"] for gid in (r["game_id"] for r in by_player[pl["id"]]) if gmeta[gid]["season"] == CY]
        last = max(mine) if mine else ""
        missed = sum(1 for d in team_dates[pl["t"]] if d > last)
        rep = report.get(pl["id"])
        hurt = ((rep or {}).get("report_primary_injury") or (rep or {}).get("practice_primary_injury") or "").strip()
        info = None
        if rstatus.get(pl["id"]) == "RES":
            info = {"s": "IR", "d": "On injured reserve" + (f" ({hurt.lower()})" if hurt else "")}
        elif rep and rep["report_status"] in ("Out", "Doubtful", "Questionable"):
            code = {"Out": "OUT", "Doubtful": "D", "Questionable": "Q"}[rep["report_status"]]
            info = {"s": code, "d": f"{rep['report_status']}{' (' + hurt.lower() + ')' if hurt else ''}, week {rep['week']} injury report"}
        if missed:
            info = info or {"s": "MISS", "d": ""}
            info["m"] = missed
        if info:
            pl["inj"] = info

    # ---- weather per game, keyed season|week|team (from play-by-play game notes)
    import pyarrow.parquet as pq
    wx = {}
    for yr in (PY, CY):
        t = pq.read_table(io.BytesIO(get(f"{B}/pbp/play_by_play_{yr}.parquet")),
                          columns=["game_id", "weather", "temp", "wind", "roof"]).to_pandas().drop_duplicates("game_id")
        for r in t.itertuples():
            g = gmeta.get(r.game_id)
            if not g:
                continue
            text = str(r.weather or "")
            tm = re.search(r"Temp:\s*(-?\d+)", text)
            wm = re.search(r"Wind:\D*?(\d+)\s*mph", text, re.I)
            temp = int(tm.group(1)) if tm else (None if r.temp != r.temp or r.temp is None else int(r.temp))
            wind = int(wm.group(1)) if wm else (None if r.wind != r.wind or r.wind is None else int(r.wind))
            cond = text.split("Temp:")[0].strip().rstrip(".,")
            low = cond.lower()
            kind = "in" if r.roof in ("dome", "closed") else "snow" if re.search(r"snow|flurr|sleet|ice", low) \
                else "rain" if re.search(r"rain|drizzle|shower|storm|thunder|wet", low) and not re.search(r"possib|chance|later|earlier", low) else "out"
            for team in (g["home_team"], g["away_team"]):
                wx[f'{g["season"]}|{g["week"]}|{team}'] = [kind, temp, wind, cond[:40]]

    return {"season": CYI, "updated": max(g[3] for g in games if g[8] is not None), "teams": teams, "games": games,
            "groups": NFL_GROUPS, "w": NFL_W, "players": players, "defense": dfn, "pace": pace, "wx": wx}


# =================================================================== NBA
# Log: 0 date 1 opp 2 home 3 min 4 pts 5 reb 6 oreb 7 dreb 8 ast 9 stl 10 blk 11 tov
#      12 3pm 13 3pa 14 fgm 15 fga 16 ftm 17 fta 18 fouls 19 +/- 20 starter
# Defense allowed per position (PG SG SF PF C) per game (14): 0 fantasy 1 pts 2 reb 3 ast 4 stl 5 blk 6 tov
#   7 3pm 8 3pa 9 fgm 10 fga 11 ftm 12 fta 13 oreb
NBA_GROUPS = ["PG", "SG", "SF", "PF", "C"]
NBA_W = 14


def inches(h):
    m = re.match(r"(\d+)' ?(\d+)", str(h or ""))
    return int(m.group(1)) * 12 + int(m.group(2)) if m else None


def build_nba():
    base = "https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-data/main/nba"
    pb = pd.read_parquet(io.BytesIO(get(f"{base}/player_box/parquet/player_box_{NB}.parquet")))
    sc = pd.read_parquet(io.BytesIO(get(f"{base}/schedules/parquet/nba_schedule_{NB}.parquet")))
    ro = pd.read_parquet(io.BytesIO(get(f"{base}/rosters/parquet/rosters_{NB}.parquet")))
    height = {str(r.athlete_id): inches(r.height) for r in ro.itertuples()}
    jersey = {str(r.athlete_id): str(r.jersey or "") for r in ro.itertuples()}

    teams = {}
    for r in pb.drop_duplicates("team_abbreviation").itertuples():
        teams[r.team_abbreviation] = {"name": r.team_display_name, "nick": r.team_name, "color": "#" + (r.team_color or "555555")}
    games = []
    for g in sc.itertuples():
        done = bool(g.status_type_completed)
        games.append([str(g.game_id), str(g.game_date), g.game_date_time.strftime("%-I:%M %p"), g.away_abbreviation,
                      g.home_abbreviation, int(g.away_score) if done else None, int(g.home_score) if done else None])

    # last season's box scores too, for player logs only (vs-team history, splits); defense and pace stay this season
    pb_prev = pd.read_parquet(io.BytesIO(get(f"{base}/player_box/parquet/player_box_{NB-1}.parquet")))
    cur_ids = set(pb.game_id.astype(str))
    def clean(x):
        x = x[(~x.did_not_play.fillna(False)) & (x.minutes.fillna(0) > 0)].copy()
        for c in ["points", "rebounds", "offensive_rebounds", "defensive_rebounds", "assists", "steals", "blocks", "turnovers",
                  "three_point_field_goals_made", "three_point_field_goals_attempted", "field_goals_made", "field_goals_attempted",
                  "free_throws_made", "free_throws_attempted", "fouls", "minutes", "team_score", "opponent_team_score"]:
            x[c] = x[c].fillna(0)
        x["aid"] = x.athlete_id.astype("int64").astype(str)
        x["gd"] = x.game_date.astype(str)
        x["fp"] = (x.points + 1.2 * x.rebounds + 1.5 * x.assists + 3 * x.steals + 3 * x.blocks - x.turnovers).round(1)
        return x
    allp = pd.concat([clean(pb), clean(pb_prev)], ignore_index=True)
    played = pb[(~pb.did_not_play.fillna(False)) & (pb.minutes.fillna(0) > 0)].copy()
    for c in ["points", "rebounds", "offensive_rebounds", "defensive_rebounds", "assists", "steals", "blocks", "turnovers",
              "three_point_field_goals_made", "three_point_field_goals_attempted", "field_goals_made", "field_goals_attempted",
              "free_throws_made", "free_throws_attempted", "fouls", "minutes"]:
        played[c] = played[c].fillna(0)
    played["aid"] = played.athlete_id.astype(str)
    played["gd"] = played.game_date.astype(str)
    played["fp"] = (played.points + 1.2 * played.rebounds + 1.5 * played.assists + 3 * played.steals
                    + 3 * played.blocks - played.turnovers).round(1)

    # team totals per game -> usage and pace
    tt = allp.groupby(["team_abbreviation", "game_id"])[["field_goals_attempted", "free_throws_attempted", "turnovers",
                                                          "offensive_rebounds", "minutes"]].sum()
    tt["poss"] = tt.field_goals_attempted + 0.44 * tt.free_throws_attempted - tt.offensive_rebounds + tt.turnovers
    gdate = dict(zip(played.game_id, played.gd))
    gopp = {}
    for r in played[["team_abbreviation", "game_id", "opponent_team_abbreviation"]].drop_duplicates().itertuples():
        gopp[(r.team_abbreviation, r.game_id)] = r.opponent_team_abbreviation
    pace = defaultdict(list)
    for (team, gid), r in tt.iterrows():
        if gid not in gdate:
            continue
        o = tt.loc[(gopp[(team, gid)], gid)] if (gopp.get((team, gid)), gid) in tt.index else r
        mins = max(r.minutes, 240) / 5
        pace[team].append([str(gid), gdate[gid], round(48 * (r.poss + o.poss) / 2 / mins, 1), round(r.poss, 1)])
    pace = {t: sorted(v, key=lambda x: x[1], reverse=True)[:NDEF] for t, v in pace.items()}

    def usage(r):
        t = tt.loc[(r.team_abbreviation, r.game_id)]
        den = r.minutes * (t.field_goals_attempted + 0.44 * t.free_throws_attempted + t.turnovers)
        return round(100 * (r.field_goals_attempted + 0.44 * r.free_throws_attempted + r.turnovers) * (max(t.minutes, 240) / 5) / den, 1) if den else 0

    # estimate PG / SG / SF / PF / C: the free feed only lists G / F / C
    tot = played.groupby("aid")[["minutes", "assists", "rebounds"]].sum()
    pos_of = {}
    for aid, grp in played.groupby("aid"):
        s = grp.athlete_position_abbreviation.dropna()
        base_pos = s.mode().iloc[0] if len(s) else "F"
        mins = max(1.0, tot.loc[aid, "minutes"])
        a36, r36, h = 36 * tot.loc[aid, "assists"] / mins, 36 * tot.loc[aid, "rebounds"] / mins, height.get(aid)
        if base_pos == "C":
            p = "C"
        elif base_pos == "G":
            p = "PG" if a36 >= 6.0 or (h and h <= 75 and a36 >= 4.0) else "SG"
        else:
            p = "PF" if (h and h >= 81) or r36 >= 8.5 else "SF"
        pos_of[aid] = p
    played["pos5"] = played.aid.map(pos_of)

    # quarter splits from play-by-play: per (game, player) -> [pts x4, reb x4, ast x4, 3pm x4]
    pbp = pq_read(get(f"{base}/pbp/parquet/play_by_play_{NB}.parquet"),
                  ["game_id", "period_number", "scoring_play", "score_value", "shooter_player_id", "is_made_shot",
                   "rebound_player_id", "is_rebound", "assist_player_id"])
    pbp = pbp[pbp.period_number.between(1, 4)]
    nq = defaultdict(lambda: [0] * 16)
    for r in pbp.itertuples():
        q, gid = int(r.period_number) - 1, int(r.game_id)
        if r.scoring_play and r.shooter_player_id == r.shooter_player_id and r.shooter_player_id is not None:
            k = nq[(gid, str(int(r.shooter_player_id)))]
            k[q] += int(r.score_value or 0)
            if r.is_made_shot and int(r.score_value or 0) == 3:
                k[12 + q] += 1
        if r.is_rebound and r.rebound_player_id == r.rebound_player_id and r.rebound_player_id is not None:
            nq[(gid, str(int(r.rebound_player_id)))][4 + q] += 1
        if r.is_made_shot and r.assist_player_id == r.assist_player_id and r.assist_player_id is not None:
            nq[(gid, str(int(r.assist_player_id)))][8 + q] += 1

    players = []
    cur_aids = set(played.aid)
    for aid, grp in allp[allp.aid.isin(cur_aids)].groupby("aid"):
        grp = grp.sort_values("game_date_time", ascending=False)
        top = grp.iloc[0]
        log = [[r.gd, r.opponent_team_abbreviation, 1 if r.home_away == "home" else 0, f(r.minutes), f(r.points),
                f(r.rebounds), f(r.offensive_rebounds), f(r.defensive_rebounds), f(r.assists), f(r.steals), f(r.blocks),
                f(r.turnovers), f(r.three_point_field_goals_made), f(r.three_point_field_goals_attempted),
                f(r.field_goals_made), f(r.field_goals_attempted), f(r.free_throws_made), f(r.free_throws_attempted),
                f(r.fouls), f(r.plus_minus), 1 if r.starter else 0, usage(r), r.team_abbreviation,
                int(r.team_score - r.opponent_team_score)] for r in grp.itertuples()]
        h = height.get(aid)
        players.append({"id": aid, "n": top.athlete_display_name, "p": pos_of[aid], "t": top.team_abbreviation,
                        "j": jersey.get(aid) or str(top.athlete_jersey or ""), "h": f"{h // 12}'{h % 12}\"" if h else "",
                        "g": log, "q": [nq.get((int(r.game_id), aid)) if str(r.game_id) in cur_ids else None for r in grp.itertuples()]})

    # ---- availability: consecutive team games missed, with the listed reason
    done = sc[sc.status_type_completed.astype(bool)]
    tgames = defaultdict(list)
    for g in done.itertuples():
        tgames[g.home_abbreviation].append((str(g.game_date), int(g.game_id)))
        tgames[g.away_abbreviation].append((str(g.game_date), int(g.game_id)))
    played_set = set(zip(played.aid, played.game_id.astype(int)))
    dnp = pb[pb.did_not_play.fillna(False)]
    reason = {(str(r.athlete_id), int(r.game_id)): str(r.reason or "") for r in dnp.itertuples()}
    for pl in players:
        tg = sorted(tgames[pl["t"]], reverse=True)
        missed, why = 0, ""
        for d, gid in tg:
            if (pl["id"], gid) in played_set:
                break
            missed += 1
            why = why or reason.get((pl["id"], gid), "")
        if not missed:
            continue
        coach = why.upper().startswith("COACH")
        if coach and missed < 3:
            continue
        info = {"s": "MISS" if coach or not why else "OUT", "m": missed,
                "d": ("" if coach or not why else why.capitalize())}
        pl["inj"] = info

    dfn = {}
    for team, grp in played.groupby("opponent_team_abbreviation"):
        out = []
        for gid, gg in grp.groupby("game_id"):
            a = [0.0] * (len(NBA_GROUPS) * NBA_W)
            for r in gg.itertuples():
                o = NBA_GROUPS.index(r.pos5) * NBA_W
                vals = (r.fp, r.points, r.rebounds, r.assists, r.steals, r.blocks, r.turnovers,
                        r.three_point_field_goals_made, r.three_point_field_goals_attempted, r.field_goals_made,
                        r.field_goals_attempted, r.free_throws_made, r.free_throws_attempted, r.offensive_rebounds)
                for i, v in enumerate(vals):
                    a[o + i] += v
            out.append([str(gid), str(gg.gd.iloc[0])] + [round(x, 1) for x in a])
        out.sort(key=lambda x: x[1], reverse=True)
        dfn[team] = [[x[0]] + x[2:] for x in out[:NDEF]]

    # ---- shot types allowed, per defense per game (newest first)
    # [rimA, rimM, shortA, shortM, midA, midM, 3A, 3M, ftA, ftM, fast-break pts, 2nd-chance pts, total pts]
    sp = pq_read(get(f"{base}/pbp/parquet/play_by_play_{NB}.parquet"),
                 ["game_id", "game_date", "team_id", "home_team_id", "away_team_id", "home_team_abbrev", "away_team_abbrev",
                  "is_field_goal", "is_made_shot", "is_free_throw", "scoring_play", "score_value", "shot_distance",
                  "points_attempted", "is_transition", "is_second_chance_play", "shot_family"])
    shots = defaultdict(lambda: [0] * 13)
    sdate = {}
    for r in sp.itertuples():
        if r.team_id != r.team_id or r.team_id is None:
            continue
        off_home = int(r.team_id) == int(r.home_team_id)
        dteam = r.away_team_abbrev if off_home else r.home_team_abbrev
        key = (dteam, int(r.game_id))
        sdate[key] = str(r.game_date)[:10]
        a = shots[key]
        if r.is_field_goal is True:
            made = 1 if r.is_made_shot is True else 0
            if r.points_attempted == 3:
                a[6] += 1; a[7] += made
            else:
                dist = r.shot_distance if r.shot_distance == r.shot_distance and r.shot_distance is not None else 10
                if dist <= 4 or r.shot_family in ("layup", "dunk", "tip"):
                    a[0] += 1; a[1] += made
                elif dist < 15:
                    a[2] += 1; a[3] += made
                else:
                    a[4] += 1; a[5] += made
        elif r.is_free_throw is True:
            a[8] += 1; a[9] += 1 if r.scoring_play is True else 0
        if r.scoring_play is True:
            pts = int(r.score_value or 0)
            a[12] += pts
            if r.is_transition is True:
                a[10] += pts
            if r.is_second_chance_play is True:
                a[11] += pts
    shot_by = defaultdict(list)
    for (team, gid), v in shots.items():
        shot_by[team].append([str(gid), sdate[(team, gid)]] + v)
    shot_by = {t: [x[:1] + x[2:] for x in sorted(v, key=lambda x: x[1], reverse=True)[:NDEF]] for t, v in shot_by.items()}

    return {"season": NB, "sstart": str(played.game_date.min()), "updated": str(played.game_date.max()), "teams": teams, "games": games, "groups": NBA_GROUPS,
            "w": NBA_W, "players": players, "defense": dfn, "pace": pace, "shots": shot_by}


for name, fn in (("nfl", build_nfl), ("nba", build_nba)):
    data = fn()
    path = os.path.join(OUT, f"{name}.json")
    with open(path, "w") as fh:
        json.dump(data, fh, separators=(",", ":"))
    print(name, len(data["players"]), "players,", os.path.getsize(path) // 1024, "KB, through", data["updated"])
