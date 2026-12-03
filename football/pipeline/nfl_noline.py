"""Availability from the prop lines, NFL (the college rule, README "college availability from prop lines", ported; README 2026-12-04).

IR and season-ending moves leave no trace on nflverse's injury report (the player drops off it) and the depth chart is noisy, so the model kept projecting Nacua and Adams from their history. The
books know: a player with no line on a team they are pricing has almost never played (2026 weeks 5-12, projected 6+ points: 12 of 210 played, against 91% of the priced). So, on a team with
NFL_NOLINE_TEAM_MIN+ priced players including a quarterback and a kickoff inside NFL_NOLINE_HOURS, a player projected for NFL_NOLINE_PTS+ points with no line is treated as out (his volume goes to his teammates, the same as an
Out / IR row), and a quarterback who has no passing line while a teammate quarterback does is replaced by that quarterback (the manual "Starter" mechanism). Manual overrides win.
"""
import json, os
from datetime import datetime, timezone
from . import config as C
from .lines import build_lines
from .fetch_odds import read_rows


def priced_ids(raw, proj):
    """-> ({team: set of priced player ids}, {team: set of ids with a passing-yards line}) from data/raw/odds.csv matched to the projections the way the lines page does"""
    path = f"{raw}/odds.csv"
    if not os.path.exists(path):
        return {}, {}
    rows = build_lines(read_rows(path), proj)["rows"]
    priced, passy = {}, {}
    for r in rows:
        if r.get("cons") or r.get("dfs"):
            priced.setdefault(r["team"], set()).add(r["id"])
            if r["stat"] == "passY":
                passy.setdefault(r["team"], set()).add(r["id"])
    return priced, passy


def flags(proj, raw, manual_ids=(), now=None):
    """-> (no-line ids, {promoted quarterback id: note}, {quarterback ids treated as out}). Nothing when the rule is off or the odds file is missing."""
    if not C.NFL_NOLINE_OUT:
        return set(), {}, set()
    now = now or datetime.now(timezone.utc)
    priced, passy = priced_ids(raw, proj)
    soon = set()
    for x in proj:
        try:
            ko = datetime.fromisoformat(str(x["ko"]).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        if 0 < (ko - now).total_seconds() < C.NFL_NOLINE_HOURS * 3600:
            soon.add(x["team"])
    manual_ids = set(manual_ids)
    nl, promo, gone = set(), {}, set()
    for team in soon:
        have = priced.get(team, set())
        if len(have) < C.NFL_NOLINE_TEAM_MIN or not passy.get(team):
            continue
        for x in proj:
            if x["team"] == team and x["id"] not in have and x["pts"] >= C.NFL_NOLINE_PTS and x["id"] not in manual_ids:
                nl.add(x["id"])
        qbs = [x for x in proj if x["team"] == team and x["pos"] == "QB"]
        out_qb = [q for q in qbs if q["id"] in nl and q["att"] >= 10]
        taker = sorted((q for q in qbs if q["id"] in passy.get(team, set()) and q["id"] not in nl), key=lambda q: -q["att"])
        if out_qb and taker and taker[0]["id"] not in manual_ids and not any(q["id"] in manual_ids for q in out_qb):
            promo[taker[0]["id"]] = f"Auto: {out_qb[0]['name']} has no line while {taker[0]['name']} is priced, so {taker[0]['name']} is promoted to starter"
            gone |= {q["id"] for q in out_qb}
    return nl, promo, gone
