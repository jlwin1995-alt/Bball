"""Refresh PrizePicks NBA lines from PrizePicks' own board  ->  data/raw/odds.csv (book "prizepicks"), no Odds API credits.

    python -m pipeline.pp_refresh [--dry-run] [--feed-file feed.json] [--now 2026-11-29T18:40:00Z]

The Odds API pull is a snapshot, and PrizePicks moves lines between pulls (on one slate 14% of the lines that both sources had had changed). PrizePicks serves its own board as JSON at
partner-api.prizepicks.com/projections (no key; undocumented, so it may change or block at any time). This reads the NBA part of it and, for every game that has NOT tipped off:
  * replaces the PrizePicks line of a (game, player, stat) the Odds API already had with the feed's current STANDARD line (goblin and demon alternates are different bets and are skipped);
  * adds the standard lines the Odds API did not have at all (players it dropped), so they get a projection and a pick like any other.
Games that have started are never touched (their rows are the frozen last pregame line), the feed lists pre-game lines only (a game's lines disappear at tip, nothing is live), and nothing here changes the sportsbook rows.
Prices are the same placeholder (-137) PrizePicks rows already carry. Run it after fetch_odds and before pipeline.lines (odds.yml does), or alone with the workflow's "pp_only" box (free).
Any failure (blocked, changed shape, timeout) prints one line and leaves odds.csv exactly as it was.
"""
import argparse, os, sys
from datetime import datetime, timedelta, timezone
import pandas as pd
import requests
from . import config as C
from .fetch_nba_api import norm

URL = "https://partner-api.prizepicks.com/projections"
LEAGUE_ID = 7                                                       # NBA (1Q, 1H and the other period boards are separate leagues)
STAT = {"Points": "pts", "Rebounds": "reb", "Assists": "ast", "3-PT Made": "fg3m", "Pts+Rebs+Asts": "pra", "Pts+Rebs": "pr",
        "Pts+Asts": "pa", "Rebs+Asts": "ra", "Fantasy Score": "fp"}
TEAM = {"GSW": "GS", "NYK": "NY", "SAS": "SA", "UTA": "UTAH", "NOP": "NO", "WAS": "WSH"}      # PrizePicks abbreviations -> ESPN's (what odds.csv uses)
PRICE = -137
COLS = ["ts", "event", "commence", "game", "home", "away", "player", "stat", "book", "line", "over", "under"]


def parse_feed(d):
    """standard, pre-game, single-player projections in our stats: dicts with player, team, stat, line, start (UTC)"""
    inc = {(i["type"], i["id"]): i["attributes"] for i in d.get("included", [])}
    keep = set(C.ODDS_MARKETS.values())
    out = []
    for p in d.get("data", []):
        try:
            a, rel = p["attributes"], p["relationships"]
            if a.get("odds_type") != "standard" or a.get("status") != "pre_game" or a.get("is_live") or a.get("in_game"): continue
            stat = STAT.get(a.get("stat_type"))
            if stat is None or stat not in keep: continue
            pl = inc.get(("new_player", rel["new_player"]["data"]["id"]))
            if not pl or pl.get("combo") or "/" in (pl.get("team") or ""): continue
            if (pl.get("league") or "NBA") != "NBA": continue
            out.append(dict(player=pl.get("display_name") or pl["name"], team=TEAM.get(pl.get("team"), pl.get("team")), stat=stat, line=float(a["line_score"]),
                            start=datetime.fromisoformat(a["start_time"]).astimezone(timezone.utc), updated=a.get("updated_at") or ""))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def refresh(odds, projs, now):
    """-> (new odds frame, summary dict). Only games with commence > now are touched."""
    ts = now.isoformat(timespec="seconds")
    odds = odds.copy()
    gm = odds.drop_duplicates("event")[["event", "commence", "game", "home", "away"]]
    games = []
    for r in gm.itertuples(index=False):
        t = pd.Timestamp(r.commence).to_pydatetime()
        if t > now: games.append((r.event, t, r.game, r.home, r.away))
    known = {}                                                        # (event, norm name) -> the spelling odds.csv uses
    for r in odds[["event", "player"]].drop_duplicates().itertuples(index=False): known[(r.event, norm(r.player))] = r.player
    latest = {}
    for p in sorted(projs, key=lambda p: p["updated"]): latest[(p["team"], norm(p["player"]), p["stat"], p["start"])] = p     # one line per player, stat and game
    new, no_game = [], set()
    for (team, nm, stat, start), p in latest.items():
        hit = [g for g in games if team in (g[3], g[4]) and abs((g[1] - start).total_seconds()) < 3 * 3600]
        if not hit: no_game.add(team); continue
        ev, commence, game, home, away = hit[0]
        new.append(dict(ts=ts, event=ev, commence=odds.loc[odds.event == ev, "commence"].iloc[0], game=game, home=home, away=away, player=known.get((ev, nm), p["player"]),
                        stat=stat, book="prizepicks", line=p["line"], over=PRICE, under=PRICE, _nm=nm))
    if not new: return odds, dict(games=0, lines=0, changed=0, added=0, no_game=sorted(no_game))
    nd = pd.DataFrame(new)
    key = lambda d: d["event"].astype(str) + "|" + d["_nm"] + "|" + d["stat"]
    odds["_nm"] = odds["player"].map(norm)
    old_pp = odds[odds.book == "prizepicks"]
    oldline = {k: l for k, l in zip(key(old_pp), old_pp["line"])}
    nk = key(nd)
    changed = sum(1 for k, l in zip(nk, nd["line"]) if k in oldline and float(oldline[k]) != float(l))
    added = sum(1 for k in nk if k not in oldline)
    drop = (odds.book == "prizepicks") & key(odds).isin(set(nk))
    out = pd.concat([odds[~drop], nd], ignore_index=True)[COLS + ["_nm"]].drop(columns="_nm")
    return out, dict(games=nd["event"].nunique(), lines=len(nd), changed=changed, added=added, no_game=sorted(no_game))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--feed-file"); ap.add_argument("--now"); ap.add_argument("--raw", default="data/raw")
    a = ap.parse_args()
    now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else datetime.now(timezone.utc)
    path = f"{a.raw}/odds.csv"
    if not os.path.exists(path): print("pp_refresh: no odds.csv, nothing to do"); return
    odds = pd.read_csv(path)
    if odds.empty: print("pp_refresh: odds.csv is empty, nothing to do"); return
    try:
        if a.feed_file:
            import json; d = json.load(open(a.feed_file))
        else:
            r = requests.get(URL, params={"league_id": LEAGUE_ID, "per_page": 10000}, timeout=60, headers={"User-Agent": "nba-pp-refresh/1.0"})
            if not r.ok: print(f"pp_refresh: PrizePicks board returned HTTP {r.status_code}; odds.csv unchanged"); return
            d = r.json()
        projs = parse_feed(d)
    except Exception as e:
        print(f"pp_refresh: PrizePicks board unavailable ({type(e).__name__}: {e}); odds.csv unchanged"); return
    out, s = refresh(odds, projs, now)
    print(f"pp_refresh: board has {len(projs)} standard pre-game lines in our stats; {s['lines']} applied to {s['games']} upcoming games ({s['changed']} moved, {s['added']} new to odds.csv)"
          + (f"; no matching game for teams {s['no_game']}" if s["no_game"] else ""))
    if a.dry_run or not s["lines"]: print("pp_refresh: nothing written"); return
    out.to_csv(path, index=False)


if __name__ == "__main__":
    main()
