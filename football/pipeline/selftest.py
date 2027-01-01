"""Offline checks that need no network and no key:  python -m pipeline.selftest

1. The Odds API response parser, on a stub shaped like the documented payload (the live API is not reachable from the dev sandbox).
2. Name matching: a shared name across two teams must never land one team's price on another team's player.
3. Consensus maths: de-vigged probability, median line snapped to a posted line, DFS books kept out of the consensus.
"""
import json, os, tempfile
from . import config as C, fetch_odds, lines


def stub(ev_id="e1", away="Buffalo Bills", home="Los Angeles Rams"):
    ev = dict(id=ev_id, away_team=away, home_team=home, commence_time="2026-10-11T17:00:00Z")
    def mk(key, outs):
        return dict(key=key, outcomes=[o for who, pt, ov, un in outs for o in (
            dict(name="Over", description=who, price=ov, point=pt), dict(name="Under", description=who, price=un, point=pt))])
    odds = dict(bookmakers=[
        dict(key="draftkings", markets=[mk("player_pass_yds", [("Josh Allen", 249.5, -115, -105)]), mk("player_sacks", [("Josh Allen", 1.5, 120, -150)])]),
        dict(key="fanduel", markets=[mk("player_pass_yds", [("Josh Allen", 249.5, -110, -110)])]),
        dict(key="betmgm", markets=[mk("player_pass_yds", [("Josh Allen", 251.5, -110, -110)])]),
        dict(key="prizepicks", markets=[mk("player_pass_yds", [("Josh Allen", 245.5, -119, -119)])]),
        # a shared name: this book posted two different lines for "Josh Allen" -> must be dropped, not guessed
        dict(key="betrivers", markets=[dict(key="player_pass_yds", outcomes=[
            dict(name="Over", description="Josh Allen", price=-110, point=249.5), dict(name="Under", description="Josh Allen", price=-110, point=249.5),
            dict(name="Over", description="Josh Allen", price=-110, point=0.5), dict(name="Under", description="Josh Allen", price=-110, point=0.5)])]),
    ])
    return ev, odds


def main():
    ev, odds = stub()
    rows = fetch_odds.parse_event(ev, odds, "2026-10-10T12:00:00+00:00")
    assert not [r for r in rows if r["book"] == "betrivers"], "a conflicting shared-name book must be dropped"
    assert {r["book"] for r in rows} == {"draftkings", "fanduel", "betmgm", "prizepicks"}, {r["book"] for r in rows}
    assert all(r["game"] == "BUF @ LA" for r in rows), rows[0]["game"]

    players = [dict(id="A", name="Josh Allen", team="BUF", pos="QB", att=32.1),
               dict(id="B", name="Josh Allen", team="JAX", pos="LB", att=0.0),          # the other Josh Allen is not in this game
               dict(id="C", name="Puka Nacua", team="LA", pos="WR", att=0.0)]
    res = lines.build_lines(rows, players)
    by = {(r["name"], r["stat"]): r for r in res["rows"]}
    pass_y = by[("Josh Allen", "passY")]
    assert pass_y["id"] == "A" and pass_y["team"] == "BUF"
    c = pass_y["cons"]
    assert c["line"] == 249.5 and c["n"] == 2 and c["n_books"] == 3 and (c["lo"], c["hi"]) == (249.5, 251.5), c   # median snapped to a posted line
    assert pass_y["dfs"] == {"prizepicks": 245.5}, pass_y["dfs"]                                                     # DFS stays out of the consensus
    # de-vigged: DK -115/-105 -> 0.5130, FD -110/-110 -> 0.5; consensus is their mean
    want = (lines.devig_over(-115, -105) + 0.5) / 2
    assert abs(c["p_over"] - round(want, 4)) < 1e-9, (c["p_over"], want)
    assert ("Josh Allen", "sacks") in by and by[("Josh Allen", "sacks")]["id"] == "A"
    assert fair_ok(lines.fair_american(0.6)) and lines.fair_american(0.4) == 150
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "lines_log.csv")
        import datetime as dt
        before = dt.datetime(2026, 10, 10, 12, 0, tzinfo=dt.timezone.utc)
        assert lines.snapshot_pregame(res, log=log, now=before) == len(res["rows"])
        later = dt.datetime(2026, 10, 11, 18, 0, tzinfo=dt.timezone.utc)
        assert lines.snapshot_pregame(res, log=log, now=later) == 0                                                # started: frozen, not rewritten
    cfb_checks()
    bowl_checks()
    stakes_checks()
    cfb_lines_checks()
    print("selftest ok:", len(rows), "rows,", len(res["rows"]), "lines")


def cfb_stub():
    """A /games/players payload shaped like the documented response (game -> teams -> categories -> types -> athletes)."""
    def cat(name, **types):
        return dict(name=name, types=[dict(name=k, athletes=[dict(id=i, name=n, stat=v) for i, n, v in vs]) for k, vs in types.items()])
    home = dict(team="Ohio State", conference="Big Ten", homeAway="home", categories=[
        cat("passing", **{"C/ATT": [("1", "QB One", "27/41")], "YDS": [("1", "QB One", "310")], "TD": [("1", "QB One", "3")], "INT": [("1", "QB One", "1")]}),
        cat("rushing", **{"CAR": [("2", "RB Two", "18"), ("1", "QB One", "4")], "YDS": [("2", "RB Two", "96"), ("1", "QB One", "-3")], "TD": [("2", "RB Two", "1")]}),
        cat("receiving", **{"REC": [("3", "WR Three", "7")], "YDS": [("3", "WR Three", "121")], "TD": [("3", "WR Three", "2")]}),
        cat("fumbles", **{"LOST": [("2", "RB Two", "1")]}),
        cat("defensive", **{"TOT": [("9", "LB Nine", "11")]}),
    ])
    away = dict(team="Michigan", conference="Big Ten", homeAway="away", categories=[cat("rushing", **{"CAR": [("7", "RB Seven", "10")], "YDS": [("7", "RB Seven", "40")]})])
    return [dict(id=1, teams=[home, away])]


def cfb_checks():
    from . import cfb_data
    rows = cfb_data.flatten_week(cfb_stub(), 3, {"1": "QB"})
    by = {r["playerId"]: r for r in rows}
    assert set(by) == {"1", "2", "3", "7"}, set(by)                    # the linebacker (defence only) is dropped
    q = by["1"]
    assert (q["completions"], q["attempts"], q["passing_yards"], q["passing_tds"], q["interceptions"]) == (27, 41, 310, 3, 1), q
    assert (q["carries"], q["rushing_yards"]) == (4, -3) and q["position"] == "QB" and q["opponent"] == "Michigan" and q["home"] is True
    assert by["2"]["fumbles_lost"] == 1 and by["3"]["receiving_yards"] == 121 and by["7"]["opponent"] == "Ohio State" and by["7"]["home"] is False
    print("college parser ok")


def bowl_checks():
    """Bowl support: postseason games are grouped into Tue-Mon data weeks after the last regular week, and box scores are fetched once per CFBD postseason week whose finished count changed."""
    from . import cfb_data
    g = lambda i, d, done, cw: dict(id=i, week=cw, startDate=d, completed=done, homeTeam="Ohio State", awayTeam="Michigan", homeConference="Big Ten", awayConference="Big Ten", homePoints=1 if done else None, awayPoints=0 if done else None)
    raw = [g(11, "2026-12-15T22:30:00.000Z", True, 1), g(12, "2026-12-16T02:00:00.000Z", False, 1), g(13, "2026-12-19T17:00:00.000Z", False, 1), g(14, "2027-01-01T18:00:00.000Z", False, 2)]
    assert cfb_data.post_weeks(raw, 16) == {"11": 16, "12": 16, "13": 16, "14": 18}, cfb_data.post_weeks(raw, 16)      # 02:00Z Dec 16 is still Tuesday evening Eastern
    calls_seen = []
    def getter(path, key, **kw):
        calls_seen.append(path)
        if path == "/games":
            return raw
        if path == "/player/usage":
            return [dict(id=1, position="QB")]
        stub = cfb_stub()
        stub[0]["id"] = 11
        return stub
    reg = [dict(id=1, week=15, startDate="2026-12-12T20:00:00Z", completed=True, homeTeam="Army", awayTeam="Navy", homeConference="", awayConference="", homePoints=1, awayPoints=0)]
    meta = dict(fetched={})
    total, done = {15: 1}, {15: 1}
    calls, rows = cfb_data.postseason(2026, "k", reg, [], meta, total, done, 0, None, "x", "", getter=getter)
    assert sorted({str(x["week"]) for x in reg}) == ["15", "16", "18"] and total[16] == 3 and done[16] == 1, (total, done)
    assert {int(float(r["week"])) for r in rows} == {16} and len(rows) == 4 and meta["post"] == {"1": 1}, (rows, meta)
    assert calls_seen.count("/games/players") == 1 and meta["fetched"].get("16") == 1
    n = len(calls_seen)
    cfb_data.postseason(2026, "k", reg, rows, meta, {15: 1}, {15: 1}, 0, {}, "x", "", getter=getter)
    assert len(calls_seen) == n + 1, "nothing new -> only the schedule call"
    print("bowl support ok")


def cfb_lines_checks():
    from . import cfb_lines as L
    names = ["Texas", "Texas A&M", "Washington", "Washington State", "Miami", "Miami (OH)", "San José State"]
    got = {n: L.resolve(n, names) for n in ("Texas A&M Aggies", "Texas Longhorns", "Washington State Cougars", "Washington Huskies", "Miami (OH) RedHawks", "Miami Hurricanes", "San Jose State Spartans")}
    assert list(got.values()) == ["Texas A&M", "Texas", "Washington State", "Washington", "Miami (OH)", "Miami", "San José State"], got
    ev = [dict(id="1", commence_time="2026-10-17T16:00:00Z", home_team="Texas Longhorns", away_team="Ohio State Buckeyes", bookmakers=[
        dict(key="a", markets=[dict(key="spreads", outcomes=[dict(name="Texas Longhorns", point=-3.5)]), dict(key="totals", outcomes=[dict(name="Over", point=55.5)])]),
        dict(key="b", markets=[dict(key="spreads", outcomes=[dict(name="Texas Longhorns", point=-4.5)]), dict(key="totals", outcomes=[dict(name="Over", point=56.5)])])])]
    lines = fetch_odds.parse_game_lines(ev)
    assert lines[0]["home_spread"] == -4.0 and lines[0]["total"] == 56.0
    games = [dict(home="Ohio State", away="Texas", ko="2026-10-17T16:00:00Z")]       # neutral site: CFBD calls the other team "home"
    assert L.attach(games, lines) == [] and games[0]["spread"] == -4.0 and games[0]["away_imp"] > games[0]["home_imp"], games
    print("college lines ok")
    cfb_props_checks()
    depth_checks()
    totals_checks()
    spread_checks()
    fp_lean_checks()
    partial_checks()
    fp_checks()


def fp_checks():
    import datetime as dt, tempfile
    ev = dict(id="f1", commence_time="2099-10-20T00:20:00Z", home_team="Green Bay Packers", away_team="Dallas Cowboys")
    odds = dict(bookmakers=[dict(key="prizepicks", markets=[dict(key="player_fantasy_points", outcomes=[
        dict(name="Over", description="Jordan Love", point=19.5, price=-119), dict(name="Under", description="Jordan Love", point=19.5, price=-119)])]),
        dict(key="underdog", markets=[dict(key="player_fantasy_points", outcomes=[dict(name="Over", description="Jordan Love", point=20.5, price=-110)])])])
    rows = [x for x in fetch_odds.parse_event(ev, odds, "2026-10-18T22:00:00", markets=fetch_odds.FP_SPEC) if x["book"] == C.FP_BOOK]
    assert len(rows) == 1 and rows[0]["stat"] == "fp" and rows[0]["line"] == 19.5, rows
    assert fetch_odds.parse_event(ev, odds, "t") == [], "the fantasy market must not leak into the prop rows"
    p = tempfile.mkdtemp() + "/fp.csv"
    assert fetch_odds.snapshot_fp(rows, dt.datetime(2026, 10, 18, tzinfo=dt.timezone.utc), p) == 1
    rows[0]["line"] = 20.5
    assert fetch_odds.snapshot_fp(rows, dt.datetime(2026, 10, 18, tzinfo=dt.timezone.utc), p) == 1 and len(fetch_odds.read_rows(p)) == 1
    assert fetch_odds.snapshot_fp(rows, dt.datetime(2099, 10, 21, tzinfo=dt.timezone.utc), p) == 0                     # started: untouched
    print("fantasy-points log ok")


def partial_checks():
    import csv, tempfile
    from .analysis import partial_games
    d = tempfile.mkdtemp(); p = d + "/snaps.csv"
    with open(p, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["season", "week", "player", "team", "position", "offense_snaps", "offense_pct"])
        for wk, pct, n in [(1, 0.8, 60), (2, 0.8, 58), (3, 0.7, 50), (4, 0.2, 14)]:
            w.writerow([2026, wk, "Some Back", "XXX", "RB", n, pct])
        for wk, pct, n in [(1, 0.8, 60), (2, 0.8, 58), (3, 0.7, 50), (4, 0.7, 50)]:
            w.writerow([2026, wk, "Steady Back", "XXX", "RB", n, pct])
        for wk, pct, n in [(1, 1.0, 70), (2, 1.0, 70), (3, 1.0, 70), (4, 0.0, 0)]:
            w.writerow([2026, wk, "Some Tackle", "XXX", "T", n, pct])
    rows = [dict(player_display_name=n, team="XXX", week=4, player_id=i) for n, i in (("Some Back", "a"), ("Steady Back", "b"), ("Some Tackle", "c"))]
    pb = d + "/pbp.csv"
    with open(pb, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["week", "posteam", "qtr", "passer_player_id", "rusher_player_id", "receiver_player_id"])
        w.writerow([4, "XXX", 1, "", "a", ""]); w.writerow([4, "XXX", 2, "", "a", ""]); w.writerow([4, "XXX", 4, "", "b", ""])
        for q in [1, 2] * 7:                      # plays with no skill player listed still count toward the team's first-half snaps
            w.writerow([4, "XXX", q, "", "", ""])
    got = partial_games(p, rows, pbp_path=pb)
    assert list(got) == [("a", 4)] and got[("a", 4)]["pct"] == 0.2 and got[("a", 4)]["last_q"] == 2 and got[("a", 4)]["void"] == "likely" and got[("a", 4)]["team_h1"] == 16, got
    print("partial games ok")


def fp_lean_checks():
    import random, tempfile
    from . import fp
    random.seed(3)
    pairs = []
    for _ in range(600):
        med = random.uniform(4, 22)
        mean = 2.0 + 0.9 * med
        pairs.append((med, mean + random.gauss(0, 4.0 + 0.25 * mean)))
    f = fp.fit(pairs)
    assert f and abs(f["mean"][1] - 0.9) < 0.12 and f["sigma"][1] > 0.05 and f["n"] == 600, f
    assert fp.fit(pairs[:50]) is None
    d = tempfile.mkdtemp()
    log = d + "/fp.csv"
    fetch_odds.write_rows  # noqa: B018 (module imported above)
    import csv as _csv
    with open(log, "w", newline="") as fh:
        w = _csv.DictWriter(fh, fieldnames=fetch_odds.FP_COLS); w.writeheader()
        w.writerow(dict(ts="t", event="e", commence="2099-01-01T00:00:00Z", game="A @ B", home="B", away="A", player="Dak Prescott", book="prizepicks", line="19", over="-137", under="-137"))
        w.writerow(dict(ts="t", event="e", commence="2099-01-01T00:00:00Z", game="A @ B", home="B", away="A", player="Dak Prescott", book="prizepicks", line="19", over="-137", under="-137"))
    n = fp.build(log, [dict(id="1", name="Dak Prescott", team="B", pos="QB", game="A @ B"), dict(id="2", name="Dak Prescott", team="Z", pos="QB")], d + "/o.json", dict(mean=[2, 0.9], sigma=[4, 0.25]))
    assert n == 2 and json.load(open(d + "/o.json"))["rows"][0]["id"] == "1", n      # matched by name AND a team in the game
    print("fantasy-points lean ok")


def spread_checks():
    import random
    from . import cfb_spread as S, cfb_lines_data as LD
    random.seed(7)
    true = {f"T{i}": random.gauss(0, 10) for i in range(24)}
    games = []
    for wk in range(1, 11):
        names = list(true); random.shuffle(names)
        for h, a in zip(names[::2], names[1::2]):
            m = true[h] - true[a] + 2.5 + random.gauss(0, 13)
            games.append(dict(id=f"{wk}{h}", week=wk, home=h, away=a, neutral=False, done=True, hp=30 + m / 2, ap=30 - m / 2, date=""))
    rat, hfa = S.fit_margin(games, {}, 2.0, 1.0)
    xs = [true[t] for t in true]; ys = [rat[t] for t in true]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    corr = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)) ** 0.5
    assert corr > 0.9 and 1.0 < hfa < 4.0, (corr, hfa)
    pp = S.walk_forward({2026: games}, 2026, 4.0, 1.0)
    assert pp and all("model_margin" in p for p in pp)
    rows = LD.parse_lines([dict(id=1, week=3, homeTeam="Texas", awayTeam="Ohio State", lines=[dict(spread=-3.5, overUnder=55.5, formattedSpread="Texas -3.5"), dict(spread=3.5, overUnder=56.5, formattedSpread="Texas -3.5")])], 2025)
    assert rows[0]["home_spread"] == -3.5 and rows[0]["total"] == 56.0, rows
    ro = LD.parse_lines([dict(id=1, week=3, homeTeam="Texas", awayTeam="Ohio State", lines=[dict(spread=-3.5, overUnder=55.5, spreadOpen=-2.5, overUnderOpen=54.5, formattedSpread="Texas -3.5")])], 2025)
    assert ro[0]["open_total"] == 54.5 and ro[0]["open_spread"] == -2.5, ro
    print("spread model ok")


def totals_checks():
    import random
    from . import cfb_totals as T
    random.seed(5)
    rows = [[random.gauss(0, 1), random.gauss(0, 2)] for _ in range(400)]
    ys = [3.0 * r[0] - 1.0 * r[1] + random.gauss(0, 0.5) for r in rows]
    coef, mean, sd, ym = T.ridge(rows, ys, 1.0)
    assert abs(coef[0] / sd[0] - 3.0) < 0.2 and abs(coef[1] / sd[1] + 1.0) < 0.2, (coef, sd)
    print("totals ridge ok")


def depth_checks():
    from .slate import depth_map
    rows = [dict(team="KC", gsis_id=g, pos_abb=p, pos_slot="1", pos_rank=str(r)) for g, p, r in
            [("a", "QB", 1), ("b", "QB", 2), ("c", "WR", 1), ("d", "WR", 3), ("e", "WR", 4), ("f", "RB", 1), ("f", "RB", 2)]]
    m = depth_map(rows)
    assert m["a"]["st"] == 1 and m["b"]["st"] == 0 and m["d"]["st"] == 1 and m["e"]["st"] == 0 and m["d"]["slot"] == "WR3" and m["f"]["rank"] == 1, m
    print("depth chart ok")


def cfb_props_checks():
    """College props: market subset, CFBD team names on the rows, and the lines builder matching a college player to the right team."""
    from . import lines
    ev = dict(id="c1", commence_time="2026-10-17T16:00:00Z", home_team="Tulane Green Wave", away_team="Memphis Tigers")
    odds = dict(bookmakers=[
        dict(key="fanduel", markets=[dict(key="player_rush_yds", outcomes=[dict(name="Over", description="Sutton Smith", point=62.5, price=-115), dict(name="Under", description="Sutton Smith", point=62.5, price=-105)]),
                                     dict(key="player_anytime_td", outcomes=[dict(name="Yes", description="Sutton Smith", price=100)])]),
        dict(key="prizepicks", markets=[dict(key="player_rush_yds", outcomes=[dict(name="Over", description="Sutton Smith", point=60.5, price=-119), dict(name="Under", description="Sutton Smith", point=60.5, price=-119)])])])
    specs = {k: C.ODDS_MARKETS[k] for k in C.CFB_ODDS_MARKETS}
    rows = fetch_odds.parse_event(ev, odds, "2026-10-16T12:00:00", markets=specs, teams=("Memphis", "Tulane"))
    assert len(rows) == 2 and {r["book"] for r in rows} == {"fanduel", "prizepicks"} and rows[0]["home"] == "Tulane" and rows[0]["stat"] == "rushY", rows
    res = lines.build_lines(rows, [dict(id="9", name="Sutton Smith", team="Tulane", pos="RB"), dict(id="8", name="Sutton Smith", team="Ohio", pos="RB")])
    assert res["n"] == 1 and res["rows"][0]["id"] == "9" and res["rows"][0]["cons"]["line"] == 62.5 and res["rows"][0]["dfs"]["prizepicks"] == 60.5, res
    print("college props ok")


def line_snapshots_check():
    from datetime import datetime, timezone
    from . import line_snapshots
    ev = [dict(id="a", commence_time="2026-10-22T00:15:00Z", home_team="H", away_team="A", bookmakers=[dict(key="fanduel", markets=[
        dict(key="spreads", outcomes=[dict(name="H", point=-3.5), dict(name="A", point=3.5)]), dict(key="totals", outcomes=[dict(name="Over", point=44.5), dict(name="Under", point=44.5)])])]),
          dict(id="b", commence_time="2026-10-20T00:15:00Z", home_team="H2", away_team="A2", bookmakers=[dict(key="fanduel", markets=[dict(key="totals", outcomes=[dict(name="Over", point=40.5)])])])]
    rows = line_snapshots.snapshot("nfl", ev, datetime(2026, 10, 21, 16, 0, tzinfo=timezone.utc))
    assert len(rows) == 1 and rows[0]["home_spread"] == -3.5 and rows[0]["total"] == 44.5 and rows[0]["sport"] == "nfl", rows     # the started game is skipped
    print("line snapshots ok")


def situation_check():
    from . import situation
    plays = [dict(week="1", yardline_100="3", down="1", rusher_player_id="A", receiver_player_id="", rush_touchdown="1", pass_touchdown="0"),
             dict(week="1", yardline_100="60", down="3", rusher_player_id="A", receiver_player_id="", rush_touchdown="0", pass_touchdown="0"),
             dict(week="1", yardline_100="15", down="3", rusher_player_id="", receiver_player_id="B", rush_touchdown="0", pass_touchdown="1"),
             dict(week="2", yardline_100="2", down="1", rusher_player_id="A", receiver_player_id="", rush_touchdown="1", pass_touchdown="0")]
    sh = situation.shares(plays, upto_week=2)                      # week 2 is excluded
    assert sh["A"]["car"] == 2 and sh["A"]["gl_car"] == 1 and sh["A"]["td3_car"] == 1 and sh["A"]["rush_td"] == 1, sh
    assert sh["B"]["rz_tgt"] == 1 and sh["B"]["td3_tgt"] == 1 and sh["B"]["rec_td"] == 1, sh
    f = situation.fracs(plays, 2)
    assert 0.0534 < f["A"][0] < 0.5 and 0.1355 < f["B"][1] < 1.0, f                  # shrunk toward the league, in the direction of his own history
    rows = [dict(position_group="WR", opponent_team="X", week=1, fantasy_points_ppr=20.0, rushing_yards=0, receiving_yards=100, passing_yards=0, rushing_tds=0, receiving_tds=1, passing_tds=0),
            dict(position_group="WR", opponent_team="Y", week=1, fantasy_points_ppr=10.0, rushing_yards=0, receiving_yards=50, passing_yards=0, rushing_tds=0, receiving_tds=0, passing_tds=0)]
    al, lg = situation.allowed(rows)
    assert al["X"]["WR"]["rank"] == 1 and al["Y"]["WR"]["rank"] == 2 and abs(lg["WR"]["pts"] - 15.0) < 1e-9 and abs(al["X"]["WR"]["vs"] - 1 / 3) < 1e-9, (al, lg)
    print("situation ok")


def td_check():
    from . import fetch_odds
    ev = dict(id="e1", commence_time="2026-10-25T17:00:00Z", home_team="Chicago Bears", away_team="New England Patriots")
    odds = dict(bookmakers=[
        dict(key="fanduel", markets=[dict(key="player_anytime_td", outcomes=[dict(name="Yes", description="Colston Loveland", price=190), dict(name="No", description="Colston Loveland", price=-250),
                                                                            dict(name="Yes", description="D'Andre Swift", price=-110)])]),
        dict(key="prizepicks", markets=[dict(key="player_anytime_td", outcomes=[dict(name="Yes", description="Colston Loveland", price=-119)])]),
        dict(key="draftkings", markets=[dict(key="player_anytime_td", outcomes=[dict(name="Colston Loveland", price=200)])])])
    rows = fetch_odds.parse_td(ev, odds, "2026-10-25T12:00:00")
    by = {(r["book"], r["player"]): r for r in rows}
    assert len(rows) == 3 and ("prizepicks", "Colston Loveland") not in by, rows                        # the DFS app is skipped
    assert by[("fanduel", "Colston Loveland")]["yes"] == 190 and by[("fanduel", "Colston Loveland")]["no"] == -250 and by[("fanduel", "D'Andre Swift")]["no"] is None, rows
    assert by[("draftkings", "Colston Loveland")]["yes"] == 200 and rows[0]["game"] == "NE @ CHI", rows       # a book that names the player as the outcome
    print("anytime td ok")


def usage_trend_check():
    from . import analysis
    wk = lambda w, tgt, car, snap: dict(week=w, tgt=tgt, car=car, snap=snap, tm_tgt=30.0, tm_car=25.0)
    P = {"a": dict(id="a", name="A", pos="WR", grp="WR", team="X", weeks=[wk(1, 3, 0, .6), wk(2, 3, 0, .6), wk(3, 3, 0, .6), wk(4, 9, 0, .9), wk(5, 9, 0, .9), wk(6, 9, 0, .9)]),
         "b": dict(id="b", name="B", pos="RB", grp="RB", team="X", weeks=[wk(1, 3, 15, .7)] * 3 + [wk(2, 2, 6, .4)] * 3),
         "c": dict(id="c", name="C", pos="QB", grp="QB", team="X", weeks=[wk(1, 0, 3, 1.0)] * 6)}
    out = {x["id"]: x for x in analysis.usage_trend(P, win=3)}
    assert "c" not in out, out                                                       # quarterbacks are not part of the view
    a = out["a"]
    assert a["flag"] == "RISING" and a["tgt_b"] == 10.0 and a["tgt_r"] == 30.0 and a["tgt_d"] == 20.0 and a["snap_d"] == 30.0, a   # 3 of 30 -> 9 of 30 targets, snaps 60% -> 90%
    assert out["b"]["flag"] == "FALLING" and out["b"]["opp_d"] < -5, out["b"]
    print("usage trend ok")


def espn_check():
    import datetime as dt
    from . import espn_inj as E
    since = dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc)
    ids = {("tee higgins", "CIN"): "h", ("jadarian price", "SEA"): "p", ("keon coleman", "BUF"): "k", ("a j brown", "NE"): "b", ("sam jones", "DAL"): "s", ("tyler shough", "NO"): "t"}
    row = lambda n, tm, st, d, c: dict(name=n, team=tm, status=st, date=d, comment=c)
    rows = [row("Tee Higgins", "CIN", "Out", "2026-12-06T16:37Z", "Higgins (hamstring) is inactive for Sunday's game against the Browns."),
            row("Jadarian Price", "SEA", "Injured Reserve", "2026-12-05T20:06Z", "Price sustained a torn ACL and will require season-ending surgery."),
            row("Keon Coleman", "BUF", "Out", "2026-12-07T01:29Z", "Coleman will be active for the team's Week 14 matchup."),            # contradictory row: not applied
            row("A.J. Brown", "NE", "Out", "2026-11-20T12:00Z", "inactive for Sunday's game"),                                                        # last week's inactive: before the window
            row("Sam Jones", "DAL", "Injured Reserve", "2026-12-06T12:00Z", "Jones is listed as questionable for Monday's game."),                     # IR status but the comment says questionable
            row("Tyler Shough", "NO", "Questionable", "2026-12-06T16:41Z", "inactive"),                                                                # Questionable never applied
            row("Sam Jones", "DAL", "Out", "2026-12-06T23:47Z", "Jones (ankle) has been ruled out for the remainder of Sunday's game."),                     # in-game exit
            row("Sam Jones", "NO", "Out", "2026-12-07T12:00Z", "Jones has been ruled out for next Sunday's game."),                                      # next week's news
            row("Nobody Known", "DAL", "Out", "2026-12-06T16:41Z", "inactive")]                                                                       # no matching player
    a = E.auto_statuses(rows, ids, since)
    assert set(a) == {"h", "p"} and a["h"][0] == "Out" and a["p"][0] == "IR", a
    assert E.norm("Harrison Wallace III") == "harrison wallace" and E.norm("A.J. Brown") == "aj brown" == E.norm("AJ Brown"), (E.norm("A.J. Brown"),)
    print("espn injuries ok")


def fair_ok(x):
    return x == -150


def stakes_checks():
    """Playoff stakes (display only): a fixture league where the answer is known, and the week-1 and final-week edge cases."""
    from . import stakes
    teams = sorted(stakes.DIV)
    rows = []
    for i, wk in enumerate(range(1, 18)):                       # every team plays one game per week against a fixed partner, nobody ties
        for j in range(0, 32, 2):
            a, h = teams[j], teams[j + 1]
            rows.append(dict(season="2026", game_type="REG", week=str(wk), away_team=a, home_team=h, away_score="10", home_score="20"))
    T = stakes.table(rows, 2026)
    assert all(v["left"] == 0 for v in T.values()), "17 games played means none left"
    assert all(v["status"] in ("bye", "div", "out", "in", "live") for v in T.values())
    assert T[teams[1]]["rec"] == "17-0" and T[teams[0]]["rec"] == "0-17", "records come from the scores"
    W = stakes.table(rows, 2026, before_week=1)                  # replaying week 1: nothing played, nothing can be claimed
    assert all(v["status"] == "live" and v["rec"] == "0-0" and v["left"] == 17 for v in W.values()), "before the season everyone is in the hunt"
    for c in ("AFC", "NFC"):
        assert sum(1 for t, v in T.items() if stakes.DIV[t][0] == c and v["status"] == "bye") <= 1, "one #1 seed per conference"
    print("stakes ok")


if __name__ == "__main__":
    main()
    line_snapshots_check()
    situation_check()
    td_check()
    usage_trend_check()
    espn_check()
