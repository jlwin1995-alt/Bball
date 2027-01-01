"""Contact yards test: do PFF yards after contact (the runner's, and what the opposing defence allows) explain what the model misses for running backs?

    python -m pipeline.pff_contact        # needs data/raw/pff_hist/rushing_<s>.csv (pipeline.pff_hist --reports rushing) and data/raw/history/*

For every running-back game (weeks 5+, projected 8+ carries, 2023-25): the model's projection (nfl_core / derive) against the actual rushing yards, and two pre-game PFF numbers, each the
season-to-date yards after contact per attempt regressed toward the league (K attempts) and expressed against the league: the RB's own, and the opposing defence's (what the backs it has faced
gained after contact, all backs, per attempt). Residual (actual - projection) is regressed on the two numbers, fitted on the other seasons (leave-one-season-out).
"""
import csv, math, statistics
from . import config as C
from .model import load_weekly, nfl_core, derive, params
from .slate import load_csv, matchups
from .backtest import load_inj, INJ
from .cfb_totals import ridge, solve
from .analysis import name_key
from .pff_grades import FIX

K_RB = 60.0
K_DEF = 150.0
RB_POS = {"HB", "FB", "RB"}


def load_rushing(season, raw="data/raw", sched_path=None):
    """-> (by_player, opp_tw): (name_key, team) -> {week: (attempts, yac)}; (defence team, week) -> (attempts, yac) allowed. Backs only (HB / FB), quarterbacks and scrambles left out."""
    by_player, tw = {}, {}
    sched = load_csv(sched_path or f"{raw}/history/schedule_{season}.csv")
    opp = {}
    for g in sched:
        if g.get("game_type", "REG") == "REG" and g.get("week"):
            w = int(g["week"])
            opp[(g["home_team"], w)] = g["away_team"]
            opp[(g["away_team"], w)] = g["home_team"]
    with open(f"{raw}/pff_hist/rushing_{season}.csv", newline="") as f:
        for r in csv.DictReader(f):
            if r["position"] not in RB_POS:
                continue
            t = FIX.get(r["team"], r["team"])
            w = int(r["week"])
            a, y = float(r["attempts"] or 0), float(r["yards_after_contact"] or 0)
            if a <= 0:
                continue
            by_player.setdefault((name_key(r["player"]), t), {})[w] = (a, y)
            d = opp.get((t, w))
            if d:
                cur = tw.get((d, w), (0.0, 0.0))
                tw[(d, w)] = (cur[0] + a, cur[1] + y)
    return by_player, tw


def team_table(raw, season, week):
    """Display only: season-to-date yards after contact per attempt each defence has allowed to running backs before `week`, with the league rate. -> ({team: dict(yac, att)}, league yac)"""
    import os
    path = f"{raw}/pff_hist/rushing_{season}.csv"
    if not os.path.exists(path):
        return {}, None
    _, tw = load_rushing(season, raw, f"{raw}/schedule.csv")
    agg = {}
    for (t, w), (a, y) in tw.items():
        if w < week:
            c = agg.setdefault(t, [0.0, 0.0])
            c[0] += a; c[1] += y
    tot_a = sum(v[0] for v in agg.values())
    if not tot_a:
        return {}, None
    return {t: dict(yac=v[1] / v[0], att=v[0]) for t, v in agg.items() if v[0] >= 20}, sum(v[1] for v in agg.values()) / tot_a


def refresh_current(season, raw="data/raw"):
    """Re-pull the last two weeks on file plus the next one of PFF's NFL rushing report into rushing_<season>.csv (one call a week). Skips quietly without PFF_API_KEY."""
    import os
    from . import pff_hist
    key = os.environ.get("PFF_API_KEY", "").strip()
    if not key:
        print("PFF_API_KEY not set; contact yards not refreshed")
        return
    path = f"{raw}/pff_hist/rushing_{season}.csv"
    old = list(csv.DictReader(open(path, newline=""))) if os.path.exists(path) else []
    last = max([int(r["week"]) for r in old] or [0])
    _, rk, cols, _ = pff_hist.REPORTS["rushing"]
    pth = pff_hist.REPORTS["rushing"][0]
    fields = ["season", "week"] + [c for c in cols if c not in ("season", "week")]
    new = []
    for wk in range(max(1, last - 1), min(last + 2, 23)):
        r = pff_hist.get(pth, dict(league="nfl", season=season, week=wk), key)
        if r.status_code != 200:
            print(f"PFF rushing week {wk}: HTTP {r.status_code}")
            continue
        new += [{k: (season if k == "season" else wk if k == "week" else x.get(k)) for k in fields} for x in r.json().get(rk, [])]
    if not new:
        return
    got = {int(r["week"]) for r in new}
    rows = [r for r in old if int(r["week"]) not in got] + new
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"PFF rushing refreshed: weeks {sorted(got)}, {len(new)} rows")


def regressed(pairs, lg, k):
    a = sum(p[0] for p in pairs)
    y = sum(p[1] for p in pairs)
    return (y + k * lg) / (a + k) - lg


def collect(seasons, raw="data/raw"):
    P = params()
    W = C.DEFAULT_SCORING
    rows = []
    for season in seasons:
        by_player, tw = load_rushing(season, raw)
        load_inj(season, raw)
        wrows = load_weekly(f"{raw}/history/weekly_{season}.csv")
        sched = load_csv(f"{raw}/history/schedule_{season}.csv")
        by_week = {}
        for r in wrows:
            by_week.setdefault(int(r["week"]), []).append(r)
        for wk in range(5, max(by_week) + 1):
            mu = matchups(sched, wk)
            if not mu:
                continue
            hist = [r for x in range(1, wk) for r in by_week.get(x, [])]
            outs = {r["gsis_id"] for r in INJ.get(season, []) if int(float(r["week"] or 0)) == wk and r["report_status"] == "Out"}
            core = nfl_core(hist, mu, None, dict(P, OUT_IDS=outs))
            pa = sum(v[0] for (t, w), v in tw.items() if w < wk)
            lg = sum(v[1] for (t, w), v in tw.items() if w < wk) / max(1.0, pa)
            act = {r["player_id"]: r for r in by_week[wk]}
            for pl in core["players"]:
                a = act.get(pl["id"])
                if pl["pos"] not in ("RB", "HB") and pl["grp"] != "RB" or a is None or pl["car"] < 8:
                    continue
                key = (name_key(pl["name"]), pl["team"])
                mine = [v for w, v in by_player.get(key, {}).items() if w < wk]
                dfn = [v for (t, w), v in tw.items() if t == pl["opp"] and w < wk]
                if not dfn:
                    continue
                d = derive(pl, W, P)
                rows.append(dict(season=season, week=wk, x_rb=regressed(mine, lg, K_RB), x_def=regressed(dfn, lg, K_DEF),
                                 p_ry=d["rushY"], a_ry=a["rushing_yards"]))
    return rows


def loso(rows, label):
    base = fit = n = 0
    cols = ["x_rb", "x_def"]
    for s in sorted({r["season"] for r in rows}):
        tr, te = [r for r in rows if r["season"] != s], [r for r in rows if r["season"] == s]
        coef, mean, sd, ym = ridge([[r[c] for c in cols] for r in tr], [r["a_ry"] - r["p_ry"] for r in tr], 1.0)
        for r in te:
            pred = ym + sum(c * (r[k] - m) / sdv for c, k, m, sdv in zip(coef, cols, mean, sd))
            base += abs(r["a_ry"] - r["p_ry"]); fit += abs(r["a_ry"] - r["p_ry"] - pred); n += 1
    X = [[1.0, r["x_rb"], r["x_def"]] for r in rows]
    y = [r["a_ry"] - r["p_ry"] for r in rows]
    k = 3
    xtx = [[sum(x[i] * x[j] for x in X) for j in range(k)] for i in range(k)]
    beta = solve([r[:] for r in xtx], [sum(x[i] * yy for x, yy in zip(X, y)) for i in range(k)])
    res = [yy - sum(b * x for b, x in zip(beta, xi)) for xi, yy in zip(X, y)]
    s2 = sum(e * e for e in res) / (len(y) - k)
    inv = [solve([r[:] for r in xtx], [1.0 if i == j else 0.0 for i in range(k)]) for j in range(k)]
    se = [math.sqrt(s2 * inv[i][i]) for i in range(k)]
    print(f"{label:14} n={n}  MAE as projected {base / n:.3f} -> with contact yards {fit / n:.3f} ({(fit - base) / base * 100:+.1f}%) | pooled: own YAC/att {beta[1]:+.1f} yds per 1.0 (t {beta[1] / se[1]:+.1f}), defence YAC/att allowed {beta[2]:+.1f} (t {beta[2] / se[2]:+.1f})")


if __name__ == "__main__":
    rows = collect([2023, 2024, 2025])
    print(f"{len(rows)} RB games; sd of own YAC/att {statistics.pstdev(r['x_rb'] for r in rows):.3f}, of defence YAC/att allowed {statistics.pstdev(r['x_def'] for r in rows):.3f}; mean miss {statistics.mean(r['a_ry'] - r['p_ry'] for r in rows):+.2f}")
    loso(rows, "rushing yards")
