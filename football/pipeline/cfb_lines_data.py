"""CollegeFootballData game lines (and earlier seasons' scores) for the spread / total model.

    CFBD_API_KEY=... python -m pipeline.cfb_lines_data

One /lines call for the current season (data/raw/cfb_game_lines.csv, every refresh) and, ONCE, the two earlier seasons' games and lines
(data/raw/cfb_hist/cfb_games_<y>.csv, cfb_game_lines_<y>.csv; not under history/, which is gitignored): 1 + 2 x 2 = 5 calls of the 1,000 a month. A finished game's line is its closing line.
home_spread is as books print it: NEGATIVE = the home team is favoured. The consensus is the median across the providers CFBD lists.
"""
import argparse, os, statistics
from . import config as C
from .cfb_data import get, norm_game, write_csv, read_csv, post_weeks, GAME_COLS

LINE_COLS = ["id", "season", "week", "home", "away", "home_spread", "total", "n_spread", "n_total", "open_spread", "open_total"]


def num(x):
    try:
        v = float(x)
        return None if v != v else v
    except (TypeError, ValueError):
        return None


def parse_lines(items, season):
    """/lines -> one row per game with the median spread (home perspective, negative = home favoured) and total."""
    rows = []
    for g in items:
        sp, tot, osp, otot = [], [], [], []
        for ln in g.get("lines") or []:
            s, t = num(ln.get("spread")), num(ln.get("overUnder"))
            so, to = num(ln.get("spreadOpen")), num(ln.get("overUnderOpen"))
            if to is not None:
                otot.append(to)
            fm = str(ln.get("formattedSpread") or "")
            if s is not None:
                # CFBD's spread is the home team's; the formatted text ("Texas -3.5") names the favourite, so trust it when the two disagree
                home = str(g.get("homeTeam") or "")
                fav_home = fm.startswith(home) if home and fm else None
                if fav_home is not None and fm and abs(s) > 0:
                    s = -abs(s) if fav_home else abs(s)
                sp.append(s)
                if so is not None:
                    osp.append(-abs(so) if s < 0 else abs(so) if s > 0 else so)       # the opening spread is on the same side as the closing one when both exist
            if t is not None:
                tot.append(t)
        if sp or tot:
            rows.append(dict(id=g.get("id"), season=season, week=g.get("week"), home=g.get("homeTeam"), away=g.get("awayTeam"),
                             home_spread=statistics.median(sp) if sp else "", total=statistics.median(tot) if tot else "", n_spread=len(sp), n_total=len(tot),
                             open_spread=statistics.median(osp) if osp else "", open_total=statistics.median(otot) if otot else ""))
    return rows


def main(raw="data/raw", key=None):
    key = (key or os.environ.get("CFBD_API_KEY", "")).strip()
    if not key:
        print("CFBD_API_KEY is not set; skipping college lines")
        return 0
    calls = 0
    cur = C.SEASON
    items = get("/lines", key, year=cur, seasonType=C.CFB_SEASON_TYPE)
    calls += 1
    rows = parse_lines(items, cur)
    if C.CFB_POSTSEASON:                      # bowl lines: closing lines for finished bowls too; weeks as cfb_data.postseason groups them
        try:
            post = get("/lines", key, year=cur, seasonType="postseason")
            calls += 1
            wk = post_weeks([dict(id=g.get("id"), startDate=g.get("startDate") or g.get("start_date")) for g in post], C.CFB_BOWL_WEEK0 + 1)
            rows += [dict(r, week=wk.get(str(r["id"]), r["week"])) for r in parse_lines(post, cur)]
        except RuntimeError as e:
            print(f"::warning::bowl lines unavailable ({e})")
    write_csv(f"{raw}/cfb_game_lines.csv", LINE_COLS, rows)
    for y in (cur - 1, cur - 2):
        gp, lp = f"{raw}/cfb_hist/cfb_games_{y}.csv", f"{raw}/cfb_hist/cfb_game_lines_{y}.csv"
        if not os.path.exists(gp):
            games = [norm_game(g) for g in get("/games", key, year=y, seasonType=C.CFB_SEASON_TYPE, classification="fbs")]
            calls += 1
            games.sort(key=lambda g: (g["week"] if g["week"] != "" else 99))
            write_csv(gp, GAME_COLS, games)
        # the opening lines were added later: an older file without them is fetched again (1 call)
        stale = False
        if os.path.exists(lp):
            with open(lp) as fh:
                stale = "open_total" not in fh.readline()
        if not os.path.exists(lp) or stale:
            write_csv(lp, LINE_COLS, parse_lines(get("/lines", key, year=y, seasonType=C.CFB_SEASON_TYPE), y))
            calls += 1
    print(f"college lines: {calls} API calls")
    return calls


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    a = ap.parse_args()
    main(a.raw)
