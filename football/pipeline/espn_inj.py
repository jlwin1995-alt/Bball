"""ESPN injury feed -> automatic Out / IR statuses (README 2026-12-07).

    python -m pipeline.espn_inj [--dry-run]       # fetch the feed into data/raw/espn_inj.csv (best effort: any failure leaves the file as it was)

nflverse's injury report does not update on game day and drops IR players, so a player ruled out 90 minutes before kickoff (Higgins, Shough) or put on IR (Price) kept
his old status until the user said so. ESPN's public injuries feed (site.api.espn.com, no key, undocumented) carries both: "Injured Reserve" entries and game-day inactives
("X is inactive for Sunday's game"). `auto_statuses` turns the entries that are clearly out into {gsis_id: ("Out" | "IR", note)}; build.py applies them under the manual overrides
(a row in nfl_status_overrides.csv for the same player and week still wins). An "Out" is applied only when its comment says so in words (inactive, ruled out, will not play) and was
posted inside this week's window, because the feed also carries stale and contradictory rows (an "Out" whose comment says he will be active); Questionable entries are not applied.
"""
import csv, datetime as dt, os, re, sys
import requests

URL = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries"
COLS = ["fetched", "team", "name", "pos", "status", "date", "comment"]
TEAM = {"Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL", "Buffalo Bills": "BUF", "Carolina Panthers": "CAR", "Chicago Bears": "CHI",
        "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE", "Dallas Cowboys": "DAL", "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB",
        "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX", "Kansas City Chiefs": "KC", "Las Vegas Raiders": "LV", "Los Angeles Chargers": "LAC",
        "Los Angeles Rams": "LA", "Miami Dolphins": "MIA", "Minnesota Vikings": "MIN", "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG",
        "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT", "San Francisco 49ers": "SF", "Seattle Seahawks": "SEA", "Tampa Bay Buccaneers": "TB",
        "Tennessee Titans": "TEN", "Washington Commanders": "WAS"}
OUT_WORDS = re.compile(r"\binactive\b|ruled out|will not play|won't play|will miss|expected to miss|not play (?:on|in|against)|out for (?:sunday|monday|thursday|saturday|friday|the game|this week)", re.I)
ACTIVE_WORDS = re.compile(r"will be active|is active|expected to play|will play|cleared to play|returns? (?:to|for)", re.I)
NOT_THIS_WEEK = re.compile(r"remainder of|rest of (?:the|sunday|monday|thursday|saturday)|next (?:sunday|monday|thursday|saturday|week)|left (?:the|sunday)|exited|in the (?:first|second|third|fourth) quarter", re.I)   # in-game exits and next week's news
NOT_IR_WORDS = re.compile(r"questionable|probable|designated to return|activated|opens? (?:his )?(?:practice|21)|full practice|returned to practice|expected back", re.I)


def norm(s):
    s = re.sub(r"[^a-z ]", "", str(s or "").lower())
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", s)
    return re.sub(r"\s+", " ", s).strip()


def parse(d, fetched):
    rows = []
    for t in d.get("injuries", []):
        team = TEAM.get(t.get("displayName"), "")
        for i in t.get("injuries", []):
            a = i.get("athlete") or {}
            rows.append(dict(fetched=fetched, team=team, name=a.get("displayName") or "", pos=((a.get("position") or {}).get("abbreviation")) or "", status=i.get("status") or "",
                             date=i.get("date") or "", comment=(i.get("shortComment") or "").replace("\n", " ")[:220]))
    return rows


def fetch(path="data/raw/espn_inj.csv", dry=False, session=None):
    try:
        r = (session or requests).get(URL, timeout=30, headers={"User-Agent": "football-injuries/1.0"})
        if not r.ok:
            print(f"espn_inj: feed returned HTTP {r.status_code}; {path} unchanged")
            return False
        rows = parse(r.json(), dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    except Exception as e:
        print(f"espn_inj: feed unavailable ({type(e).__name__}: {e}); {path} unchanged")
        return False
    if len(rows) < 100:
        print(f"espn_inj: feed has only {len(rows)} rows (expected 500+); {path} unchanged")
        return False
    n_out = sum(1 for x in rows if x["status"] == "Out")
    print(f"espn_inj: {len(rows)} entries ({n_out} Out, {sum(1 for x in rows if x['status'] == 'Injured Reserve')} Injured Reserve)")
    if dry:
        return True
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    return True


def auto_statuses(rows, players, since):
    """rows: parsed feed; players: {(norm name, team): gsis_id} (depth chart + weekly stats); since: aware datetime, the start of this week's window (first kickoff minus 3 days).
    -> {gsis_id: ("Out" | "IR", note)}"""
    out = {}
    for x in rows:
        st, c = x["status"], x["comment"]
        i = players.get((norm(x["name"]), x["team"]))
        if not i:
            continue
        try:
            when = dt.datetime.fromisoformat(x["date"].replace("Z", "+00:00"))
        except ValueError:
            when = None
        if st == "Injured Reserve" and not ACTIVE_WORDS.search(c) and not NOT_IR_WORDS.search(c):
            out[i] = ("IR", f"ESPN: on injured reserve ({x['date'][:10]}): {c[:90]}")
        elif st == "Out" and OUT_WORDS.search(c) and not ACTIVE_WORDS.search(c) and not NOT_THIS_WEEK.search(c) and when and when >= since:
            out[i] = ("Out", f"ESPN: {c[:110]} ({x['date'][:16]}Z)")
    return out


def main():
    ok = fetch(dry="--dry-run" in sys.argv)
    return 0


if __name__ == "__main__":
    main()
