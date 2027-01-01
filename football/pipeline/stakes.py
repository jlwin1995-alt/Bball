"""Display-only playoff stakes per NFL team (README 2026-12-31). No model input.

Standings are counted from the schedule file (ties count half a win), then every claim is checked against the best and worst finish each team can
still have, so a tag is only shown when it holds under ANY tie-break. That is deliberately conservative: a team that is really in, but only through
a tie-break, is shown as "in the hunt". Labels, strongest first:

  bye   #1 seed clinched: no other team in the conference can finish level with or above it
  div   division clinched: every division rival's best finish is below its worst
  in    playoffs clinched through the wild card: at most 2 other conference teams can finish level with or above it
  out   eliminated: a division rival is certain to finish above it AND 7 other conference teams are certain to finish above it
  live  anything else
"""
import csv

DIV = {**{t: ("AFC", "East") for t in "BUF MIA NE NYJ".split()}, **{t: ("AFC", "North") for t in "BAL CIN CLE PIT".split()},
       **{t: ("AFC", "South") for t in "HOU IND JAX TEN".split()}, **{t: ("AFC", "West") for t in "DEN KC LV LAC".split()},
       **{t: ("NFC", "East") for t in "DAL NYG PHI WAS".split()}, **{t: ("NFC", "North") for t in "CHI DET GB MIN".split()},
       **{t: ("NFC", "South") for t in "ATL CAR NO TB".split()}, **{t: ("NFC", "West") for t in "ARI LA SEA SF".split()}}

LABEL = dict(bye="#1 seed clinched", div="division clinched", **{"in": "playoffs clinched"}, out="eliminated", live="in the hunt")


def table(rows, season, before_week=None):
    """{team: dict(rec, left, status, label)} from schedule rows. before_week: treat every game in that week or later as unplayed (for replaying an earlier week)."""
    w = {t: 0.0 for t in DIV}
    rec = {t: [0, 0, 0] for t in DIV}
    left = {t: 0 for t in DIV}
    for g in rows:
        if str(g["season"]) != str(season) or g.get("game_type", "REG") != "REG":
            continue
        a, h = g["away_team"], g["home_team"]
        if a not in DIV or h not in DIV:
            continue
        played = g["home_score"] not in ("", None) and g["away_score"] not in ("", None) and (before_week is None or int(g["week"]) < before_week)
        if not played:
            left[a] += 1
            left[h] += 1
            continue
        hs, as_ = float(g["home_score"]), float(g["away_score"])
        if hs == as_:
            w[a] += .5; w[h] += .5; rec[a][2] += 1; rec[h][2] += 1
        else:
            win, lose = (h, a) if hs > as_ else (a, h)
            w[win] += 1; rec[win][0] += 1; rec[lose][1] += 1
    lo, hi = w, {t: w[t] + left[t] for t in DIV}
    out = {}
    for t in DIV:
        conf, div = DIV[t]
        others = [o for o in DIV if o != t and DIV[o][0] == conf]
        rivals = [o for o in others if DIV[o][1] == div]
        level_or_above = sum(1 for o in others if hi[o] >= lo[t])           # could finish level with or above this team
        above = sum(1 for o in others if lo[o] > hi[t])                      # certain to finish above it
        if level_or_above == 0:
            s = "bye"
        elif all(hi[o] < lo[t] for o in rivals):
            s = "div"
        elif level_or_above <= 2:
            s = "in"
        elif any(lo[o] > hi[t] for o in rivals) and above >= 7:
            s = "out"
        else:
            s = "live"
        r = rec[t]
        out[t] = dict(rec=f"{r[0]}-{r[1]}" + (f"-{r[2]}" if r[2] else ""), left=left[t], status=s, label=LABEL[s])
    return out


def load(path="data/raw/schedule.csv", season=None, before_week=None):
    from . import config as C
    with open(path) as f:
        return table(list(csv.DictReader(f)), season or C.SEASON, before_week)


if __name__ == "__main__":
    import sys
    bw = int(sys.argv[1]) if len(sys.argv) > 1 else None
    T = load(before_week=bw)
    for conf in ("AFC", "NFC"):
        print(conf)
        for t in sorted((t for t in T if DIV[t][0] == conf), key=lambda t: -float(T[t]["rec"].split("-")[0])):
            print(f"  {t:4} {T[t]['rec']:7} {T[t]['left']} left  {T[t]['label']}")
