"""Hit rates of the PrizePicks volume lines (targets, rush attempts, pass attempts) against the box scores  (research; nothing here feeds the model)

    python -m pipeline.pp_vol

PrizePicks-only markets (config.PP_VOLUME_MARKETS): no sportsbook consensus, so the line is the PrizePicks line kept in data/log/lines_log.csv (pp_line, the last pre-game one). The model's side is
decided from the frozen pre-kick projection (accuracy_log: tgt, car, att) with the fitted spread; graded against targets, carries and attempts in data/raw/weekly.csv. Pushes are left out.
Reports, per market: lines graded, how often the line went Over, how often the model's side won, and the same at 62%+ model confidence and by side.
"""
import csv
from collections import defaultdict
from . import config as C, prob
from .model import load_weekly

COL = {"tgt": "targets", "car": "carries", "att": "attempts"}
SPEC = {v[0]: dict(a=v[2], b=v[3], law=v[4]) for v in C.PP_VOLUME_MARKETS.values()}
LABEL = {v[0]: v[1] for v in C.PP_VOLUME_MARKETS.values()}


def graded(season="2026", raw="data/raw", log="data/log"):
    wk = defaultdict(dict)
    for r in load_weekly(f"{raw}/weekly.csv"):
        wk[int(r["week"])][r["player_id"]] = r
    by = defaultdict(list)
    for x in csv.DictReader(open(f"{log}/accuracy_log.csv")):
        if x["season"] == season and x["late"] == "0":
            by[x["player_id"]].append((int(x["week"]), x))
    last = {}
    for x in csv.DictReader(open(f"{log}/lines_log.csv")):
        if x["stat"] not in COL or not x["pp_line"]:
            continue
        for w, lg in by.get(x["player_id"], []):
            if lg["kickoff"][:10] == x["commence"][:10]:
                last[(x["player_id"], x["stat"], w)] = (x, lg)
    out = []
    for (pid, st, w), (x, lg) in last.items():
        a = wk[w].get(pid)
        if not a:
            continue
        m, line, v = float(lg[st] or 0), float(x["pp_line"]), float(a[COL[st]] or 0)
        if m <= 0 or v == line:
            continue
        o, u = prob.sides(line, m, SPEC[st])
        side = "Over" if o >= u else "Under"
        out.append(dict(stat=st, week=w, side=side, conf=max(o, u), hit=int((v > line) == (side == "Over")), over=int(v > line), m=m, line=line, actual=v))
    return out


def accuracy(R):
    """how close the model's volume, the PrizePicks line and blends of the two came to the box score: MAE, bias (line or projection minus actual) per market. The question: should the board's line be blended into the volume projection?"""
    out = {}
    for st, lab in LABEL.items():
        S = [r for r in R if r["stat"] == st]
        if len(S) < 5:
            continue
        mae = lambda f: sum(abs(f(r) - r["actual"]) for r in S) / len(S)
        bias = lambda f: sum(f(r) - r["actual"] for r in S) / len(S)
        fs = dict(model=lambda r: r["m"], board=lambda r: r["line"], blend_50=lambda r: 0.5 * r["m"] + 0.5 * r["line"], blend_30_board=lambda r: 0.7 * r["m"] + 0.3 * r["line"])
        out[lab] = dict(n=len(S), **{k: (round(mae(f), 2), round(bias(f), 2)) for k, f in fs.items()})
    return out


def main():
    R = graded()
    if not R:
        print("no graded PrizePicks volume lines yet (they are logged from the first pull after the board refresh was added)")
        return
    t = lambda S: f"{sum(r['hit'] for r in S)}/{len(S)} = {sum(r['hit'] for r in S) / max(len(S), 1) * 100:.0f}%"
    for st, lab in LABEL.items():
        S = [r for r in R if r["stat"] == st]
        if not S:
            continue
        print(f"{lab}: {len(S)} lines graded, the line went Over {sum(r['over'] for r in S) / len(S) * 100:.0f}%; model side {t(S)}; 62%+ {t([r for r in S if r['conf'] >= .62])}; "
              f"Unders {t([r for r in S if r['side'] == 'Under'])}, Overs {t([r for r in S if r['side'] == 'Over'])}")
    for lab, d in accuracy(R).items():
        print(f"  {lab} volume error (MAE, bias) over {d['n']} lines: model {d['model']} | PrizePicks line {d['board']} | 50/50 blend {d['blend_50']} | 70% model + 30% line {d['blend_30_board']}")


if __name__ == "__main__":
    main()
