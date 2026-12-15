"""Model knobs, ported 1:1 from the Config tab of the Google-Sheets football model (FootballModel.gs).

Every number here was measured on the sheet's 2022-2025 backtests (the reasons are in the docstrings of the
original and summarised on the site's Methodology tab). Change a knob, then run `python -m football.pipeline.backtest`
to see whether the error actually moved. The scoring weights are NOT here: they only change how stats are valued, so
they live in the browser (Config tab) and the pipeline ships the stat lines, not the points.
"""
import datetime as dt
from zoneinfo import ZoneInfo

def _season():
    """The NFL season being shown (the year it kicks off). pipeline.fetch writes data/raw/season.txt after checking which season nflverse has
    published stats for, so the site rolls over by itself in September and stays on last season through the off-season. Before the first
    fetch, fall back to the calendar: the season runs September-February."""
    import os
    try:
        return int(open(os.path.join("data", "raw", "season.txt")).read().strip())
    except (OSError, ValueError):
        t = dt.date.today()
        return t.year if t.month >= 3 else t.year - 1


SEASON = _season()
SEASON_TYPE = "REG"
PROJECT_WEEK = "auto"              # "auto" = first week that still has an unplayed game

# --- data volume ---------------------------------------------------------------
ROLLING_WINDOW = 3                 # games in the Trends window and the volume blend
MIN_ATTEMPTS = 25                  # Efficiency rows: season-cumulative minimums
MIN_CARRIES = 10
MIN_TARGETS = 8

# --- model ---------------------------------------------------------------------
DEF_ADJ_CAP = 0.15                 # a matchup moves a projection at most 15%
CATCH_CAP_FRACTION = 0.5           # catch rate varies less between defences than yards do
RECENT_WEIGHT = 0.20               # recency weight for carries and targets
RECENT_WEIGHT_ATT = 0.80           # ... and for pass attempts (tracks the current starter)
PRIOR_CARRIES = 40
PRIOR_TARGETS = 25
PRIOR_ATTEMPTS = 40
PRIOR_FUMBLES = 150
PRIOR_SACKS = 250
PRIOR_TWOPT = 200
SACK_DEF_STRENGTH = 0.25
K_DEF_RUSH = 60
K_DEF_CATCH = 80
K_DEF_YPR = 80
K_DEF_PASS = 80
K_DEF_POS = 40
K_DEF_POS_WR = 40
K_DEF_POS_TE = 100000              # effectively off: vs-TE splits carried no information (split-half r = -0.03)
K_DEF_POS_RB = 40
K_TEAM_VOL = 3
TEAM_SCALE_CAP = 0.20
DEF_STRENGTH_RUSH = 0.34           # share of each measured matchup actually applied (regressed on 2024-25 results)
DEF_STRENGTH_YPR = 0.15
DEF_STRENGTH_CATCH = 0.39
DEF_STRENGTH_PASS = 0.47
DEF_STRENGTH_COMP = 0.66
TEAM_TD_WEIGHT = 0.75
K_TEAM_TD = 150
EXPL_RUSH_WEIGHT = 0.0             # off: a steadier rating did not make a better projection
EXPL_RUSH_SCALE = 0.64
CAL_PASS_SLOPE = 0.68              # QB projections come out too spread out; pull toward the slate mean
CAL_COMP_SLOPE = 0.68
LAMBDA_RUSH_TD = 0.60              # share of the yardage matchup that carries into touchdown rate
LAMBDA_REC_TD = 0.77
LAMBDA_PASS_TD = 0.78
CONCENTRATE_ATTEMPTS = 0
CONCENTRATE_CARRIES = 0
CONCENTRATE_TARGETS = 0
PLAY_WINDOW = 6
PLAY_PRIOR = 0.25
OUT_RB = True                     # a running back the injury report lists OUT is removed from the pool and his carries go to the next men up (backtest 2024-26: teammates' carries MAE 5.13 -> 4.24, rushing yards MAE 23.7 -> 20.7)
OUT_WR = True                     # same for a wide receiver listed OUT: removed from the pool, targets re-spread (backtest 2024-26, 991 teammates: WR targets MAE 2.52 -> 2.41, 2+ WRs out 2.10 -> 1.96)
OUT_TGT_CAP = 0.5                 # how far a team's target rescale may rise when a receiver is out (0.2, 0.5 and 1.0 tested: 0.5 and 1.0 identical)
SIT_TD_W = 0.5                    # weight of the situational touchdown estimate (goal-line carries, red-zone targets) against the model's own; backtest 2023-25: log-loss 0.5433 -> ~0.536 (rush), 0.4968 -> ~0.484 (rec)
SIT_K_CAR = 40.0                  # carries of shrinkage for a player's goal-line share (toward the league's)
SIT_K_TGT = 30.0                  # targets of shrinkage for a player's red-zone share
SIT_R_GL, SIT_R_OP, SIT_F_GL = 0.3887, 0.0136, 0.0534      # league 2022-25: touchdown rate on carries inside the 5, on other carries, and the share of carries inside the 5
SIT_R_RZ, SIT_R_RO, SIT_F_RZ = 0.2366, 0.0155, 0.1355      # same for targets inside the 20
PASS_YPA_ADJ = 1.06               # yards per attempt x this (with CONCENTRATE_ATTEMPTS = 0 the attempts are no longer inflated ~15%, which had been masking low per-attempt yardage; 1.00 / 1.06 / 1.10 / 1.14 tested)
COMP_ADJ = 1.03                   # completion rate x this (same reason; 1.00 / 1.03 / 1.05 / 1.08 tested)
RET_MISSED = 2                    # a depth-chart starter who has missed this many of his team's games this season, or left a game early in the last RET_WEEKS weeks, is a "returning star": his usage history understates his role, so no lean is flagged (like thin and role-shift players)
RET_WEEKS = 3
CFB_NOLINE_OUT = True              # college: a player projected for 10+ opportunities with no prop line on a team the books are pricing is treated as out in the team's carry / reception pool (live from week 9; recheck after week 10)
NFL_NOLINE_OUT = True             # NFL: a player projected for NFL_NOLINE_PTS+ points with no prop line on a team the books are pricing is treated as out (README 2026-12-04): 1 of 87 played if he also missed his team's last 2 games, 11 of 123 otherwise, against 91% of the priced
NFL_NOLINE_PTS = 6.0
NFL_NOLINE_TEAM_MIN = 6           # the team needs this many priced players AND a priced quarterback (props are posted in stages; an early, partial board must not flag healthy starters; final boards had 5-8)
NFL_NOLINE_HOURS = 40             # only games kicking off within this many hours (the last day and a half, when the props are complete)
PFF_SHOW_DEFENDERS = False         # publish the likely covering defenders (name, position, PFF coverage rank) with the matchup strength; off until PFF's terms on redistributing player-level data are confirmed
OUT_QB = True                     # a quarterback listed OUT is removed from the pool (his attempts and carries go to the next man up)
QB_PART = True                    # a backup quarterback's attempts and carries are weighted by how often he has played relative to the team's main passer (the 20% team-scale cap cannot shrink him)
THIN_QB_ON = True                 # a depth-chart QB1 (or a hand-named Starter) with a thin career history throws the team's usual attempts and runs like a typical quarterback, not on his own tiny history
THIN_QB_ATT = 60                  # career attempts (in the data window) below which a QB1 counts as thin-history
THIN_QB_ATT_FRAC = 0.97          # his attempts as a fraction of the team's base attempts (97% is the Starter override's; thin-history starters threw about 90% of that)
THIN_QB_YPA = 0.80                # multiplier on his yards per attempt (thin-history starters averaged 6.4 against a league 7.0+)
THIN_QB_CAR = 3.2                 # his carries a game when thin (thin-history QBs who threw 10+ passes averaged 3.24 in 2023-26)
QB_BACKUP_W = 0.1                 # with a healthy depth-chart QB1, a backup's attempts/carries are at most this fraction of his own history
OUT_CAP = 1.0                     # how far (as a fraction) a team's carry rescale may rise when a back is out; 1.0 = up to double (3.0 and 6.0 tested, no difference)
RB_RISER = False                   # a back whose last-2-games carry share is RB_RISER_SWING+ above his earlier games projects on the last 2 games at weight RB_RISER_W (pipeline/backfield_swap.py, README 2026-12-04)
RB_RISER_SWING = 0.20
RB_RISER_W = 0.5
MEAN_FACTOR = 1.17                 # Proj Pts is a MEDIAN; x this gives the mean (scoring is right-skewed)

# Every setting that changes a projection. If one of these moves, rows logged before and after are not the same model's work and must not
# be averaged together as if they were: the scorecard hashes exactly these (and the scoring used to grade) into the settings stamp.
MODEL_KEYS = [
    "ROLLING_WINDOW", "DEF_ADJ_CAP", "CATCH_CAP_FRACTION", "RECENT_WEIGHT", "RECENT_WEIGHT_ATT", "PRIOR_CARRIES", "PRIOR_TARGETS", "PRIOR_ATTEMPTS",
    "PRIOR_FUMBLES", "PRIOR_SACKS", "PRIOR_TWOPT", "SACK_DEF_STRENGTH", "K_DEF_RUSH", "K_DEF_CATCH", "K_DEF_YPR", "K_DEF_PASS", "K_DEF_POS",
    "K_DEF_POS_WR", "K_DEF_POS_TE", "K_DEF_POS_RB", "K_TEAM_VOL", "TEAM_SCALE_CAP", "DEF_STRENGTH_RUSH", "DEF_STRENGTH_YPR", "DEF_STRENGTH_CATCH",
    "DEF_STRENGTH_PASS", "DEF_STRENGTH_COMP", "TEAM_TD_WEIGHT", "K_TEAM_TD", "EXPL_RUSH_WEIGHT", "EXPL_RUSH_SCALE", "CAL_PASS_SLOPE", "CAL_COMP_SLOPE",
    "LAMBDA_RUSH_TD", "LAMBDA_REC_TD", "LAMBDA_PASS_TD", "CONCENTRATE_ATTEMPTS", "CONCENTRATE_CARRIES", "CONCENTRATE_TARGETS", "PLAY_WINDOW",
    "PLAY_PRIOR", "OUT_RB", "PASS_YPA_ADJ", "COMP_ADJ", "SIT_TD_W", "SIT_K_CAR", "SIT_K_TGT", "OUT_QB", "QB_PART", "QB_BACKUP_W", "THIN_QB_ON", "THIN_QB_ATT", "THIN_QB_CAR", "THIN_QB_ATT_FRAC", "THIN_QB_YPA", "OUT_CAP", "OUT_WR", "OUT_TGT_CAP", "LG_PASS_TD", "LG_INT", "LG_YPA", "WEATHER_ON", "WX_WIND_THRESHOLD", "WX_WIND_SLOPE", "WX_WIND_FLOOR", "WX_REC_DAMP", "WX_RUSH_SLOPE",
    "DEFAULT_SCORING",
]

# league fallbacks used before a sample exists
LG_PASS_TD = 0.045
LG_INT = 0.025
LG_YPA = 7.0

# --- weather (wind only: temperature and rain were tested and dropped) ------------
WEATHER_ON = True
WX_WIND_THRESHOLD = 13
WX_WIND_SLOPE = 0.022
WX_WIND_FLOOR = 0.70
WX_REC_DAMP = 0.5
WX_RUSH_SLOPE = 0.0

# --- scorecard / backtest ----------------------------------------------------------
SCORECARD_MIN_PTS = 4
BACKTEST_FROM_WEEK = 5
BACKTEST_MIN_PTS = 4
EDGE_MIN = 0.04

# --- default scoring (full PPR). The site lets you switch preset; the pipeline only needs it for backtests. ---
DEFAULT_SCORING = {"passYd": 0.04, "passTd": 4, "intr": -1, "rushYd": 0.1, "rushTd": 6,
                   "recYd": 0.1, "recTd": 6, "rec": 1, "fum": -1, "two": 2}

# stadium_id -> (lat, lon). Keyed on the id, not the name, because stadiums get renamed while the id holds.
STADIUMS = {
    "ATL97": (33.7555, -84.4009), "BAL00": (39.2780, -76.6227), "BOS00": (42.0909, -71.2643), "BUF00": (42.7738, -78.7870),
    "CAR00": (35.2258, -80.8528), "CHI98": (41.8623, -87.6167), "CIN00": (39.0955, -84.5161), "CLE00": (41.5061, -81.6995),
    "DAL00": (32.7473, -97.0945), "DEN00": (39.7439, -105.0201), "DET00": (42.3400, -83.0456), "GNB00": (44.5013, -88.0622),
    "HOU00": (29.6847, -95.4107), "IND00": (39.7601, -86.1639), "JAX00": (30.3239, -81.6373), "KAN00": (39.0490, -94.4839),
    "LAX01": (33.9535, -118.3392), "MIA00": (25.9580, -80.2389), "MIN01": (44.9736, -93.2578), "NAS00": (36.1665, -86.7713),
    "NOR00": (29.9511, -90.0812), "NYC01": (40.8135, -74.0745), "PHI00": (39.9008, -75.1675), "PHO00": (33.5276, -112.2626),
    "PIT00": (40.4468, -80.0158), "SEA00": (47.5952, -122.3316), "SFO01": (37.4033, -121.9694), "TAM00": (27.9759, -82.5033),
    "VEG00": (36.0909, -115.1833), "WAS00": (38.9077, -76.8645),
    # neutral sites
    "LON00": (51.5560, -0.2796), "LON02": (51.6043, -0.0665), "BRL00": (52.5147, 13.2395), "FRA00": (50.0686, 8.6455),
    "MUN01": (48.2188, 11.6247), "MAD01": (40.4531, -3.6883), "PAR00": (48.9245, 2.3601), "MEX00": (19.3029, -99.1505),
    "RIO00": (-22.9121, -43.2302), "MEL00": (-37.8200, 144.9834),
}
# nflverse sometimes reuses a home stadium_id for an international game. The stadium NAME is then the truth.
STADIUM_BY_NAME = {
    "Tottenham Hotspur Stadium": "LON02", "Wembley Stadium": "LON00", "Deutsche Bank Park": "FRA00",
    "Allianz Arena": "MUN01", "Olympiastadion": "BRL00", "Santiago Bernabeu Stadium": "MAD01",
    "Estadio Santiago Bernabeu": "MAD01", "Stade de France": "PAR00", "Estadio Azteca": "MEX00",
    "Estadio Banorte": "MEX00", "Maracana": "RIO00", "Arena Corinthians": "RIO00",
    "Melbourne Cricket Ground": "MEL00",
}
OPEN_METEO = "https://api.open-meteo.com/v1/forecast"

NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download"

# Columns kept from the 150-column nflverse weekly file.
NFL_COLS = [
    "player_id", "player_display_name", "position", "position_group", "season", "week", "season_type", "team", "opponent_team",
    "completions", "attempts", "passing_yards", "passing_tds", "passing_interceptions", "sacks_suffered", "sack_yards_lost",
    "passing_air_yards", "passing_yards_after_catch", "passing_first_downs", "passing_epa", "passing_cpoe",
    "carries", "rushing_yards", "rushing_tds", "rushing_first_downs", "rushing_10", "rushing_epa",
    "receptions", "targets", "receiving_yards", "receiving_tds", "receiving_air_yards", "receiving_yards_after_catch",
    "receiving_first_downs", "receiving_epa", "racr", "target_share", "air_yards_share", "wopr",
    "rushing_fumbles_lost", "receiving_fumbles_lost", "sack_fumbles_lost",
    "rushing_2pt_conversions", "receiving_2pt_conversions", "passing_2pt_conversions",
    "fantasy_points", "fantasy_points_ppr",
    "fg_made", "fg_att", "fg_missed", "fg_long", "pat_made", "pat_att",       # kickers
]

ET = ZoneInfo("America/New_York")


def kickoff(day, time):
    """nflverse gives the date and the Eastern clock time separately; return an aware datetime or None."""
    try:
        h, m = str(time)[:5].split(":")
        y, mo, d = str(day).split("-")
        return dt.datetime(int(y), int(mo), int(d), int(h), int(m), tzinfo=ET)
    except Exception:
        return None

# --- live lines (The Odds API) -------------------------------------------------------------------------------------
# Needs the ODDS_API_KEY environment variable (a GitHub Actions secret in CI). Never put the key in this file.
ODDS_SPORT = "americanfootball_nfl"
ODDS_SPORT_CFB = "americanfootball_ncaaf"      # college: game spread and total only (player props are thin)
# Specific bookmakers rather than regions: The Odds API bills every 10 bookmakers as one "region", so up to 10 books here costs
# (markets x 1) credits per game. Verify against their usage page before relying on that.
ODDS_BOOKS = ["draftkings", "fanduel", "betmgm", "williamhill_us", "betrivers", "espnbet", "fanatics", "prizepicks", "underdog", "pick6"]
DFS_BOOKS = ["prizepicks", "underdog", "pick6", "dabble_us_dfs"]      # nominal-price books: shown beside, never in the consensus
# Odds API market key -> (stat key, label, sigma intercept, sigma slope, law). Sigma is fitted as a + b x projection on 2024-25
# because a 60-yard receiving projection and a 300-yard passing one do not scatter alike; passing and completions carry a NEGATIVE
# slope, which is real rather than a sign error (a quarterback projected for 150 yards is usually in an unsettled situation).
# Sacks is the one count market, and Poisson beat a normal there (error 2.36 points against 4.10 at the half-point lines books post).
ODDS_MARKETS = {
    "player_pass_yds": ("passY", "Pass Yds", 141.57, -0.281, "normal"),
    "player_rush_yds": ("rushY", "Rush Yds", 14.68, 0.369, "normal"),
    "player_reception_yds": ("recY", "Rec Yds", 13.50, 0.438, "normal"),
    "player_receptions": ("rec", "Receptions", 1.25, 0.286, "normal"),
    "player_pass_completions": ("comp", "Completions", 13.44, -0.341, "normal"),
    "player_sacks": ("sacks", "Sacks", 0.997, 0.308, "poisson"),
}
# College player props: the same book list, only the four yardage/reception markets (completions are not posted for college). A pull costs
# (markets x 1 bookmaker group) credits per game, about 4, so a 45-game Saturday is roughly 180 per pull. Props appear late for college, so the
# window is short and a game is not pulled again within CFB_PROPS_MIN_HOURS.
# Volume markets PrizePicks posts and the Odds API does not (no sportsbook price, so no consensus): targets, carries, pass attempts. NOT in ODDS_MARKETS on purpose (that dict is the list of markets
# requested from the API). The model already projects these volumes (p.tgt / p.car / p.att); spread sd = a + b x projection fitted on 2023-26 walk-forward projections (week 5 on; targets n 10,400,
# carries 3,390, attempts 1,329; the projections ran 0.6 targets, 1.1 carries and 0.8 attempts below the mean outcome, as a median does). NFL only: college has no target data.
PP_VOLUME_MARKETS = {
    "pp_rec_targets": ("tgt", "Targets", 1.451, 0.291, "normal"),
    "pp_rush_attempts": ("car", "Rush Att", 3.461, 0.192, "normal"),
    "pp_pass_attempts": ("att", "Pass Att", 18.32, -0.297, "normal"),
}
CFB_ODDS_MARKETS = ["player_pass_yds", "player_rush_yds", "player_reception_yds", "player_receptions"]
CFB_PROPS_HORIZON_HOURS = float(__import__("os").environ.get("CFB_PROPS_HORIZON_HOURS") or 30)
CFB_PROPS_MIN_HOURS = 3
CFB_SPREAD_STAT = {"Rushing yards": "rushY", "Receiving yards": "recY", "Receptions": "rec", "Passing yards": "passY", "Completions": "comp"}   # backtest label -> stat key
# Fantasy-points prop (PrizePicks only for now): collected into data/log/fp_lines_log.csv, NOT shown on the site until PrizePicks' scoring and a sigma for points are fitted.
TD_MARKET = "player_anytime_td"       # anytime touchdown scorer: a Yes price per player, no line; logged for the touchdown-probability test, not shown yet
FP_MARKET = "player_fantasy_points"
PP_SCORING = {"passYd": 0.04, "passTd": 4, "intr": -1, "rushYd": 0.1, "rushTd": 6, "recYd": 0.1, "recTd": 6, "rec": 1, "fum": -1, "two": 0}   # PrizePicks' official chart
# NFL fantasy-points lean, fitted on the 2024-26 walk-forward backtests (6,364 player-games with a 4+ point projection), PrizePicks scoring:
# the projection is a MEDIAN, so the mean-adjusted projection is MEAN = a + b x median (a flat x1.113 over-adjusts the top fifth by 1.8 points), and
# the spread of actual around it is SIGMA = a + b x MEAN. The college fit comes from the college backtest (backtest_<season>.json: pts_fit).
FP_MEAN = (1.988, 0.916)
FP_SIGMA = (4.386, 0.2455)
FP_BOOK = "prizepicks"
ODDS_HORIZON_HOURS = float(__import__("os").environ.get("ODDS_HORIZON_HOURS") or 72)   # only games starting within this many hours are pulled (the workflow's manual "hours" box overrides it)
ODDS_MIN_INTERVAL_MIN = 90         # a scheduled pull is skipped if the previous check was this recent, so backup runs cost no credits
ODDS_MIN_CREDITS = 500             # stop pulling when the API reports fewer credits than this remaining
ODDS_KEEP_STARTED_HOURS = 6        # keep a game's last PREGAME lines on the site this long after kickoff (books pull props at kickoff)
PP_BREAKEVEN = 0.544               # PrizePicks per-leg break-even (set to 54.4% on Oct 29 from the actual payout; was 0.577 = 2 legs at 3x)
RESULTS_EDGE_PP = 4.0              # model-vs-line gap (percentage points) that counts as a "pick" when grading line results

# nflverse abbreviations (what rosters, schedules and projections use) <- the names The Odds API spells out
TEAM_ABBR = {
    "Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL", "Buffalo Bills": "BUF", "Carolina Panthers": "CAR",
    "Chicago Bears": "CHI", "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE", "Dallas Cowboys": "DAL", "Denver Broncos": "DEN",
    "Detroit Lions": "DET", "Green Bay Packers": "GB", "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX",
    "Kansas City Chiefs": "KC", "Las Vegas Raiders": "LV", "Los Angeles Chargers": "LAC", "Los Angeles Rams": "LA", "Miami Dolphins": "MIA",
    "Minnesota Vikings": "MIN", "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG", "New York Jets": "NYJ",
    "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT", "San Francisco 49ers": "SF", "Seattle Seahawks": "SEA",
    "Tampa Bay Buccaneers": "TB", "Tennessee Titans": "TEN", "Washington Commanders": "WAS",
}

# --- college football (CollegeFootballData.com; needs CFBD_API_KEY, free tier = 1,000 calls/month) ---------------------------------
CFBD = "https://api.collegefootballdata.com"
CFB_SEASON_TYPE = "regular"
CFB_POSTSEASON = True      # bowl games and the playoff (README 2026-12-15): CFBD seasonType=postseason, grouped into Tuesday-Monday data weeks after the last regular week
CFB_BOWL_WEEK0 = 15
CFB_CONFERENCE = ""                # limit projections to one conference (e.g. "SEC"); blank = all FBS
CFB_MIN_OPPS = 8                   # season carries + receptions + attempts a player needs to be projected
CFB_QB_MIN_ATT = 5                 # season pass attempts before a player counts as a QB
CFB_PRIOR_CAR = 30
CFB_PRIOR_REC = 18
CFB_STAT_SHRINK = True       # pull the projections of five stats toward the middle (regression to the mean): low ones beat the projection, high ones fall short. Test: README "Stat-level shrink".
# position -> stat -> (a, b, threshold): shrunk = a + b x projection for projections at or above the threshold (least-absolute-deviation fit of actual on projection, college walk-forward 2025-26, projections
# BEFORE this shrink); below the threshold the projection is scaled by the same factor f(threshold)/threshold, held within 0.5-1.15. Refit with `python -m pipeline.stat_shrink` (CFB_STAT_SHRINK off).
CFB_STAT_SHRINK_FITS = {"RB": {"recY": (3.09, 0.395, 10.0), "rec": (0.57, 0.484, 1.0)}, "TE": {"recY": (9.79, 0.598, 10.0), "rec": (1.0, 0.618, 1.0)}, "QB": {"passY": (47.99, 0.724, 100.0)}}
CFB_POS_YPR = True      # shrink each receiver's yards per catch toward his own position group (RB/TE/WR), not one league-wide figure
CFB_PRIOR_ATT = 35
CFB_K_DEF_RUSH = 50
CFB_K_DEF_REC = 45
CFB_K_DEF_PASS = 400
CFB_K_TEAM_VOL = 3
CFB_TEAM_SCALE_CAP = 0.20
CFB_MAX_WEEK = 20
CFB_SCALE_ALL = True              # scale a team's volume over its whole roster, not only the projected players (tested in the college backtest)
CFB_DEF_EXCL_QB = False            # rate a defence's rushing on non-QB carries only (tested in the college backtest)
CFB_QB_FIXED_CARRIES = False       # a QB's carries are not rescaled to the team total (tested in the college backtest)
CFB_QB_TIERS = False               # quarterbacks regress rushing toward their own mobility tier (tested in the college backtest)
CFB_QB_PRIOR_CAR = None            # carries of prior for a QB's yards per carry and rushing TD rate (None = the same as everyone, CFB_PRIOR_CAR)
CFB_CONCENTRATE_ATT = True         # weight a team's pass attempts by how often each player has actually thrown (the NFL model's participation weighting)
CFB_PLAY_PRIOR = 0.1               # regression on that judgement for college (the NFL uses PLAY_PRIOR = 0.25; 0.1 was best on the college backtest)
CFB_MEAN_FACTOR = 1.08             # mean points / median points for college: sum of actual over sum of projected in the walk-forward backtest (NFL: 1.17); five weeks
CFB_BACKTEST_FROM_WEEK = 2
# spread / total model (pipeline/cfb_spread.py): ridge strength toward the prior (in games), how much of last season's rating carries over, home-field points, total-tendency ridge
CFB_SPREAD_LAM = 2.0              # tuned on the 2025 walk-forward (cap 60, lam 2, rho 1.0)
CFB_SPREAD_RHO = 1.0
CFB_SPREAD_HFA = 2.5
CFB_TOTAL_LAM = 8.0
CFB_SPREAD_CAP = 60.0             # margins are capped at this when fitting ratings
CFB_SPREAD_FCS = -22.0            # prior rating of a team outside FBS
# games left out of the college scorecard and backtest (projections are still made and logged for them): mismatches skew the error and over rates
CFB_SCORE_EXCL_FCS = True          # any game against an FCS team
CFB_SCORE_EXCL_TIER_GAP = True     # non-conference game between a Power 4 team and a Group of 5 / independent team
CFB_TRAIN_EXCL = False            # also leave those games out of the history the model learns from: tested, worse on every market (README), so off
CFB_POWER_CONFS = {"SEC", "Big Ten", "Big 12", "ACC"}
CFB_POWER_INDEPENDENTS = {"Notre Dame"}
CFB_MODEL_KEYS = [
    "ROLLING_WINDOW", "DEF_ADJ_CAP", "CATCH_CAP_FRACTION", "RECENT_WEIGHT", "RECENT_WEIGHT_ATT", "PRIOR_FUMBLES", "LAMBDA_RUSH_TD", "LAMBDA_REC_TD",
    "LAMBDA_PASS_TD", "LG_PASS_TD", "LG_INT", "CFB_CONFERENCE", "CFB_MIN_OPPS", "CFB_QB_MIN_ATT", "CFB_PRIOR_CAR", "CFB_PRIOR_REC", "CFB_POS_YPR", "CFB_STAT_SHRINK", "CFB_STAT_SHRINK_FITS", "CFB_PRIOR_ATT",
    "CFB_K_DEF_RUSH", "CFB_K_DEF_REC", "CFB_K_DEF_PASS", "CFB_K_TEAM_VOL", "CFB_TEAM_SCALE_CAP", "CFB_SCALE_ALL", "CFB_CONCENTRATE_ATT", "CFB_PLAY_PRIOR", "DEFAULT_SCORING",
]
