"""Does a sudden change in a back's share of his team's carries (last 2 games against his earlier games) predict his next game better than the standing blend?

    python -m pipeline.backfield_swap

Walk-forward 2023-26 (week 5 on), every back with 4+ earlier games. Share = his carries / his team's carries in a game (0 in a team game he missed). Flag = the average share of his last 2 team games
differs from the average of his earlier ones by SWING points or more (up or down). For the flagged, the model's projected carries (the standing 20% last-3 / 80% season blend) against two alternatives:
the team's projected carries times a share of W x last-2 share + (1 - W) x season share (W 0.5, 0.7). MAE of carries (and the same for targets, with target share).
"""
import collections
from . import config as C
from .model import load_weekly, nfl_core, params
from .slate import load_csv, matchups, recorded_wx

SWING = 0.20


def shares(hist, key):
    tot, per = collections.defaultdict(float), collections.defaultdict(dict)
    for r in hist:
        tot[(r["team"], int(r["week"]))] += float(r[key] or 0)
    for r in hist:
        t = tot[(r["team"], int(r["week"]))]
        per[r["player_id"]][int(r["week"])] = float(r[key] or 0) / t if t else 0.0
    return per, tot


def main():
    P = params()
    out = {"carries": [], "targets": []}
    for season in ("2023", "2024", "2025", C.SEASON):
        cur = season == C.SEASON
        rows = load_weekly("data/raw/weekly.csv" if cur else f"data/raw/history/weekly_{season}.csv")
        sched = load_csv("data/raw/schedule.csv" if cur else f"data/raw/history/schedule_{season}.csv")
        byw = collections.defaultdict(list)
        for r in rows:
            byw[int(r["week"])].append(r)
        for wk in range(5, max(byw) + 1):
            if wk not in byw:
                continue
            mu = matchups(sched, wk)
            hist = [r for w in range(1, wk) for r in byw.get(w, [])]
            if not mu or not hist:
                continue
            core = nfl_core(hist, mu, recorded_wx(sched, wk, P), P)
            act = {r["player_id"]: r for r in byw[wk]}
            team_weeks = collections.defaultdict(set)
            for r in hist:
                team_weeks[r["team"]].add(int(r["week"]))
            for kind, key, ck, tk in (("carries", "carries", "car", "teamCar"), ("targets", "targets", "tgt", "teamTgt")):
                per, _ = shares(hist, key)
                for pl in core["players"]:
                    if pl["pos"] != "RB" or pl["id"] not in act:
                        continue
                    tws = sorted(team_weeks.get(pl["team"], ()))
                    if len(tws) < 5 or pl.get(ck) is None or not pl.get(tk):
                        continue
                    sh = [per.get(pl["id"], {}).get(w, 0.0) for w in tws]
                    last2, early = sum(sh[-2:]) / 2, sum(sh[:-2]) / len(sh[:-2])
                    if sum(1 for s in sh if s > 0) < 4 or max(sh) < 0.15:
                        continue
                    a = float(act[pl["id"]].get(key) or 0)
                    season = sum(sh) / len(sh)
                    rec = dict(base=pl[ck], actual=a, swing=last2 - early, alt5=pl[tk] * (0.5 * last2 + 0.5 * season), alt7=pl[tk] * (0.7 * last2 + 0.3 * season))
                    out[kind].append(rec)
    for kind, R in out.items():
        print(f"\\n== {kind}: {len(R)} back-games with 4+ earlier games")
        for lab, sel in (("all", lambda r: True), (f"swing up {SWING:.0%}+", lambda r: r["swing"] >= SWING), (f"swing down {SWING:.0%}+", lambda r: r["swing"] <= -SWING),
                         ("swing up 30%+", lambda r: r["swing"] >= 0.30), ("swing 10-20 points either way", lambda r: .10 <= abs(r["swing"]) < SWING)):
            S = [r for r in R if sel(r)]
            if len(S) < 15:
                continue
            m = lambda k: sum(abs(r[k] - r["actual"]) for r in S) / len(S)
            b = lambda k: sum(r[k] - r["actual"] for r in S) / len(S)
            print(f"  {lab:32} n={len(S):4}  MAE model {m('base'):.2f} | share blend 50/50 {m('alt5'):.2f} | 70/30 {m('alt7'):.2f}   bias model {b('base'):+.2f} | 50/50 {b('alt5'):+.2f} | 70/30 {b('alt7'):+.2f}")


if __name__ == "__main__":
    main()
