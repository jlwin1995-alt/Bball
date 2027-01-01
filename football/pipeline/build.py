"""data/raw -> site/data/*.json   (and logs the slate before kickoff)

    python -m pipeline.build [--raw data/raw] [--out site/data] [--no-log] [--no-weather] [--week N]
"""
import argparse, csv, datetime as dt, json, os, re, sys
from . import stakes, config as C, analysis, scorecard, weather, results, legacy, teamstats, pff_roles, pff_matchups, pff_contact, hitrates, cal_prob, prob, lines as lines_mod
from .model import (load_weekly, nfl_core, derive, params, rnd, td_adj, td_base, opp_pos_factor, pos_group, REC_POS, num)
from . import nfl_noline, espn_inj
from .slate import load_csv, target_week, matchups, kickoffs, statuses, manual_statuses, manual_teams, depth_moves, depth_map, week_games, game_label, history_gaps


def dump(obj, out, name):
    with open(os.path.join(out, name), "w") as f:
        json.dump(obj, f, separators=(",", ":"), default=str)


def r(x, n=3):
    return None if x is None or x == "" or x != x else round(float(x), n)


def utc(d):
    return d.astimezone(dt.timezone.utc).isoformat(timespec="seconds") if d else None


def game_rows(sched, week, wx_rows):
    wxm = {w["game"]: w for w in wx_rows}
    out = []
    for g in week_games(sched, week):
        label = game_label(g["away_team"], g["home_team"])
        k = C.kickoff(g["gameday"], g["gametime"])
        spread, total = num(g.get("spread_line")) if g.get("spread_line") not in ("", "NA") else None, num(g.get("total_line")) if g.get("total_line") not in ("", "NA") else None
        w = wxm.get(label, {})
        out.append(dict(game=label, away=g["away_team"], home=g["home_team"], ko=utc(k), stadium=g.get("stadium", ""), neutral=g.get("location") == "Neutral",
                        roof=w.get("roof") or g.get("roof", ""), wind=w.get("wind"), temp=w.get("temp"), src=w.get("src"),
                        spread=spread, total=total,
                        # nflverse spread_line is from the home team's side: positive = home favoured
                        away_imp=r(total / 2 - spread / 2, 1) if spread is not None and total is not None else None,
                        home_imp=r(total / 2 + spread / 2, 1) if spread is not None and total is not None else None,
                        played=g["result"] not in ("", "NA")))
    out.sort(key=lambda x: x["ko"] or "")
    return out


def matchup_table(core, mu, week, P):
    rows = []
    facing = {}
    for t, m in mu.items():
        facing.setdefault(m["opp"], []).append(t)
    for d in sorted(core["de"]):
        a = core["de"][d]
        dr, dc, dy, dp = (core[k].get(d, 1.0) for k in ("defRush", "defCatch", "defYpr", "defPass"))
        # the three TD Adj columns come from the yardage columns, not from touchdowns allowed (a defence's own TD rate allowed barely
        # predicts its future one: split-half r +0.19 rushing, negative for receiving and passing)
        rows.append(dict(
            team=d, car=a["car"], ypc=r(a["ry"] / a["car"], 2) if a["car"] else None, r10=r(a["r10"] / a["car"] * 100, 1) if a["car"] else None,
            rush=r(dr), tgt=a["tgt"], catch_pct=r(a["rec"] / a["tgt"], 3) if a["tgt"] else None, catch=r(dc),
            ypr_a=r(a["recy"] / a["rec"], 2) if a["rec"] else None, ypr=r(dy), pass_=r(dp), comp=r(core["defComp"].get(d, 1.0)),
            rtd=r(td_adj(dr, P["LAMBDA_RUSH_TD"])), rectd=r(td_adj(dc * dy, P["LAMBDA_REC_TD"])), ptd=r(td_adj(dp, P["LAMBDA_PASS_TD"])),
            **{f"catch_{p.lower()}": r(core["defPosCatch"].get(d, {}).get(p, 1.0)) for p in REC_POS},
            **{f"ypr_{p.lower()}": r(core["defPosYpr"].get(d, {}).get(p, 1.0)) for p in REC_POS},
            faces=", ".join(sorted(facing.get(d, [])))))
    return rows


def position_rankings(core):
    """Every defence ranked against each position group, 1 = most generous. QB uses the passing multiplier, RB the rushing one, and WR / TE / RB
    receiving the catch-rate x yards-per-catch split for that group (tight-end splits are switched off by K_DEF_POS_TE, so that column falls back on the
    defence's overall receiving rating). All are the damped multipliers actually applied to projections, defence only."""
    teams = sorted(core["de"])
    cols = {"qb": lambda d: core["defPass"].get(d, 1.0), "rb_rush": lambda d: core["defRush"].get(d, 1.0)}
    for p in REC_POS:
        cols[f"{p.lower()}_rec"] = (lambda p: lambda d: core["defPosCatch"].get(d, {}).get(p, 1.0) * core["defPosYpr"].get(d, {}).get(p, 1.0))(p)
    vals = {k: {d: f(d) for d in teams} for k, f in cols.items()}
    out = []
    for d in teams:
        row = dict(team=d)
        for k in cols:
            order = sorted(teams, key=lambda t: -vals[k][t])
            row[k] = r(vals[k][d], 4)
            row[k + "_rk"] = order.index(d) + 1
        out.append(row)
    return out


def role_of(pffr, pl):
    """PFF alignment / route facts for a receiver (None when PFF has no row for him)."""
    x = pffr.get((analysis.name_key(pl["name"]), pff_roles.FIX.get(pl["team"], pl["team"])))
    return None if x is None or pl["pos"] == "QB" else {k: x[k] for k in ("label", "rr", "sl", "wd", "il", "bk", "tprr", "yprr", "grade", "weekly")}


def mu_of(pffmu, pl):
    """The opposing coverage's strength for a WR / TE / RB (PFF pairs), without defender names unless PFF_SHOW_DEFENDERS."""
    x = pffmu.get(pl["opp"], {}).get(pl["grp"] if pl["grp"] in ("WR", "TE", "RB") else "")
    if not x:
        return None
    return dict(x) if C.PFF_SHOW_DEFENDERS else {k: v for k, v in x.items() if k != "defs"}



def espn_auto(raw, rows, sched, week, log=False):
    """Out / IR statuses from the ESPN injury feed saved by `python -m pipeline.espn_inj` (data/raw/espn_inj.csv) -> {gsis_id: (status, note)}; empty if the file is missing."""
    path = f"{raw}/espn_inj.csv"
    if not os.path.exists(path):
        return {}
    ks = [k for k in kickoffs(sched, week).values() if k]
    if not ks:
        return {}
    since = min(ks) - dt.timedelta(days=3)
    ids = {}
    for r in load_csv(f"{raw}/depth.csv") if os.path.exists(f"{raw}/depth.csv") else []:
        ids[(espn_inj.norm(r["player_name"]), r["team"])] = r["gsis_id"]
    last = {}
    for r in rows:
        if r["player_id"] not in last or r["week"] >= last[r["player_id"]][0]:
            last[r["player_id"]] = (r["week"], r["player_display_name"], r["team"])
    for i, (_, n, t) in last.items():
        ids.setdefault((espn_inj.norm(n), t), i)
    auto = espn_inj.auto_statuses(load_csv(path), ids, since)
    if auto:
        print(f"ESPN injuries: {len(auto)} automatic statuses ({sum(1 for s, _ in auto.values() if s == 'IR')} IR, {sum(1 for s, _ in auto.values() if s == 'Out')} Out); "
              + ", ".join(f"{(ids_name(ids, i))}" for i in list(auto)[:12]))
    if auto and log:                                            # one line per (week, player, status), the first time it is seen: the audit trail for automatic statuses
        path = "data/log/espn_status_log.csv"
        seen = set()
        if os.path.exists(path):
            seen = {(r["week"], r["gsis_id"], r["status"]) for r in load_csv(path)}
        new = [(week, i, ids_name(ids, i), s, n.replace(",", ";"), dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")) for i, (s, n) in auto.items() if (str(week), i, s) not in seen]
        if new:
            fresh = not os.path.exists(path)
            with open(path, "a", newline="") as f:
                w = csv.writer(f)
                if fresh:
                    w.writerow(["week", "gsis_id", "name", "status", "note", "first_seen"])
                w.writerows(new)
    return auto


def ids_name(ids, i):
    return next((n for (n, t), v in ids.items() if v == i), i)

def main(raw="data/raw", out="site/data", log=True, fetch_wx=True, force_week=None):
    os.makedirs(out, exist_ok=True)
    P = params()
    W = C.DEFAULT_SCORING
    rows = load_weekly(f"{raw}/weekly.csv")
    sched = load_csv(f"{raw}/schedule.csv")
    inj = load_csv(f"{raw}/injuries.csv") if os.path.exists(f"{raw}/injuries.csv") else []
    snaps = analysis.load_snaps(f"{raw}/snaps.csv")
    week = target_week(sched, force_week or C.PROJECT_WEEK)
    if not week:
        print("No unplayed games found - nothing to project (off-season?). Leaving site/data as it was.")
        return 0
    mu = matchups(sched, week)
    if not rows:
        raise SystemExit("weekly.csv is empty; run `python -m pipeline.fetch` first")

    # history is every week BEFORE the one being projected, and nothing else: on a Monday afternoon Sunday's games are already in the
    # file but the target week is still the current one, so passing everything would put a player's own result in his history
    hist = [x for x in rows if x["week"] < week]
    held = len(rows) - len(hist)
    if held:
        print(f"held back {held} rows from week {week} or later so the projection cannot see its own answers")

    by_team_wx, wx_rows = weather.week_weather(sched, week, P, weather.load_overrides(), fetch=fetch_wx)
    status = statuses(inj, week)
    manual = manual_statuses(week)                       # late news the injury feed has not caught yet (data/log/nfl_status_overrides.csv)
    auto = espn_auto(raw, rows, sched, week, log)            # game-day inactives and IR from ESPN's injury feed (pipeline/espn_inj.py); a manual row below still wins
    status.update({i: s for i, (s, _) in auto.items() if i not in manual})
    status.update(manual)
    starter_ids = {i for i, st in manual.items() if st.lower() == "starter"}
    backup_ids = {i for i, st in manual.items() if st.lower() == "backup"}      # a quarterback named by hand as no longer the starter: his attempts and carries drop to the backup sliver
    out_ids = {i for i, st in status.items() if re.match(r"(out|ir)", st, re.I)}
    dpt = depth_map(load_csv(f"{raw}/depth.csv")) if os.path.exists(f"{raw}/depth.csv") else {}
    # players who changed teams since their last game (the depth chart already shows the new team); the hand-entered `team` column wins
    rows_name = {x["player_id"]: x["player_display_name"] for x in rows}
    moves = depth_moves(rows, load_csv(f"{raw}/depth.csv")) if os.path.exists(f"{raw}/depth.csv") else {}
    team_override = {i: t for i, (t, _) in moves.items()}
    team_override.update(manual_teams(week))
    old_team = {i: o for i, (t, o) in moves.items()}
    for x in rows:
        if x["player_id"] in team_override and x["week"] < week:
            old_team.setdefault(x["player_id"], x["team"])
    if moves:
        print(f"depth chart shows {len(moves)} players on a new team: " + ", ".join(f"{rows_name.get(i, i)} {o}->{t}" for i, (t, o) in list(moves.items())[:12]))
    sit_fracs = {}
    if P.get("SIT_TD_W") and os.path.exists(f"{raw}/pbp_slim.csv"):
        from . import situation
        sit_fracs = situation.fracs(situation.load_plays(f"{raw}/pbp_slim.csv"), week, P)       # goal-line / red-zone shares from this season's plays before the target week
    import csv as _csv
    depth_team = {r["gsis_id"]: (r["team"], r["pos_abb"]) for r in load_csv(f"{raw}/depth.csv")} if os.path.exists(f"{raw}/depth.csv") else {}
    names = {r["gsis_id"]: r["name"] for r in _csv.DictReader(open("data/log/nfl_status_overrides.csv")) if r.get("gsis_id")} if os.path.exists("data/log/nfl_status_overrides.csv") else {}
    known = {x["player_id"] for x in rows}
    stubs = {i: dict(name=names.get(i, i), pos=depth_team[i][1] if i in depth_team else "QB", team=team_override.get(i) or (depth_team[i][0] if i in depth_team else ""), grp=depth_team[i][1] if i in depth_team else "QB") for i in starter_ids if i not in known and (i in depth_team or i in team_override)}
    core = nfl_core(hist, mu, by_team_wx, dict(P, OUT_IDS=out_ids, STARTER_IDS=starter_ids, STUBS=stubs, BACKUP_IDS=backup_ids, TEAM_OVERRIDE=team_override, QB1_IDS={i for i, d in dpt.items() if d["slot"] == "QB1"}, SIT_FRACS=sit_fracs))
    # starters (depth chart rank 1, WR 1-3) the injury report lists Out or Doubtful, by team, for the Game Board warning
    outs = {}
    for x in inj:
        st = x.get("report_status") or ""
        d = dpt.get(x.get("gsis_id"))
        if int(num(x.get("week"))) == week and d and d["st"] and re.match(r"(out|ir|doubt)", st, re.I):
            outs.setdefault(x["team"], []).append(dict(name=x["full_name"], pos=x["position"], slot=d["slot"], status=st, id=x["gsis_id"]))
    # teammates at the position of a starter who is OUT: their volume is an assumption (the model re-spreads it), not an observation, so no lean is flagged for them
    shift = {(t, o["pos"]) for t, v in outs.items() for o in v if re.match(r"(out|ir)", o["status"], re.I) and o["pos"] in ("RB", "WR")}
    kick = kickoffs(sched, week)

    # rank each opponent within the position group it is being judged on, so "+4.7%" carries the context that makes it readable
    pos_fac, pos_rank = {}, {}
    for pl in core["players"]:
        pos_fac.setdefault(pos_group(pl), {}).setdefault(pl["opp"], opp_pos_factor(pl, P))
    for g, d in pos_fac.items():
        order = sorted(d, key=lambda t: -d[t])
        pos_rank[g] = {t: (i + 1, len(order)) for i, t in enumerate(order)}

    proj = []
    # returning stars: a depth-chart starter who has missed 2+ of his team's games, or left a game early lately (partial game, snaps well under his usual share).
    # His history (few games, light games) makes the projection low against a role he is expected to have back, so the lean is suppressed, as for thin and role-shift players.
    team_games = {}
    for x in hist:
        team_games.setdefault(x["team"], set()).add(x["week"])
    early_exit = {pid for (pid, wk), v in analysis.partial_games(f"{raw}/snaps.csv", rows, pbp_path=f"{raw}/pbp_slim.csv").items() if wk >= week - P["RET_WEEKS"]}
    pffmu = pff_matchups.matchups(raw, C.SEASON, week)
    pffr = pff_roles.roles(pff_roles.load(f"{raw}/pff_hist/pff_receiving_{C.SEASON}.csv"), week)
    def make_proj(core):
        proj = []
        for pl in core["players"]:
            d = derive(pl, W, P)
            d_pos = dpt.get(pl["id"])
            ret = int(bool(d_pos and d_pos["st"] and pl["pos"] in ("QB", "RB", "WR", "TE") and pl["g"] >= 3
                           and (len(team_games.get(pl["team"], ())) - pl["g"] >= P["RET_MISSED"] or pl["id"] in early_exit)))
            away = pl["opp"] if pl["siteTag"] == "vs" else pl["team"]
            home = pl["team"] if pl["siteTag"] == "vs" else pl["opp"]
            g = pos_group(pl)
            rk = pos_rank.get(g, {}).get(pl["opp"])
            k0 = kick.get(pl["team"])
            proj.append(dict(
                id=pl["id"], name=pl["name"], pos=pl["pos"], grp=pl["grp"], team=pl["team"], opp=pl["opp"], home=int(pl["siteTag"] == "vs"),
                game=game_label(away, home), ko=utc(k0), status=status.get(pl["id"], ""), moved=(old_team.get(pl["id"]) if team_override.get(pl["id"]) not in (None, old_team.get(pl["id"])) else None), depth=dpt.get(pl["id"]), shift=int((pl["team"], pl["pos"]) in shift and pl["id"] not in out_ids), ret=ret, g=pl["g"], rest=pl["rest"], role=role_of(pffr, pl), mu=mu_of(pffmu, pl),
                wind=r(pl["wind"], 1) if pl["wind"] != "" else None,
                # volumes (rounded to one decimal, as displayed) and the rates the browser multiplies them by when you override a volume
                car=d["car"], tgt=d["tgt"], att=d["att"], ypc=r(pl["ypc"], 4), cr=r(pl["cr"], 4), ypr=r(pl["ypr"], 4), ypa=r(pl["ypa"], 4), cmp=r(pl["compRate"], 4),
                a_rush=r(pl["dr"] * pl["site"], 4), a_catch=r(pl["dc"], 4), a_ypr=r(pl["dy"] * pl["site"], 4), a_pass=r(pl["dp"] * pl["site"], 4),
                a_comp=r(pl["dcomp"], 4), a_sack=r(pl["dsack"], 4),
                rtd_r=r(pl["rushTdRate"], 5), rectd_r=r(pl["recTdRate"], 5), ptd_r=r(pl["ptdRate"], 5), int_r=r(pl["intRate"], 5),
                sack_r=r(pl["sackRate"], 5), fum_t=r(pl["fumTouch"], 6), fum_a=r(pl["fumAtt"], 6), two_r=r(pl["twoRate"], 6),
                a_rtd=r(td_adj(td_base(pl, "dr"), P["LAMBDA_RUSH_TD"]) * pl["site"], 4),
                a_rectd=r(td_adj(td_base(pl, "dc") * td_base(pl, "dy"), P["LAMBDA_REC_TD"]) * pl["site"], 4),
                a_ptd=r(td_adj(td_base(pl, "dp"), P["LAMBDA_PASS_TD"]) * pl["site"], 4),
                # situational touchdown rates per carry / per target (goal-line and red-zone share), blended with the rates above at meta.sit_w
                sit_r=r((pl["glFrac"] * P["SIT_R_GL"] + (1 - pl["glFrac"]) * P["SIT_R_OP"]) * pl["site"], 5),
                sit_c=r((pl["rzFrac"] * P["SIT_R_RZ"] + (1 - pl["rzFrac"]) * P["SIT_R_RO"]) * pl["site"], 5),
                tcar=r(pl["teamCar"], 1), ttgt=r(pl["teamTgt"], 1), pp=r(pl.get("passPivot"), 4), cp=r(pl.get("compPivot"), 4),
                # the projection under the default scoring components (the browser recomputes points from these under any scoring preset)
                ry=r(d["rushY"], 2), rec=r(d["rec"], 3), recy=r(d["recY"], 2), py=r(d["passY"], 2), comp=r(d["comp"], 3), sacks=r(d["sacks"], 3),
                rtd=r(d["rushTD"], 4), rectd=r(d["recTD"], 4), ptd=r(d["passTD"], 4), int=r(d["int"], 4), fum=r(d["fum"], 4), two=r(d["two"], 5),
                ovp=r((opp_pos_factor(pl, P) - 1) * 100, 1), ork=f"{rk[0]}/{rk[1]}" if rk else None, pts=r(d["pts"], 2)))
        proj.sort(key=lambda x: -(x["car"] + x["tgt"] + x["att"] * 0.5))
        return proj
    proj = make_proj(core)
    # NFL availability from the prop lines (pipeline/nfl_noline.py, README 2026-12-04): a player with no line on a team the books are pricing is treated as out; a quarterback with no passing line is replaced by
    # a priced teammate. The core is run again with those ids and the removed players are kept on the page, zeroed and marked.
    nl_ids, qb_notes, qb_gone = nfl_noline.flags(proj, raw, manual_ids=set(manual))
    if nl_ids or qb_notes:
        first = {x["id"]: x for x in proj}
        core = nfl_core(hist, mu, by_team_wx, dict(P, OUT_IDS=out_ids | nl_ids | qb_gone, STARTER_IDS=starter_ids | set(qb_notes), STUBS=stubs, BACKUP_IDS=backup_ids, TEAM_OVERRIDE=team_override,
                                                   QB1_IDS={i for i, d in dpt.items() if d["slot"] == "QB1"}, SIT_FRACS=sit_fracs))
        proj = make_proj(core)
        for i in nl_ids | qb_gone:
            if i in first and not any(x["id"] == i for x in proj):
                z = dict(first[i], status="Out (no line)", note="Auto: no line posted while teammates are priced, so he is treated as out")
                for k in ("car", "tgt", "att", "ry", "rec", "recy", "py", "comp", "sacks", "rtd", "rectd", "ptd", "int", "fum", "two", "pts"):
                    z[k] = 0
                proj.append(z)
        for x in proj:
            if x["id"] in qb_notes:
                x["note"] = qb_notes[x["id"]]
        print(f"NFL no-line rule: {len(nl_ids)} players treated as out ({', '.join(first[i]['name'] for i in sorted(nl_ids, key=lambda i: -first[i]['pts'])[:12] if i in first)}); {len(qb_notes)} quarterback promotion(s)")
    dump(proj, out, "projections.json")

    games = game_rows(sched, week, wx_rows)
    for g in games:
        g["outs"] = {t: outs[t] for t in (g["away"], g["home"]) if t in outs}
    dump(games, out, "games.json")
    from . import fp as FP
    FP.build("data/log/fp_lines_log.csv", proj, f"{out}/fp_lines.json", dict(mean=list(C.FP_MEAN), sigma=list(C.FP_SIGMA)))
    lines_mod.main(raw, out, {g["game"] for g in games})        # live lines + consensus, if odds.csv exists
    from . import line_hist
    print(f"game logs for the Lines tab: {line_hist.write(rows, f'{out}/hist.json')} players")
    dump(wx_rows, out, "weather.json")
    from . import situation as SIT
    allow, allow_lg = SIT.allowed(hist)
    allow_rows = [dict(team=t, **{f"{g.lower()}_{k}": (r(v, 2) if k == "vs" else r(v, 1)) if k != "rank" else v for g, d in gs.items() for k, v in d.items() if k in ("pts", "yds", "td", "rank", "vs")}) for t, gs in sorted(allow.items())]
    mrows = matchup_table(core, mu, week, P)
    yac, yac_lg = pff_contact.team_table(raw, C.SEASON, week)          # display only: yards after contact allowed (PFF), no model input (tested, no gain)
    for row in mrows:
        row["yac"] = r(yac[row["team"]]["yac"], 2) if row["team"] in yac else None
    dump(dict(week=week, allowed=dict(rows=allow_rows, lg={g: {k: r(v, 2) for k, v in d.items()} for g, d in allow_lg.items()}), rows=mrows, ranks=position_rankings(core), lg=dict(yac=r(yac_lg, 3) if yac_lg else None, ypc=r(core["LG_YPC"], 3), catch=r(core["LG_CATCH"], 4), ypr=r(core["LG_YPR"], 3),
                                                                        pos={p: dict(catch=r(v["catch"], 3), ypr=r(v["ypr"], 2)) for p, v in core["posBase"].items()})),
         out, "matchups.json")
    dump(stakes.load(os.path.join(raw, "schedule.csv"), C.SEASON), out, "stakes.json")          # display only: clinched / eliminated, counted from the schedule (README 2026-12-31)

    # --- Efficiency / Usage / Trends / Coverage: every row in the file, with unprocessed team-weeks dropped -------------------------
    Pl, team_week, live = analysis.aggregate(rows, snaps)
    dump(analysis.efficiency(Pl), out, "efficiency.json")
    dump(analysis.usage(Pl), out, "usage.json")
    dump(dict(season=C.SEASON, years="2023-25", note="Over rates are higher against soft defences on both. The model's own defence adjustment is damped, which is why a gap remains.", tiers=hitrates.tiers_now(rows), lines=hitrates.line_table(raw), hist=hitrates.hist_table()), out, "hitrates.json")
    try:
        dump(cal_prob.fit(cal_prob.graded_nfl(prob.SPEC)), out, "calprob.json")
    except (OSError, KeyError, ValueError, ZeroDivisionError) as e:
        print(f"calibrated probabilities not refit: {e}")
    try:
        dump(json.load(open("data/ranges.json"))["nfl"], out, "ranges.json")
    except (OSError, KeyError, ValueError) as e:
        print(f"typical ranges not published: {e}")
    ut = analysis.usage_trend(Pl)
    for u in ut:
        u["role"] = role_of(pffr, u)
    dump(ut, out, "usage_trend.json")
    dump(analysis.trends(Pl), out, "trends.json")
    dump(analysis.coverage(team_week, live), out, "coverage.json")
    dump(teamstats.build(teamstats.nfl_team_games(rows, sched), neutral=teamstats.neutral_pass_rates(f"{raw}/pbp_slim.csv")), out, "teams.json")

    # --- Accuracy log (written ONCE per week, before the games) and its scorecard --------------------------------------------------------
    gaps = history_gaps(rows, sched, week)
    if gaps:
        print(f"::warning::history is incomplete ({len(gaps)} earlier games have no box scores yet, e.g. {gaps[0]}); showing projections but NOT logging them")
    logged = scorecard.log_week(C.SEASON, week, core, hist, status, kick, P) if (log and not gaps) else 0
    imported = legacy.import_sheet_log() if log else 0
    if imported:
        print(f"imported {imported} rows from the Google-Sheet model's own log")
    partial = analysis.partial_games(f"{raw}/snaps.csv", rows, pbp_path=f"{raw}/pbp_slim.csv")
    sc = scorecard.score(rows, live, P=P, partial=partial)
    sc["legacy"] = scorecard.score(rows, live, P=P, stamp_override=legacy.STAMP, partial=partial)
    dump(sc, out, "scorecard.json")
    nres = results.main(rows, live, out, partial=partial)

    now = dt.datetime.now(dt.timezone.utc)
    dump(dict(season=C.SEASON, week=week, generated=now.isoformat(timespec="seconds"), stamp=scorecard.stamp(P),
              mean_factor=C.MEAN_FACTOR, window=C.ROLLING_WINDOW, cal_pass=P["CAL_PASS_SLOPE"], cal_comp=P["CAL_COMP_SLOPE"], sit_w=P["SIT_TD_W"], default_scoring=C.DEFAULT_SCORING,
              players=len(proj), games=len(games), history_rows=len(hist), history_gaps=gaps[:6], asof_week=int(max(x["week"] for x in rows)),
              weather=dict(on=P["WEATHER_ON"], threshold=P["WX_WIND_THRESHOLD"]),
              edge_min=C.EDGE_MIN * 100, pp_breakeven=C.PP_BREAKEVEN * 100,
              markets={v[0]: dict(label=v[1], a=v[2], b=v[3], law=v[4]) for v in [*C.ODDS_MARKETS.values(), *C.PP_VOLUME_MARKETS.values()]},
              depth_ts=(load_csv(f"{raw}/depth.csv")[0]["dt"] if os.path.exists(f"{raw}/depth.csv") and load_csv(f"{raw}/depth.csv") else None),
              first_kick=min((g["ko"] for g in games if g["ko"]), default=None),
              backtests=sorted(f[len("backtest_"):-5] for f in os.listdir(out) if f.startswith("backtest_") and f.endswith(".json"))),
         out, "meta.json")
    print(f"week {week}: projected {len(proj)} players in {len(games)} games; logged {logged} rows; scorecard has {sc['scored']} scored, {nres} graded week(s)")
    return len(proj)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--out", default="site/data")
    ap.add_argument("--no-log", action="store_true")
    ap.add_argument("--no-weather", action="store_true")
    ap.add_argument("--week", type=int)
    a = ap.parse_args()
    sys.exit(0 if main(a.raw, a.out, not a.no_log, not a.no_weather, a.week) is not None else 1)
