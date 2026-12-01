"""Shadow minutes correction (research only: nothing here feeds the projections, the picks or the site).

    python -m pipeline.shadow              # log tonight's shadow projections beside the live ones  ->  data/log/shadow_log.csv
    python -m pipeline.shadow --backtest   # walk-forward replay on every logged slate (adjustment uses only earlier games)
    python -m pipeline.shadow --report     # forward record: live vs shadow error on slates logged here, once played

Why: a player's minutes miss (actual - projected, after removing the league-wide miss) carries over to his next game (correlation 0.24; stat misses 0.07-0.18),
so a shrunk per-player minutes correction cut walk-forward minutes error ~3% and fantasy/PRA error 1-1.5%. Role changes (a bench man who became a starter) are the case it is for.

adjustment (minutes)  = (his mean minutes miss over earlier games - the league's mean miss over the same games) * n / (n + K), K = 10, needs n >= 5, clipped to +-CLIP.
shadow stats          = live projection * (minutes + adjustment) / minutes   (per-minute rates untouched; a stat shift comes only through minutes).
The shadow rows are written while the slate is still before its first tip and never after, like the live accuracy log.
Per-stat corrections (rebounds, assists, points) are NOT applied: persistence there is weak (rebounds 0.07). They stay on the watch list in player_bias.py.
"""
import os, sys, json
import numpy as np, pandas as pd
from . import player_bias as PB

LOG = "data/log/shadow_log.csv"
K, MIN_N, CLIP = 10.0, 5, 4.0
COLS = ["date", "pid", "name", "team", "min", "min_adj", "n", "raw_miss", "logged_at"]
STATS = ["pts", "reb", "ast", "fg3m"]


def adjustments(m, upto=None):
    """pid -> (minutes adjustment, n, raw mean miss) from games dated before `upto`."""
    d = m if upto is None else m[m.date < upto]
    d = d.assign(r=d["min"] - d["min_p"])
    lg = d.r.mean()
    out = {}
    for pid, x in d.groupby("pid"):
        n = len(x)
        if n < MIN_N: continue
        raw = x.r.mean() - lg
        out[pid] = (float(np.clip(raw * n / (n + K), -CLIP, CLIP)), n, float(raw))
    return out


def log_slate(path="site/data/projections.json", log=LOG, now=None):
    P = json.load(open(path))
    from datetime import datetime
    from zoneinfo import ZoneInfo
    try:
        L = json.load(open(os.path.join(os.path.dirname(path), "lines.json")))
        day = min(pd.Timestamp(r["commence"]).tz_convert("America/New_York").date().isoformat() for r in L["rows"] if not r.get("started"))
        tip = min(pd.Timestamp(r["commence"]) for r in L["rows"] if pd.Timestamp(r["commence"]).tz_convert("America/New_York").date().isoformat() == day)
    except Exception as e:
        print("shadow: no board to date the slate:", e); return 0
    now = pd.Timestamp(now).tz_convert("UTC") if now is not None else pd.Timestamp.now("UTC")
    if now >= tip: print(f"shadow: {day} already tipped, not logging"); return 0
    m = PB.load(); adj = adjustments(m, upto=day)
    rows = [dict(date=day, pid=str(p["pid"]), name=p["name"], team=p["team"], min=round(p["min"], 2),
                 min_adj=round(adj[str(p["pid"])][0], 2) if str(p["pid"]) in adj else 0.0,
                 n=adj[str(p["pid"])][1] if str(p["pid"]) in adj else 0, raw_miss=round(adj[str(p["pid"])][2], 2) if str(p["pid"]) in adj else 0.0,
                 logged_at=now.isoformat(timespec="seconds")) for p in P if not p.get("out") and p["min"] > 0]
    old = pd.read_csv(log, dtype={"pid": str}) if os.path.exists(log) else pd.DataFrame(columns=COLS)
    old = old[old.date != day]                                   # latest pre-tip run replaces the earlier ones for the same slate
    os.makedirs(os.path.dirname(log), exist_ok=True)
    pd.concat([old, pd.DataFrame(rows, columns=COLS)]).to_csv(log, index=False)
    big = [r for r in rows if abs(r["min_adj"]) >= 1.5]
    print(f"shadow: {len(rows)} players for {day}; {len(big)} with a minutes adjustment of 1.5+ " + ", ".join(f"{r['name']} {r['min_adj']:+.1f}" for r in sorted(big, key=lambda r: -abs(r['min_adj']))[:8]))
    return len(rows)


def _score(m, adj_fn):
    """rows with live and shadow errors for minutes and the stats."""
    out = []
    for day, x in m.groupby("date"):
        adj = adj_fn(day)
        for r in x.itertuples():
            a = adj.get(r.pid, (0.0, 0, 0.0))[0]
            mult = (r.min_p + a) / r.min_p if r.min_p > 0 else 1.0
            row = dict(date=day, pid=r.pid, adj=a, n=adj.get(r.pid, (0, 0, 0))[1], min_live=abs(r.min - r.min_p), min_sh=abs(r.min - (r.min_p + a)))
            for s in STATS + ["pra", "fp"]:
                p = getattr(r, s + "_p"); row[s + "_live"] = abs(getattr(r, s) - p); row[s + "_sh"] = abs(getattr(r, s) - p * mult)
            out.append(row)
    return pd.DataFrame(out)


def summary(D, title):
    print(title, f"({len(D)} player-games, {int((D.n >= MIN_N).sum())} with an adjustment, {D.date.nunique()} slates)")
    rows = []
    for s in ["min"] + STATS + ["pra", "fp"]:
        a, b = D[s + "_live"].mean(), D[s + "_sh"].mean()
        mv = D[D.n >= MIN_N]; ma, mb = mv[s + "_live"].mean(), mv[s + "_sh"].mean()
        rows.append((s, a, b, (b - a) / a * 100, ma, mb, (mb - ma) / ma * 100))
    print(pd.DataFrame(rows, columns=["stat", "MAE live", "MAE shadow", "chg %", "adjusted-only live", "adjusted-only shadow", "chg %"]).round(3).to_string(index=False))


def backtest():
    m = PB.load(); days = sorted(m.date.unique())
    cache = {d: adjustments(m, upto=d) for d in days}
    D = _score(m[m.date >= days[8]], lambda d: cache[d])        # first 8 slates seed the adjustment
    summary(D, "walk-forward backtest")
    h = len(D.date.unique()) // 2; ds = sorted(D.date.unique())
    summary(D[D.date.isin(ds[:h])], "first half"); summary(D[D.date.isin(ds[h:])], "second half")


def report():
    if not os.path.exists(LOG): print("no shadow log yet"); return
    S = pd.read_csv(LOG, dtype={"pid": str}); m = PB.load()
    x = m.merge(S[["date", "pid", "min_adj", "n"]], on=["date", "pid"])
    if not len(x): print("no logged slate has been played yet"); return
    D = _score(x, lambda d: {r.pid: (r.min_adj, r.n, 0.0) for r in x[x.date == d].itertuples()})
    summary(D, "forward record (live vs shadow)")


if __name__ == "__main__":
    backtest() if "--backtest" in sys.argv else report() if "--report" in sys.argv else log_slate()
