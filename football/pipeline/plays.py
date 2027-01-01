"""Ranked NFL plays from the current board (the rules in README "Decision (2026-11-16)"), sorted by the blend probability.

    python -m pipeline.plays [--all] [--data DIR] [--asof ISO]   # --all lists the lines the rules dropped, with the reason; --data/--asof replay an old board

Rules: two or more books, raw model confidence 62-80%, depth-chart starter, no shift / returning / moved / status / thin flag, projection 0.55-1.6 of the
line, Unders on receptions and receiving yards only (no Overs, no rushing Unders), no Miami pass
catchers. Display only: a [DOG 7.5, total 54.5] tag marks a player whose team is an underdog of 6+ (FAV for a favourite of 6+). Sort: blend P(side) = market + BLEND_K x (model - market) on the side, BLEND_K 0.25 (README "Model against the market", 2026-11-16).
"""
import csv, json, sys
from datetime import datetime, timezone
from . import prob, config as C

BLEND_K = 0.25
MAX_CONF = 0.80          # plays at 80%+ raw model confidence hit 49.5% (48 of 97, NFL and college) against about 60% at 62-80%: capped out of the list (README 2026-11-30)
KEY = {"rushY": "ry", "recY": "recy", "rec": "rec", "passY": "py", "comp": "comp"}
SPEC = {v[0]: dict(a=v[2], b=v[3], law=v[4]) for v in C.ODDS_MARKETS.values()}
STATS = {"rec", "recY"}
GUARD_CSV = "data/log/plays_team_guard.csv"   # team, from_week, to_week (blank = open), reason: teams whose pass catchers are left off the list


def team_guard(week, path=GUARD_CSV):
    """-> {team: reason} for the teams guarded in `week`."""
    out = {}
    try:
        for r in csv.DictReader(open(path)):
            if int(r["from_week"] or 0) <= week and (not r["to_week"] or week <= int(r["to_week"])):
                out[r["team"]] = r["reason"]
    except FileNotFoundError:
        pass
    return out


def swapped_teams(P):
    """Teams whose depth-chart quarterback is new to the job: moved at the deadline, a Starter override, or under 3 games of history."""
    out = set()
    for p in P.values():
        if p["pos"] == "QB" and ((p.get("depth") or {}).get("st") or p["status"] == "Starter") and (p.get("moved") or p["status"] == "Starter" or p["g"] < 3):
            out.add(p["team"])
    return out


def teammates_out(P, H, week, raw="data/raw", overrides="data/log/nfl_status_overrides.csv", min_tgt=5.0):
    """-> {team: [(name, avg targets over his last 4 games)]}: pass catchers (WR / TE / RB) averaging `min_tgt`+ targets who are Out this week (injury report Out, an Out / IR override, or an
    Out status on the board). Display tag only (README 2026-12-07: receptions Unders with such a teammate out hit 52% against 63%, n 61 / 281)."""
    ids = {}
    try:
        for x in csv.DictReader(open(f"{raw}/injuries.csv")):
            if x["season"] == str(C.SEASON) and int(x["week"] or 0) == week and x["report_status"] == "Out" and x["position"] in ("WR", "TE", "RB"):
                ids[x["gsis_id"]] = (x["team"], x["full_name"])
    except (FileNotFoundError, AttributeError, KeyError):
        pass
    try:
        for x in csv.DictReader(open(overrides)):
            if int(x["week"] or 0) == week and x["status"] in ("Out", "IR") and x.get("team"):
                ids[x["gsis_id"]] = (x["team"], x["name"])
    except (FileNotFoundError, KeyError):
        pass
    for i, p in P.items():
        if (p.get("status") or "").startswith("Out") and p["pos"] in ("WR", "TE", "RB"):
            ids[i] = (p["team"], p["name"])
    out = {}
    for i, (team, name) in ids.items():
        t = (H.get(i, {}).get("tgt") or [])[-4:]
        if t and sum(t) / len(t) >= min_tgt:
            out.setdefault(team, []).append((name, sum(t) / len(t)))
    return out


def build(data="site/data", asof=None):
    L = json.load(open(f"{data}/lines.json"))
    P = {p["id"]: p for p in json.load(open(f"{data}/projections.json"))}
    H = json.load(open(f"{data}/hist.json"))
    G = {g["game"]: g for g in json.load(open(f"{data}/games.json"))}
    try:
        STK = json.load(open(f"{data}/stakes.json"))
    except OSError:
        STK = {}
    now = asof or datetime.now(timezone.utc).isoformat()
    qb_new = swapped_teams(P)
    week = int(json.load(open(f"{data}/meta.json")).get("week") or 0)
    guard = team_guard(week)
    tm_out = teammates_out(P, H, week) if data == "site/data" else {}          # a replay of an old board has no injury state to look up
    out = []
    for r in L["rows"]:
        p, c, s = P.get(r["id"]), r.get("cons"), r["stat"]
        if not p or not c or s not in KEY or r["commence"] <= now:
            continue
        m, line = p[KEY[s]], c["line"]
        o, u = prob.sides(line, m, SPEC[s])
        side, conf = ("Over", o) if o >= u else ("Under", u)
        mk = c["p_over"] if side == "Over" else 1 - c["p_over"]
        blend = mk + BLEND_K * (conf - mk)
        h = H.get(r["id"], {}).get(s) or []
        cl = sum(v > line for v in h) / len(h) if len(h) >= 3 else None
        why = []
        if c["n_books"] < 2: why.append("one book")
        if conf < 0.62: why.append("model under 62%")
        if conf > MAX_CONF: why.append("model over 80% (README 2026-11-30)")
        if side != "Under": why.append("Over")
        if s not in STATS: why.append("market not on the list")
        if not (p.get("depth") or {}).get("st"): why.append("not depth starter")
        why += [f for f in ("shift", "ret", "moved") if p.get(f)]
        if p["status"]: why.append(p["status"])
        if p["g"] < 3: why.append("thin")
        if not 0.55 <= (m / line if line else 9) <= 1.6: why.append("gap to line")
        # no "cleared the line in 40%+ of his games" guard here: on 372 graded NFL receptions / receiving-yards Unders it was backwards (README 2026-11-18)
        if p["pos"] != "QB" and p["team"] in guard: why.append("team guard: " + guard[p["team"]].split(";")[0])
        if p["pos"] != "QB" and p["team"] in qb_new: why.append("new quarterback")
        g = G.get(p["game"]) or {}
        own = None if g.get("spread") is None else (g["spread"] if p.get("home") else -g["spread"])      # the team's own spread: + = favoured (games.json spread is + when the home team is favoured)
        tm = [(n, a) for n, a in tm_out.get(p["team"], []) if n != p["name"]] if s in STATS else []
        out.append(dict(stk=(STK.get(p["team"]) or {}).get("status"), tm=tm, own=own, total=g.get("total"), name=p["name"], team=p["team"], game=r["game"], stat=s, side=side, line=line, proj=round(m, 1), conf=conf, market=mk,
                        blend=blend, cleared=cl, n=len(h), books=c["n_books"], why=why))
    return out


def tag(x):
    """display-only script tag: DOG = the player's team is an underdog of 6+ (Unders on big underdogs hit 50% against 59% for the rest, README 2026-11-22, n 56)"""
    t = "".join(f"  [TEAMMATE OUT: {n} {a:.1f} tgt]" for n, a in x.get("tm") or [])
    k = x.get("stk")
    if k in ("bye", "div", "in", "out"):        # display only: the team's playoff stakes, counted from the schedule (README 2026-12-31)
        t += f"  [STAKES: {dict(bye='#1 seed clinched', div='division clinched', **{'in': 'playoffs clinched'}, out='eliminated')[k]}]"
    o = x.get("own")
    if o is None:
        return t
    return t + (f"  [DOG {-o:.1f}, total {x['total']:.1f}]" if o <= -6 else f"  [FAV {o:.1f}]" if o >= 6 else "")


def main():
    arg = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
    rows = build(arg("--data") or "site/data", arg("--asof"))
    ok = sorted((x for x in rows if not x["why"]), key=lambda x: -x["blend"])
    print(f"{len(ok)} plays (of {len(rows)} upcoming lines), sorted by blend P(side):")
    for i, x in enumerate(ok, 1):
        cl = "-" if x["cleared"] is None else f"{round(x['cleared'] * 100)}%/{x['n']}"
        print(f"{i:2}. {x['name']} ({x['team']}, {x['game']}) {x['stat']} {x['side']} {x['line']}  proj {x['proj']}  market {x['market'] * 100:.0f}%  model {x['conf'] * 100:.0f}%  blend {x['blend'] * 100:.1f}%  cleared {cl}  books {x['books']}{tag(x)}")
    if "--all" in sys.argv:
        for x in sorted((x for x in rows if x["why"] and x["conf"] >= 0.62), key=lambda x: -x["blend"]):
            print(f"   dropped: {x['name']} {x['stat']} {x['side']} {x['line']}  ({', '.join(x['why'])})")


if __name__ == "__main__":
    main()
