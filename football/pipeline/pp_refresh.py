"""Refresh PrizePicks NFL and college lines from PrizePicks' own board  ->  data/raw/odds.csv and data/raw/cfb_odds.csv (book "prizepicks"), no Odds API credits.

    python -m pipeline.pp_refresh [--league nfl|cfb|both] [--dry-run] [--feed-file feed.json] [--now 2026-12-03T18:40:00Z]

The Odds API pull is a snapshot, and PrizePicks moves lines between pulls. PrizePicks serves its own board as JSON at partner-api.prizepicks.com/projections (no key; undocumented, so it may
change or block at any time): league 9 is the NFL, league 15 college football. For every game that has NOT started this reads the board's STANDARD single-player lines in our markets and
  * replaces the PrizePicks line of a (game, player, stat) the Odds API already had with the board's current line (goblin and demon alternates are different bets and are skipped);
  * adds the standard lines the Odds API did not have at all (players it dropped), so they get a projection and a lean like any other.
Games that have started are never touched (their rows are the frozen last pregame line), the board lists pre-game lines only, and the sportsbook rows are never changed. Prices are the
placeholder (-137) PrizePicks rows already carry. Runs after fetch_odds and before the rebuild (football-odds.yml does), or alone with the workflow's "pp_only" box (free). Any failure (blocked,
changed shape, timeout) prints one line and leaves the odds file exactly as it was.
NFL also pulls the volume markets PrizePicks posts and the Odds API does not (Rec Targets, Rush Attempts, Pass Attempts; config.PP_VOLUME_MARKETS), as PrizePicks-only lines with no consensus.
"""
import argparse, csv, os, re
from datetime import datetime, timezone
import requests
from . import config as C

URL = "https://partner-api.prizepicks.com/projections"
PRICE = -137
COLS = ["ts", "event", "commence", "game", "home", "away", "player", "stat", "book", "line", "over", "under"]
STAT = {"Receptions": "rec", "Receiving Yards": "recY", "Rush Yards": "rushY", "Pass Yards": "passY", "Pass Completions": "comp",
        "Rec Targets": "tgt", "Rush Attempts": "car", "Pass Attempts": "att"}      # PrizePicks "Sacks" are defenders' sacks: not our quarterback-sacks market, so not pulled
NFL_TEAM = {"JAC": "JAX", "WSH": "WAS", "LAR": "LA", "OAK": "LV", "SD": "LAC", "STL": "LA"}              # PrizePicks abbreviations -> nflverse's (what odds.csv uses)
LEAGUES = {
    "nfl": dict(id=9, tag="NFL", file="odds.csv", stats={v[0] for v in [*C.ODDS_MARKETS.values(), *C.PP_VOLUME_MARKETS.values()]}),
    "cfb": dict(id=15, tag="CFB", file="cfb_odds.csv", stats={C.ODDS_MARKETS[m][0] for m in C.CFB_ODDS_MARKETS}),
}


def norm(s):
    """Names differ between feeds; strip everything that is not a letter, and generational suffixes."""
    s = re.sub(r"[^a-z ]", "", str(s or "").lower())
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", s)
    return re.sub(r"\s+", " ", s).strip()


def parse_feed(d, league):
    """standard, pre-game, single-player projections in our stats: dicts with player, team, market (school), stat, line, start (UTC)"""
    cfg = LEAGUES[league]
    inc = {(i["type"], i["id"]): i["attributes"] for i in d.get("included", [])}
    out = []
    for p in d.get("data", []):
        try:
            a, rel = p["attributes"], p["relationships"]
            if a.get("odds_type") != "standard" or a.get("status") != "pre_game" or a.get("is_live") or a.get("in_game"):
                continue
            stat = STAT.get(a.get("stat_type"))
            if stat is None or stat not in cfg["stats"]:
                continue
            pl = inc.get(("new_player", rel["new_player"]["data"]["id"]))
            if not pl or pl.get("combo") or "/" in (pl.get("team") or "") or pl.get("league") != cfg["tag"]:
                continue
            team = pl.get("team") or ""
            out.append(dict(player=pl.get("display_name") or pl["name"], team=NFL_TEAM.get(team, team), market=pl.get("market") or "", stat=stat, line=float(a["line_score"]),
                            start=datetime.fromisoformat(a["start_time"]).astimezone(timezone.utc), updated=a.get("updated_at") or ""))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def read_rows(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def write_rows(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)


def same_team(market, name):
    """a college school ("Iowa State") against the odds file's team name ("Iowa State Cyclones" or "Iowa State")"""
    a, b = norm(market), norm(name)
    return bool(a) and bool(b) and (a == b or b.startswith(a + " ") or a.startswith(b + " "))


def refresh(rows, projs, now, league):
    """-> (new rows, summary dict). Only games with commence > now are touched."""
    ts = now.isoformat(timespec="seconds")
    games = {}
    for r in rows:
        try:
            t = datetime.fromisoformat(r["commence"].replace("Z", "+00:00"))
        except ValueError:
            continue
        if t > now:
            games.setdefault(r["event"], dict(commence=r["commence"], t=t, game=r["game"], home=r["home"], away=r["away"]))
    known = {}                                                      # (event, norm name) -> the spelling the odds file uses
    for r in rows:
        if r["event"] in games:
            known[(r["event"], norm(r["player"]))] = r["player"]
    latest = {}
    for p in sorted(projs, key=lambda p: p["updated"]):
        latest[(p["team"], p["market"], norm(p["player"]), p["stat"], p["start"])] = p                   # one line per player, stat and game
    new, no_game = [], set()
    for (team, market, nm, stat, start), p in latest.items():
        near = {ev: g for ev, g in games.items() if abs((g["t"] - start).total_seconds()) < 3 * 3600}
        ev = next((e for e in near if (e, nm) in known), None)                                            # the odds file already lists this player in a game at that time
        if ev is None:
            if league == "nfl":
                ev = next((e for e, g in near.items() if team in (g["home"], g["away"])), None)
            else:
                ev = next((e for e, g in near.items() if same_team(market, g["home"]) or same_team(market, g["away"])), None)
        if ev is None:
            no_game.add(market if league == "cfb" else team)
            continue
        g = games[ev]
        new.append(dict(ts=ts, event=ev, commence=g["commence"], game=g["game"], home=g["home"], away=g["away"], player=known.get((ev, nm), p["player"]),
                        stat=stat, book="prizepicks", line=p["line"], over=PRICE, under=PRICE, _nm=nm))
    if not new:
        return rows, dict(games=0, lines=0, changed=0, added=0, no_game=sorted(no_game))
    key = lambda ev, nm, stat: f"{ev}|{nm}|{stat}"
    old = {key(r["event"], norm(r["player"]), r["stat"]): float(r["line"]) for r in rows if r["book"] == "prizepicks"}
    nk = {key(n["event"], n["_nm"], n["stat"]) for n in new}
    changed = sum(1 for n in new if key(n["event"], n["_nm"], n["stat"]) in old and old[key(n["event"], n["_nm"], n["stat"])] != float(n["line"]))
    added = sum(1 for n in new if key(n["event"], n["_nm"], n["stat"]) not in old)
    kept = [r for r in rows if not (r["book"] == "prizepicks" and key(r["event"], norm(r["player"]), r["stat"]) in nk)]
    out = kept + [{c: n[c] for c in COLS} for n in new]
    return out, dict(games=len({n["event"] for n in new}), lines=len(new), changed=changed, added=added, no_game=sorted(no_game))


def run(league, raw, now, feed_file=None, dry=False, session=None):
    cfg = LEAGUES[league]
    path = f"{raw}/{cfg['file']}"
    rows = read_rows(path)
    if not rows:
        print(f"pp_refresh {league}: no {cfg['file']} rows, nothing to do")
        return
    try:
        if feed_file:
            import json
            d = json.load(open(feed_file))
        else:
            r = (session or requests).get(URL, params={"league_id": cfg["id"], "per_page": 10000}, timeout=60, headers={"User-Agent": "football-pp-refresh/1.0"})
            if not r.ok:
                print(f"pp_refresh {league}: PrizePicks board returned HTTP {r.status_code}; {cfg['file']} unchanged")
                return
            d = r.json()
        projs = parse_feed(d, league)
    except Exception as e:
        print(f"pp_refresh {league}: PrizePicks board unavailable ({type(e).__name__}: {e}); {cfg['file']} unchanged")
        return
    out, s = refresh(rows, projs, now, league)
    print(f"pp_refresh {league}: board has {len(projs)} standard pre-game lines in our markets; {s['lines']} applied to {s['games']} upcoming games ({s['changed']} moved, {s['added']} new to the odds file)"
          + (f"; no matching game for {s['no_game'][:8]}" if s["no_game"] else ""))
    if dry or not s["lines"]:
        print(f"pp_refresh {league}: nothing written")
        return
    write_rows(path, out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--league", default="both", choices=["nfl", "cfb", "both"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--feed-file")
    ap.add_argument("--now")
    ap.add_argument("--raw", default="data/raw")
    a = ap.parse_args()
    now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else datetime.now(timezone.utc)
    for lg in (["nfl", "cfb"] if a.league == "both" else [a.league]):
        run(lg, a.raw, now, a.feed_file if a.league != "both" else None, a.dry_run)


if __name__ == "__main__":
    main()
