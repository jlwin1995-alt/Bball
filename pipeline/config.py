"""Model knobs. Every one is documented on the site's Methodology page.

Change a knob and re-run `python -m pipeline.build`. The scoring weights live in
the browser (Config tab on the site) because they only change how stats are
valued, not how they are projected.
"""

SEASON = 2027                      # season ENDING year: 2026-27 -> 2027
CUR_START = "2026-10-21"           # APPROXIMATE first regular-season date (a guess; The Odds API lists 2026-10-20). Only anchors the fetch window; preseason/regular is read from ESPN's season type
PRIOR_START = "2025-10-21"         # prior season window used as early-season prior
PRIOR_END = "2026-04-13"

STATS = ["pts", "reb", "ast", "fg3m", "stl", "blk", "tov"]

ROLLING_WINDOW = 5                 # games in the recent-form window
PRIOR2_SEASON_WEIGHT = 0.25       # games from two seasons back (only player rates and minutes use them); backs up players who missed most of last season
PRIOR_SEASON_WEIGHT = 0.5          # last season's games count this much; fades as games pile up
MIN_GAMES = 3                      # weighted games needed before a player is projected
# Players with no NBA regular-season history (rookies, veterans who missed last season) are projected from their PRESEASON box scores
# until real games exist: rates shrink hard toward the position average (RATE_PRIOR_MIN already does that); the preseason minute
# adjustment is NOT applied to them (their minutes already are preseason minutes). Measured on 494 players (2025 preseason -> first 5
# regular-season games): early regular minutes = ~1.1 x preseason minutes (corr 0.59), heavy shrinkage toward a default HURT (minutes MAE
# 6.8 unshrunk vs 7.5 with k=2), so the prior is light.
PRE_ONLY_MIN_PRIOR = 17.0          # minutes a no-history player is lightly pulled toward (the group's average preseason minutes)
PRE_ONLY_MIN_K = 0.5               # preseason games' worth of that prior
# Regular-season minutes WHEN PLAYING = A + B x preseason minutes (not applied on preseason slates). Fitted on the no-history players of the 2025 preseason (59 who
# played early in 2025-26): minutes MAE 9.3 -> 7.4 and bias +6.4 -> 0 against the old flat 1.1x, which was fitted on every preseason player, veterans included.
PRE_ONLY_MIN_A = 1.71
PRE_ONLY_MIN_B = 0.683
# Share of team games a no-history player appears in = clip(A + B x preseason minutes, LO, HI) (105 players: 17.6 preseason minutes -> 39% of games)
PRE_ONLY_PPLAY_A = -0.12
PRE_ONLY_PPLAY_B = 0.0295
PRE_ONLY_PPLAY_LO = 0.03
PRE_ONLY_PPLAY_HI = 0.70
PRE_ONLY_RESCALE = 0.25            # share of the team-240 cut applied to no-history players: established players keep their minutes, rookies share what is left (tested on 2025-26: 0 -> bias +2.0 min, 0.25 -> +0.4, 0.5 -> -1.3, 1.0 -> -4.9)
# Hand-set roles for no-history players expected to be in the rotation (regular-season slates only): minutes when playing, by name.
# The fitted line above cannot see draft position or role. Last year's top rookies averaged 33-37 (top 3), then 26-27, over their first 25 games.
# A name stops applying by itself once he has 3 regular-season games this season. These players are treated like established players when the leftover minutes are shared.
# Oct 23: moved halfway toward what they played in their first game (Peterson 31, Boozer 33, Wilson 32, Acuff 35, Lendeborg 29, Burries 16).
ROOKIE_ROLE_MIN = {"AJ Dybantsa": 28.0, "Darryn Peterson": 29.5, "Cameron Boozer": 30.0, "Caleb Wilson": 29.5,
                   "Darius Acuff Jr.": 30.0, "Brayden Burries": 20.0, "Yaxel Lendeborg": 26.5}
ROOKIE_ROLE_PPLAY = 0.95           # share of games a hand-set rotation rookie is assumed to play
# Deep-bench no-history players: every game so far they played 3 minutes or fewer (or did not play) after a preseason-based projection of 10+. Held at
# BENCH_MIN minutes when they play and BENCH_PPLAY of games. Built from opening nights Oct 20-22 (Stirtz 1 and 2 minutes against 25 projected). An entry
# stops applying by itself once the player has 3 regular-season games this season (he is then projected from his own games), so nothing needs removing.
ROOKIE_BENCH = ["Bennett Stirtz", "Tarris Reed Jr.", "Ja'Kobi Gillespie", "Maliq Brown", "Josh Dix", "Labaron Philon Jr.", "Nick Martinelli", "Isaiah Evans",
                "Ryan Conwell", "Bryce Hopkins", "Bruce Thornton", "Dillon Mitchell", "Chris Cenac Jr.", "Ebuka Okorie", "Ugonna Onyenso", "Tyler Nickel",
                "Jaden Akins", "Hannes Steinbach", "Tobi Lawal", "Braden Smith", "Arthur Kaluma", "Tre Donaldson", "Felix Okpara", "Meleek Thomas"]
ROOKIE_BENCH_MIN = 4.0
ROOKIE_BENCH_PPLAY = 0.2
PRE_ONLY_PPLAY = 0.85              # preseason slates only: share of team games assumed to be played

# Opening-weeks rotation tightening: coaches shorten rotations early, so players ranked 6th and lower on their team by projected minutes play less than
# projected in the first games (2025-26 and 2024-25 both: ranks 6+ ran 1.4-2.6 minutes under in the first week, then slightly over). Minutes are cut by
# CUTS[tier] x a weight that falls from 1 at no games to 0 after GAMES team games. Tiers: rank 1-5, 6-8, 9+.
EARLY_TIGHTEN_GAMES = 10
EARLY_TIGHTEN_CUTS = (0.03, 0.08, 0.12)

# --- minutes -------------------------------------------------------------
RECENT_WEIGHT_MIN = 0.7            # share of projected minutes taken from the rolling window. MEASURED (Dec 2026, walk-forward, 2026-27 season, 3,220 identical player-days, absences known): 0.5 -> 0.7 cuts minutes MAE 4.48 -> 4.40 (4.67 -> 4.60 and 4.33 -> 4.24 in the two halves); 0.85 is no better (4.41), a 3-game window 4.45
TEAM_MINUTES = 240.0               # a game's worth of player minutes
RESCALE_CLIP = (0.80, 1.25)        # how far the team rescale may move anyone's minutes
MAX_MIN = 42.0
RESCALE_STRENGTH = 0.25            # share of the team-240 rescale applied. MEASURED (pipeline.absence_test, 2025-26): full rescale over-credits teammates; 0.25 cuts minutes MAE 6% and fantasy-point MAE ~2% with absences known (~1% unknown), in both halves of the season
RESCALE_STRENGTH_BENCH = 0.75      # share of the team-240 rescale applied to men below BENCH_MIN_CUT usual minutes (None = same as RESCALE_STRENGTH). MEASURED (2025-26 and 2024-25, absences known): with 2+ rotation men out, bench men are projected ~2.5 min low at 0.25 and ~1.2 at 0.75 (fantasy MAE 7.8 -> 7.6, bench overall bias +0.9 -> +0.2); starters are unbiased at 0.25 and get worse above it, so they keep it
RESCALE_CLIP_BENCH = (0.80, 1.5)
# General shrink + absent-player usage pass (Nov 10, 2026; v2). Two measured facts, fitted together (python -m pipeline.usage_test) on walk-forward 2024-25 and 2025-26 with absences known,
# teammates projected 10+ min:
#  1. GENERAL_SHRINK: with nobody out, players produce LESS than projected: points -8%, rebounds -6%, assists -5% (minutes -1.45, mostly: they play less than the conditional minutes say). The same over-projection
#     shows live (fantasy-point bias +6 to +10% in Nov 2026). It reverses as rotation players go out (teammate bias -1.5 FP with nobody out, -0.5 with 1, -0.1 with 2, +0.7 with 3, +3.2 with 4+).
#  2. USAGE_PASS: when rotation players are out, the men who play produce more per minute on top of the minutes the rescale moves: each present player gets USAGE_PASS[stat] x (production the
#     absent men would have had: usual minutes x rates) x (his share of the present players' projected stat). The share is projection ** USAGE_PASS_KAPPA (0.5 = flatter than proportional): the extra
#     goes more to the depth than to the top two (a top-2 teammate's weight was about half that of a rank-6+ player, 0.2 vs 0.55 per unit of vacated production under proportional shares).
#     Only men normally in the rotation count (min_s >= USAGE_PASS_MIN_S and played >= USAGE_PASS_PPLAY of the last PLAY_WINDOW team games): someone out for weeks is already in his teammates' recent
#     form. Capped at USAGE_PASS_CAP of a player's own stat.
# Fitted on one season and tested on the other (fantasy-point MAE, 3 stats): 8.03 -> 7.93 and 7.85 -> 7.77 (-1.1%); 3+ out 8.32 -> 8.12 and 8.29 -> 8.07; nobody out 7.73 -> 7.60 and 7.56 -> 7.42.
# The shrink and the pass only work together: the pass alone (applied to every team) hurt the 1-2 out cases because they are over-projected to begin with. Single star out (V 40-80): neutral (8.17 -> 8.15, 7.67 -> 7.67).
# Tested and NOT added: an opponent term (the other team scores about +3 points per game against a team missing 100 FP, +0.18 points per missing steal or block, but per player it is tiny against an 8-point
# typical miss: MAE 7.931 -> 7.933) and per-rank weights (they differ little once the shares are flattened).
GENERAL_SHRINK = {"pts": 0.08, "reb": 0.06, "ast": 0.05}      # None / {} = off
USAGE_PASS = {"pts": 0.43, "reb": 0.27, "ast": 0.34}          # None / {} = off
USAGE_PASS_KAPPA = 0.5
USAGE_PASS_MIN_S = 15.0
USAGE_PASS_PPLAY = 0.6
USAGE_PASS_CAP = 0.5
BENCH_MIN_CUT = 20.0
PLAY_WINDOW = 20                   # team games used to measure how often a player actually plays
ACTIVE_DAYS = 21                   # a player must have played in this window to take minutes
TIER_CUTS = (30.0, 22.0)             # projected-minutes cutoffs: T1 stars/starters >= 30, T2 rotation >= 22, T3 the rest
QUESTIONABLE_MIN_MULT = 0.90       # Questionable/Day-To-Day minutes haircut; Out/Doubtful are dropped

# --- rates ---------------------------------------------------------------
# Prior strength in MINUTES: how long before a player's own rate outweighs the position average.
# Halved from 300/350/350/500/900/900/500. pipeline.tune found it on 2024-25; it also helped on 2025-26 (late season and the first 15 and 30 game days)
RATE_PRIOR_MIN = {"pts": 150, "reb": 175, "ast": 175, "fg3m": 250, "stl": 450, "blk": 450, "tov": 250}
RECENT_EXTRA = 2.0                 # (was 0.5; same evidence as RATE_PRIOR_MIN) extra weight on the rolling window when estimating rates

# --- matchups ------------------------------------------------------------
DEF_PRIOR_GAMES = 12               # defence regressed toward league by games / (games + this)
DEF_ADJ_CAP = 0.15                 # raw multiplier capped to 1 +/- this
# Share of the (already shrunk and capped) adjustment that is allowed through. MEASURED by `python -m pipeline.measure` on the
# 2025-26 season: the share that arrives is ~1.0 (pts 1.33, blk 1.37, ast 1.2 with intervals that include 1; fg3m 0.75), so 1.0 across
# the board. Guessed values of 0.15-0.5 used before were costing accuracy. Re-measure when a second season of data exists.
DEF_STRENGTH = {"pts": 1.0, "reb": 1.0, "ast": 1.0, "fg3m": 1.0, "stl": 1.0, "blk": 1.0, "tov": 1.0}

# Calibration: projected per-minute rates are over-shrunk toward the league (actual outcomes spread out ~5-20% more than the
# projections do; slope of actual on projection measured at 1.05-1.20 in both halves of the season). Rates are stretched about
# the league rate by this factor. Out-of-sample MAE improves 0.3-1.2% per stat. 1.0 = off.
CAL_RATE_SLOPE = {"pts": 1.2, "reb": 1.1, "ast": 1.2, "fg3m": 1.2, "stl": 1.0, "blk": 1.2, "tov": 1.2}

# --- game environment ------------------------------------------------------
# Expected margin comes from each team's shrunk average point differential (a stand-in for the spread; swap in the book's
# spread when it is stored). Starters (T1) lose minutes in expected blowouts, as a hinge: nothing below BLOWOUT_HINGE points.
# Pace = both teams' average possessions per game vs the league, applied to per-minute rates. 0 = off.
ENV_PRIOR_GAMES = 8                # games before a team's own pace / margin outweighs the league's
HOME_MARGIN = 1.5                  # points of home advantage in the expected margin
BLOWOUT_HINGE = 9.0
BLOWOUT_SLOPE = 0.0                # T1 minutes lost per point of |expected margin| beyond the hinge
PACE_STRENGTH = 1.0                # share of the pace factor applied to rates. Measured lambda ~1 (pts 1.36 [0.71, 2.06]); effect is small, +0.1pt of edge
# BLOWOUT_SLOPE stays 0: starters do lose ~0.3 min per point past 9, and it replicated in both halves on T1 minutes, but fantasy-point MAE did not move and half-by-half minutes MAE disagreed on blowout games. Tested, not modelled.

# --- situation -----------------------------------------------------------
HOME_MULT = 1.01
AWAY_MULT = 0.995
B2B_MIN_MULT = 0.97                # second night of a back-to-back
RESTED_MIN_MULT = 1.01             # 3+ days off

# --- distribution --------------------------------------------------------
# Proj is the central (median-ish) outcome; Mean = Proj x MEAN_FACTOR. Stat lines are right-skewed.
# 1.07 = 1 / (1 - 0.068): the measured median-style bias on 2,400 real player-games (Over % ~ 50).
MEAN_FACTOR = 1.07

# Spread for Lines: sd = a + b * projection, per stat. Placeholders until backtest fits them.
SPREAD_DEFAULT = {"pts": [2.5, 0.20], "reb": [1.2, 0.30], "ast": [0.9, 0.30],
                  "fg3m": [0.6, 0.45], "stl": [0.5, 0.45], "blk": [0.4, 0.55], "tov": [0.6, 0.30],
                  "fp": [4.0, 0.15]}

# Default fantasy scoring used for Trends, the Scorecard and the backtest. (PrizePicks fantasy scoring: pts 1, reb 1.2, ast 1.5, stl 3, blk 3, tov -1, no 3PM bonus; was DraftKings classic before the 2026-27 opener)
DEFAULT_SCORING = {"pts": 1.0, "fg3m": 0.0, "reb": 1.2, "ast": 1.5, "stl": 3.0, "blk": 3.0, "tov": -1.0}

# Preseason fallback if the learner (pipeline.preseason_minutes) has no data: a ROUGH GUESS, not measured here, so the site never
# projects stars for regular-season minutes in a preseason game. The site banner says when these are in use.
PRESEASON_MULT_FALLBACK = {"T1": 0.60, "T2": 0.80, "T3": 1.00}
# Preseason minutes are modelled as a + b x (regular-season minutes), fitted by pipeline.preseason_minutes.relearn on last preseason plus
# this one so far; this year's games count PRESEASON_CUR_WEIGHT times (preseason rest differs year to year). Out-of-sample on the 2026
# preseason: minutes MAE 6.7 (tier ratios) -> 4.5 (line, last year only) -> 3.8 (line, adapting to this year).
PRESEASON_CUR_WEIGHT = 4.0

# --- live lines (The Odds API) ------------------------------------------------
# Needs the ODDS_API_KEY environment variable (a GitHub Actions secret in CI). Never put the key in this file.
ODDS_SPORTS = ["basketball_nba", "basketball_nba_preseason"]   # tried in order; a key your plan/the API does not know is skipped
# Specific bookmakers rather than regions: as I recall The Odds API bills every 10 bookmakers as one "region", so up to
# 10 books here costs (markets x 1) credits per game. Verify against their docs/usage before relying on that.
ODDS_BOOKS = ["draftkings", "fanduel", "betmgm", "williamhill_us", "betrivers", "espnbet", "fanatics",
              "prizepicks"]                                          # DFS side is PrizePicks only (Underdog and Pick6 dropped; credits unchanged, still one bookmaker group)
# Odds-feed player names that differ from ESPN's, as normalised (lowercase, no Jr/II) feed name -> normalised roster name
NAME_ALIASES = {"herb jones": "herbert jones", "ron holland": "ronald holland"}
DFS_BOOKS = ["prizepicks", "underdog", "pick6", "dabble_us_dfs"]     # nominal-price books: shown beside, never in the consensus
ODDS_MARKETS = {                                                    # Odds API market key -> our stat key
    "player_points": "pts", "player_rebounds": "reb", "player_assists": "ast", "player_threes": "fg3m",
    "player_points_rebounds_assists": "pra", "player_points_rebounds": "pr", "player_points_assists": "pa", "player_rebounds_assists": "ra",
    "player_fantasy_points": "fp",    # PrizePicks "Fantasy Score" (pts + 1.2 reb + 1.5 ast + 3 stl + 3 blk - tov = DEFAULT_SCORING); PrizePicks and Underdog only, no consensus
    # each market costs 1 credit per game per pull (10 books = 1 bookmaker group). Optional extras, ~+1 credit per game each:
    # "player_steals": "stl", "player_blocks": "blk", "player_turnovers": "tov"
}
ODDS_HORIZON_HOURS = 18            # only games starting within this window are pulled (props for tomorrow's games are rarely up yet)
ODDS_MIN_INTERVAL_MIN = 90         # a scheduled pull is skipped if the previous check was this recent, so backup runs cost no credits
ODDS_MIN_CREDITS = 60              # stop pulling when the API reports fewer credits than this remaining
COMBOS = {"pra": ["pts", "reb", "ast"], "pr": ["pts", "reb"], "pa": ["pts", "ast"], "ra": ["reb", "ast"]}
SPREAD_DEFAULT.update({"pra": [3.5, 0.17], "pr": [3.0, 0.20], "pa": [2.8, 0.20], "ra": [1.5, 0.25]})

ODDS_KEEP_STARTED_HOURS = 5        # keep a game's last PREGAME lines on the site this long after tipoff (books pull props at tip)

# --- Results tab ---------------------------------------------------------------------------------------------------
RESULTS_MIN_PROJ_MIN = 15.0        # players projected for fewer minutes are shown but not counted in the headline error numbers
RESULTS_EDGE_PP = 4.0              # model-vs-line gap (percentage points) that counts as a "pick" when grading line results
PP_BREAKEVEN = 0.544               # PrizePicks per-leg break-even used to grade PrizePicks picks (set to 54.4% on Oct 29 from the actual payout; was 0.577 = 2 legs at 3x). Grading only: not in the settings stamp
