# Hoops Model

NBA player projections for fantasy and stat lines — the basketball sibling of the football model.
A static site (`site/`) fed by a small Python pipeline (`pipeline/`).

> **Football:** the NFL version of this site lives in [`football/`](football/README.md) and is published at `/football/` next to this one.
> All GitHub Pages deploys go through `scripts/stage_pages.sh`, which assembles both sites into one artifact.

## What's on the site

| Tab | What it does |
|---|---|
| Projections | Next slate's stat line for every player: minutes × adjusted per-minute rate. Shaded **Min OVR** recalculates instantly and is saved on your device. |
| Game (opening page) | Pick a game once: a collapsible team comparison (unit strength, scored and allowed, vs position) with a one-line unit summary, both teams' players with projections beside the posted lines, and every line for the game (books, PrizePicks, model edge and pick). Replaces the old Game Board; the Lines and Matchups tabs stay for the whole-slate and league-wide views. |
| Matchups | What each defence allows vs league, per stat. |
| Efficiency / Usage / Trends | Per-36 and shooting rates; share of team opportunity; rolling form vs season, floor/ceiling, HOT/COLD. |
| Lines | Projection vs a posted line → P(over) with the vig removed from the book price. |
| Scorecard | Projections are logged **before** tip-off and never rewritten, then scored against season-average and last-N baselines. |
| Config | Scoring preset (PrizePicks default / DraftKings / FanDuel / custom), median vs mean, edge threshold. |

## Run it

```bash
pip install -r pipeline/requirements.txt
python -m pipeline.fetch_espn --backfill   # real data -> data/raw/   (needs network access to ESPN)
python -m pipeline.backtest --write-spread # optional: tune/inspect, fit Lines spreads
python -m pipeline.build                   # -> site/data/*.json  (also logs the next slate)
python -m http.server -d site 8000
```

No network? Develop on a synthetic league (clearly bannered on the site):

```bash
python -m pipeline.sample_data && python -m pipeline.build --raw data/sample
```

### Dry-run on a preseason slate

```bash
python -m pipeline.fetch_espn                              # refreshes injuries, schedule and current rosters
python -m pipeline.preseason_test project --date 2026-10-08   # BEFORE tip-off
python -m pipeline.preseason_test score   --date 2026-10-08   # after the games are final
```
Stars play far fewer minutes in preseason, so learn by how much from last year's preseason box scores (one-off, a few minutes),
then `project` applies it by tier (T1 = 30+ mpg, T2 = 22-30, T3 = the rest) instead of the usual 240-minute rescale:
```bash
python -m pipeline.preseason_minutes                        # writes data/raw/preseason_minutes.json
python -m pipeline.preseason_test project --date 2026-10-08 --game-no 1   # or --mult T1=0.55,T2=0.8,T3=1.05
```
Preseason minutes look nothing like the regular season, so `score` grades the per-minute rates and matchup
adjustments at the minutes each player actually played, and reports minutes separately. It never touches the real accuracy log.

To show preseason-adjusted projections on the site itself (it switches back to normal on its own once the next slate is on or after `CUR_START`):
```bash
python -m pipeline.preseason_minutes && python -m pipeline.fetch_espn --preseason && python -m pipeline.build
```
The site then carries a PRESEASON banner, and nothing is logged to the Scorecard.

Preseason minutes are modelled as a straight line, `a + b x usual minutes`, fitted on last preseason plus this one so far (this year's games weighted x4 because preseason rest differs year to year), and re-fitted offline on every build. On the 2026 preseason (781 player-games, learned on 2025) it cut minutes error from 6.7 (the old per-tier ratios, whose bench factor of x1.39 was inflated by deep-bench players with tiny baselines) to 4.5, and to about 3.8 once this year's games feed in.

### Live lines, consensus and PrizePicks

The **Lines** tab shows every posted player prop with the sportsbook consensus (median line, vig removed, fair odds), the PrizePicks line
beside it, and the model's edge against each. Data comes from [The Odds API](https://the-odds-api.com): its `us_dfs` region
carries `prizepicks` (the only DFS book we request). DFS prices are nominal, so PrizePicks edge is measured against your own break-even (Config; a
k-pick entry paying M× needs M^(-1/k) per leg).

1. Get a key at the-odds-api.com (the free tier is 500 credits/month; a full slate of 5 markets costs roughly 5 credits per game per pull
   with one bookmaker group, so plan on a paid tier for daily use - check their pricing page).
2. GitHub: Settings → Secrets and variables → Actions → **New repository secret** `ODDS_API_KEY`. Never commit the key.
3. Actions → **Refresh odds** → Run workflow. It has no cron of its own (GitHub's scheduler delivered only about one tick every 2-3 hours, which missed the pre-tip window). Instead, two scheduled tasks start it by hand each day: 7:03 am ET, and 2 hours before the day's first tip (the morning task looks the tip up on ESPN's scoreboard and schedules the second one); each pulls the odds and then runs the data refresh. `pipeline/gate.py` is kept for `first_tip`, which the pregame log uses. Locally:
   `ODDS_API_KEY=... python -m pipeline.fetch_odds && python -m pipeline.lines`.

Markets and books are in `pipeline/config.py` (`ODDS_MARKETS`, `ODDS_BOOKS`). Edges above 15 points get a warning marker: they usually mean the
model has the player's minutes or role wrong (injury news), not a bargain. Players with 0 projected minutes show OUT instead of a pick.

### Team Tiers

`pipeline/tiers.py` builds offensive / defensive rating, pace and net rating per team from box scores (display only; it does not feed projections). The tab shows split-half reliability (odd vs even game days) for each measure so you can see how much of a number is signal. The Matchups tab also has a display-only "vs position" table (guards / forwards / centers); tested as a projection input it added nothing (re-tested Nov 17 on three seasons: error changed by 0.3% or less, betas flipped between halves), so projections do not use it. Cells with split-half reliability under 0.3 are greyed and the tab flags the small sample (games played per team).

### Shots

`pipeline/fetch_shots.py` pulls every field-goal attempt's location (x/y in feet, shooter, made, 2/3, type) from ESPN's play-by-play into `data/raw/shots.csv.gz`, incrementally (the daily refresh runs it). `pipeline/shots.py` groups them into rim / paint / mid-range / corner three / above-break three; the Shots tab shows a shot chart (a defence's allowed-shot map drawn under a shooter's shots), team shot defense by zone and player shot profiles. There is no defender distance in the feed, so shot quality is location and type only. Display only: tested as projection inputs and neither idea survived (see Methodology).

**Lineup stints (collected, not used yet).** The same fetch saves who started each game and every substitution as stints in `data/raw/stints.csv.gz` (event, date, team, pid, start/end in elapsed game seconds, starter; an empty-pid row marks a game that could not be parsed). Rebuilt minutes match the box score to within a minute for every player in 22 of 24 sampled games. Older games are filled 350 per run, newest first, so the history builds over the first few refreshes.

**Earmarked for mid-season (not started):**
1. *Starter-rate feature.* Test "started N of his last M games" (from the stints/box score starter flag) as a signal for role and minutes, measured the same way as the other adjustments (share that arrives, both halves, out of sample). It should help rookies, returners and role players.
2. *PrizePicks Fantasy Score lines (do this one first).* The odds probe (Oct 22) shows PrizePicks carries `player_fantasy_points` (plus `_alternate`), and our default scoring is PrizePicks' own, so the model's FP is directly comparable and is our best-measured stat (about 4-7% better than a season average). PrizePicks-only (Underdog lists it too); no sportsbook consensus exists. Costs one more credit per game per pull. Needs: add the market to `ODDS_MARKETS` (stat key `fp`), `lines.py` support for a market with no consensus, FP spread already fitted.
3. *Free throws and field goals.* PrizePicks lists `player_frees_made`, `player_frees_attempts`, `player_field_goals`, `player_field_goals_attempted` (and alternates); no sportsbook carries free throws. Tested Oct 22 on 2025-26: the model's edge over a season average is about +0.2% (FTM) and +0.4% (FTA), and FTM is lumpy (40% of games at zero), so it needs a count distribution (negative binomial) for P(win) rather than the normal approximation; that also helps threes, steals and blocks. Look for a fouling-matchup signal (opponent FTA allowed, pace) before expecting an edge.
4. *Game simulator.* Once the model is calibrated on real regular-season data: first a resampling simulator (minutes and per-minute stats drawn from each player's own games, tied together by a game-script factor) to get joint probabilities for entries and skewed tails; a possession-level simulator only if the first shows the correlations matter.

**Credit budget (Odds API, 20,000 a month).** A pull costs (markets x bookmaker groups) credits per game; our ten books count as one group, so 8 markets is about 8 credits per game per pull. A game is pulled by each scheduled run that falls inside the 18-hour window and before tip-off, which is now 2 times (7 am ET and 2 hours before the first tip). With 9 markets and an average day of about 7 games that is roughly 125 credits a day, about 3,800 a month; a 15-game day is about 270. Every pull appends a row to `data/log/odds_credits.csv` (games, calls, credits before and after, credits per game), so the real cost can be checked in the first week and the schedule or horizon tightened if it runs high. If the API rejects a market name, that market is skipped and the rest still load. Optional extras (steals, blocks, turnovers) are commented in `ODDS_MARKETS` at about +1 credit per game each.

### Results (projected vs actual)

Each morning's projections are frozen in `data/log/accuracy_log.csv` before tip-off, and each odds pull keeps the **last pregame**
consensus and PrizePicks line per game day, player and stat in `data/log/lines_log.csv` (overwritten while a game hasn't started,
never touched after tip-off). Once box scores are in, `pipeline/results.py` joins the three and writes `site/data/results/index.json`
(one summary row per day) and `results/<date>.json` (every player, loaded on demand). The **Results** tab shows projected → actual for
minutes, fantasy points, the main stats and the combos, with the pregame lines beside them and hit rates for the model's side against
the consensus and PrizePicks lines (picks = at least 4 points of disagreement; PrizePicks picks clear a 54.4% per-leg break-even; both in
`config.py`). A result equal to the line is a push and is excluded. Preseason slates go to a separate `data/log/rehearsal_log.csv` and show up under "Preseason rehearsal" on the Results tab (a dry run of the same pipeline; never mixed into the real record, no lines). A game with no odds pull before tip
has no line to grade against.

### Live games

The **Live** tab polls ESPN's scoreboard from your browser every 30 s (no credits, no workflow needed): scores, clock, and for games in
progress every player's box line (any player with history, via `players.json`, not just today's slate) as *now → projected final* (model per-minute rate × minutes still expected) with the posted line in
brackets. Blowouts and foul trouble aren't modelled. On the Lines tab, a game that has tipped off keeps its last pregame lines for
`ODDS_KEEP_STARTED_HOURS` and is marked LIVE with no pick: books pull props at tip and the model's pregame probability no longer applies.

### Data sources

| Source | Command | Notes |
|---|---|---|
| ESPN public JSON (default) | `python -m pipeline.fetch_espn` | Box scores, schedule and injuries; works from CI. One request per game. |
| `nba_api` (official stats.nba.com) | `python -m pipeline.fetch_nba_api` | Whole season in one call; best stats quality. Often blocked from cloud IPs, so run it locally and commit `data/raw`. Injuries still come from ESPN, matched by name. |

Pick one per `games.csv`: the two use different player ids, and `fetch_nba_api` refuses to run over an ESPN file. In CI, set the repository variable `DATA_SOURCE` to `nba_api` to switch.

### Automatic daily refresh

`.github/workflows/refresh.yml` is started by the odds workflow twice a day (7 am ET, which grades the night before, and 2 hours before the first tip, which also freezes the day's pregame log: the log is written only in the window from 2 hours before the first tip until the tip, so it holds the latest injury news and nothing after tip-off) or by hand: fetch → learn preseason minutes (once) → fit spreads →
build (logging the next regular-season slate) → commit the data → deploy the site. GitHub only runs scheduled workflows from the
**default branch**, so merge this branch to `main` first, then in the repo go to Settings → Pages → Source: **GitHub Actions**, and
run it once from the Actions tab (Run workflow) to check it. No secrets needed. Preseason games are included automatically until `CUR_START`.

Prefer your own machine? `scripts/morning.sh` does the same refresh locally; add it to `crontab -e` (the Mac must be awake).

## Status — read this

- **The fetcher has not been run against live ESPN.** The dev sandbox blocks the host, so
  `pipeline/fetch_espn.py` was written from the API's known shape and fails loudly if a stat key is
  missing. Run `python -m pipeline.fetch_espn --selftest` first and eyeball the box score it prints.
- **Damping shares and calibration are measured** (`python -m pipeline.measure`, one season of data: re-measure with a second); other knobs, e.g. `MEAN_FACTOR`,
  shrinkage strengths. On the synthetic league the model ties the season-average baseline, which is
  all that league can show. Run the backtest on real data before trusting any edge, and use the
  Scorecard to keep it honest.
- Not modelled: opposing-offence strength inside the defence rating, pace as a separate term,
  double-double bonuses, blowout risk, redistributing minutes in the browser when you override a teammate.
- Season constants (`SEASON`, `CUR_START`, …) in `config.py` need updating each year.

### Frozen pick rules (research, v1)
`pipeline/picks.py` freezes three rules and grades them forward: **R1** Unders with no rotation player out for the team, model P(win) >= 65% and projected minutes >= 20 (in sample 68% over 335 legs); **R2** Overs with exactly one rotation player out, P(win) >= 60% (58% over 572); **R3** (tracked only) the side a PrizePicks line 1.0+ off the sportsbook consensus points to (56% over 725). The cuts were found post hoc on the first 14,717 graded legs, so they are not shown on the site; each refresh appends to `data/log/picks_log.csv` (first and last sighting of every qualifying leg, so closing-line value can be measured), and `picks_summary.json` reports hit rate by leg and by player-day (legs on one player the same day are one bet) with 90% ranges. `python -m pipeline.picks --backtest` reproduces the in-sample table. The **Picks** tab (`site/data/picks.json`, written by `--site`) shows the forward record per rule (hit rate with 90% range, by leg and by player-day, mean closing-line value, next to the in-sample number), the open legs per rule with their current injury status, and the last graded days. A "skip if the market disagrees" filter and a skew-aware probability were tested and not adopted.

### Line moves around absences (research)

`python -m pipeline.line_moves` (run by the refresh workflow, soft-fail) writes `data/log/line_moves.csv`: one row per slate day, player and stat for every line on the board, with the first and last
pre-tip sighting (PrizePicks, consensus and Underdog line, the model's projection and minutes, and the team's rotation players out each time). `--report` compares lines on teams that gained an
absence between the two sightings with the rest, and checks whether the move was enough (actual minus first line vs minus last line). Nothing here feeds the model or the pick rules. The window is
about 10 hours (morning odds pull to pre-tip), so lines first seen with an absence already priced in show no move.

### Team comparison on the Matchups tab

`pipeline/team_stats.py` (called from `pipeline.build`, writes `site/data/team_stats.json`) rolls the player box scores up to team-per-game stats and what each team **allowed** (the other side's totals in the
same games), for the season and the last 10 / 5 games, with league ranks. 3-point attempts come from the shot log; offensive vs defensive rebounds and fouls are not in the feed. Display only: nothing
here feeds the projections.

The Team comparison also shows **Allowed by position**: each defence's per-minute stats allowed to guards, forwards and centers (from the existing vs-position table), with ranks and a grey flag where the split-half reliability is under 0.2. Display only.

### Unit strength and player consistency tags (display only)

* **Unit strength** (Matchups > Team comparison): fantasy points per 48 minutes produced by each team's guards, forwards and centers, ranked in thirds across the league (units seen for few minutes are pulled toward the league average first). Built in `pipeline/team_stats.py`.
* **Consistency tag** (Game, Projections and Trends): `pipeline/consistency.py` writes `site/data/consistency.json`. Over a player's last 20 games of 12+ minutes (8 needed), the spread of fantasy points (and points, rebounds, assists) is compared with players at a similar level: Steady / Average / Volatile = bottom / middle / top third. Volatile players are tagged Spiky, Dud-prone or Boom/bust from the share of games at 1.3x or 0.7x his own median. The bars are his last 10 games. A first look (Nov 21): the spread repeats only modestly (odd vs even games r 0.49, earlier vs later r 0.36 on 471 players), and out of sample, volatile players' misses against our projection were larger relative to the projection (about 40% vs 32% for Steady) but not larger in fantasy points. It describes recent games; it is not a forecast.

### Projected starters (Game page)

`pipeline/lineups.py` writes `site/data/lineups.json`: for each team, the players with the most starts in its last 10 games (ties by minutes), from the starter flags in `data/raw/stints.csv.gz`. There is no public pregame lineup
feed, so this is inferred, like the college side of the football site, not announced. The Game page shows a "Projected starters" strip above each team's player table (start counts as `9/10`, a ★ beside the name in the table,
an amber chip for a Day-To-Day starter) and walks the list skipping anyone the injury report lists Out, so the next man up takes the spot; regular starters who are out are named. Backtest on 2,678 team-games: with the
absences known beforehand it names 4.3 of the 5 starters on average (4 or 5 right 90% of the time, exactly right 46%); without that knowledge 3.8 of 5. Coaches' changes are the usual miss. Display only; it does not feed the projections.


`pipeline/pp_refresh.py` (a step in `odds.yml`, after the Odds API pull and before `pipeline.lines`) refreshes the **PrizePicks lines** from PrizePicks' own board at `partner-api.prizepicks.com/projections` (NBA, no key, no Odds API credits;
undocumented, so it may change or block). For every game that has not tipped it replaces the PrizePicks line the Odds API had with the board's current STANDARD line (goblin and demon alternates skipped) and adds standard lines the Odds API
did not have; sportsbook rows, started games and prices (placeholder -137) are untouched. The board lists pre-game lines only: a game's lines disappear at tip, so nothing is live. On one slate 94 of 712 lines had moved since the Odds API pull.
Run the workflow with the `pp_only` box ticked for a free PrizePicks-only refresh at any time (for example 20 minutes before a tip). If the board is unavailable the step prints one line and leaves `odds.csv` as it was.


**Persistent player misses (shadow correction + pick-time guard).** `pipeline/player_bias.py` shows that some players are projected wrong the same way game after game (Rui Hachimura, rebounds + assists: projected 5.1, actual 8.4 over 17 games, widening). A walk-forward test found a player's miss carries over to his next game (correlation 0.24 for minutes, 0.07-0.18 for the stats). Two research-only uses, neither feeds the projections: (1) `pipeline/shadow.py` logs a **shadow minutes correction** (his shrunk mean minutes miss, K = 10, 5+ games, clipped to 4 minutes, stat projections scaled by the minutes ratio) to `data/log/shadow_log.csv` before tip-off; `--backtest` replays it (minutes error -2.2%, fantasy points -0.5%, both halves agree) and `--report` is the forward record. It is promoted to the live model only if the forward record agrees. (2) The **pick-time guard**: each logged leg gets `last_bias` = `conflict` when its side runs against a strong flag (|z| >= 3, both halves the same sign), `agree` when it runs with one; shown as a warning mark on the Picks tab and split out in `picks_summary.json` (`by_bias`). It is an annotation, not a filter: on the first 13 graded days it did not separate cleanly (R1 conflicts 35% vs 41% unflagged, R2 no difference), so it is tracked, not applied. Per-stat corrections (rebounds, assists, points) are on the watch list: persistence is weak (rebounds 0.07).

**Gained-absence overs (tracked, not a rule).** `python -m pipeline.line_moves --gain` writes `data/log/absence_over.json`: when a team gains a rotation absence between a line's first and last pre-tip sighting, the PrizePicks line has under-adjusted (it moved +0.43 on average while results ran +1.5 above it; the model's projection moved +1.0), and the over won 60.0% across 422 legs at the PrizePicks line, 58.2% across 545 legs counting consensus lines too (Nov 20 - Dec 1; only 17 team-days, 90% range 54.5-62.1%, and 73% early vs 56% late, so it may be decaying). The model's own side adds nothing beyond "take the over" here (52% vs 60%). Slate days from 2026-12-03 are the forward test, graded by team-day. The Picks tab marks legs that gained an absence with an up-arrow.

**Two under ideas (tracked, not rules).** `python -m pipeline.line_moves --ideas` writes `data/log/under_ideas.json`, graded by team-day, in-sample before 2026-12-03 and forward from then. **B2B_STARTER_UNDER**: a starter (projected 30+ minutes) on the second night of a back-to-back, Under at the last PrizePicks line (in sample 56.8%, 1,154 legs, 92 team-days; 60% in the first half of the dates and 53% in the second). **LINE_UP_UNDER**: a line that moved up between its first and last pre-tip sighting with no new absence on the team, Under at the last PrizePicks line (in sample 55.6%, 550 legs, 124 team-days, 11 days; 58% when the team already had 1+ rotation players out, 51% with none; 61% then 53% by halves). Not tested and found flat on the same legs: game total, spread / blowout risk, opponent defence, head-to-head history, and rest days in general.
