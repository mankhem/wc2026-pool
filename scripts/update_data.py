"""Fetch scores, schedules and best moneyline odds from The Odds API and write data/sports.json.

Runs in GitHub Actions (see .github/workflows/update-data.yml). Needs ODDS_API_KEY.
PLAN=free costs 0 credits (schedule only). PLAN=paid costs 3 credits per league per run
(scores with daysFrom = 2, odds h2h for one region = 1).
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

BASE = "https://api.the-odds-api.com/v4"
KEY = os.environ.get("ODDS_API_KEY", "").strip()
SPORTS = [s.strip() for s in os.environ.get(
    "SPORTS", "soccer_italy_serie_a,soccer_epl,soccer_uefa_champs_league,soccer_spain_la_liga,basketball_nba,americanfootball_nfl,icehockey_nhl,basketball_ncaab").split(",") if s.strip()]
REGION = os.environ.get("REGION", "us")
# PLAN=free: schedule only, from the free /events endpoint (0 credits, safe on the 500-credit free plan).
# PLAN=paid: adds live scores, finals and best odds (3 credits per league per run).
PLAN = os.environ.get("PLAN", "free").strip().lower()
OUT = os.path.join(os.path.dirname(__file__), "..", "data", "sports.json")
GROUPS = {"soccer": "Soccer", "basketball": "Basketball", "americanfootball": "American Football",
          "icehockey": "Ice Hockey", "baseball": "Baseball", "mma": "Mixed Martial Arts", "boxing": "Boxing",
          "tennis": "Tennis", "cricket": "Cricket", "golf": "Golf"}
NAMES = {"basketball_nba": "NBA", "americanfootball_nfl": "NFL", "icehockey_nhl": "NHL",
         "soccer_epl": "Premier League", "icehockey_nhl": "NHL", "baseball_mlb": "MLB", "basketball_ncaab": "College basketball",
         "americanfootball_ncaaf": "College Football", "baseball_mlb": "MLB",
         "soccer_uefa_champs_league": "Champions League", "soccer_italy_serie_a": "Serie A", "soccer_spain_la_liga": "La Liga", "mma_mixed_martial_arts": "UFC / MMA"}


def get(path, **params):
    params["apiKey"] = KEY
    url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=30) as r:
        print(path, "credits left:", r.headers.get("x-requests-remaining"), file=sys.stderr)
        return json.load(r)


def best_prices(event):
    """Best moneyline price per outcome across all books in the region."""
    best = {}
    for b in event.get("bookmakers", []):
        for m in b.get("markets", []):
            if m["key"] != "h2h":
                continue
            for o in m["outcomes"]:
                cur = best.get(o["name"])
                if cur is None or o["price"] > cur["price"]:
                    best[o["name"]] = {"price": o["price"]}  # book names are not shown on the site
    return best


def score_of(ev, team):
    for s in ev.get("scores") or []:
        if s["name"] == team:
            return s["score"]
    return None


def schedule_only(key):
    now = datetime.now(timezone.utc)
    # Keep games for 4 hours after the start; Test matches run for up to five days.
    # Keep games listed while they can still be in play: Tests 5 days, other cricket up to 10 hours.
    since = (now - timedelta(hours=120 if key == "cricket_test_match" else 10 if key.startswith("cricket_") else 4)).isoformat()
    games = [{"id": ev["id"], "start": ev["commence_time"], "home": ev["home_team"], "away": ev["away_team"],
              "status": "upcoming" if ev["commence_time"] > now.isoformat() else "started",
              "hs": None, "as": None, "ml": None}
             for ev in get(f"/sports/{key}/events", dateFormat="iso") if ev["commence_time"] > since]
    return {"key": key, "title": NAMES.get(key, key), "games": sorted(games, key=lambda g: g["start"])}


def sport_block(key):
    if PLAN != "paid":
        return schedule_only(key)
    games = {}
    for ev in get(f"/sports/{key}/scores", daysFrom=2, dateFormat="iso"):
        live = not ev["completed"] and bool(ev.get("scores"))
        games[ev["id"]] = {
            "id": ev["id"], "start": ev["commence_time"], "home": ev["home_team"], "away": ev["away_team"],
            "status": "final" if ev["completed"] else ("live" if live else "upcoming"),
            "hs": score_of(ev, ev["home_team"]), "as": score_of(ev, ev["away_team"]), "ml": None,
        }
    for ev in get(f"/sports/{key}/odds", regions=REGION, markets="h2h", oddsFormat="decimal", dateFormat="iso"):
        g = games.setdefault(ev["id"], {
            "id": ev["id"], "start": ev["commence_time"], "home": ev["home_team"], "away": ev["away_team"],
            "status": "upcoming", "hs": None, "as": None})
        p = best_prices(ev)
        g["ml"] = {"home": p.get(ev["home_team"]), "away": p.get(ev["away_team"]), "draw": p.get("Draw")}
    return {"key": key, "title": NAMES.get(key, key), "games": sorted(games.values(), key=lambda g: g["start"])}


FIRST = ["soccer_italy_serie_a", "soccer_uefa_champs_league", "soccer_epl", "soccer_spain_la_liga",
         "americanfootball_nfl", "basketball_nba", "icehockey_nhl", "baseball_mlb", "basketball_ncaab",
         "americanfootball_ncaaf", "mma_mixed_martial_arts"]
# In paid mode only these get live scores and odds (3 credits each per run); every other sport stays schedule-only.
PAID_SPORTS = [s.strip() for s in os.environ.get("PAID_SPORTS", ",".join(FIRST[:8])).split(",") if s.strip()]


# Big leagues only. Anything not on this list (Finnish/Swedish hockey, AHL, Euroleague, handball, rugby,
# Aussie rules, second divisions, women's leagues, minor cricket...) is left off the site.
# Keep in step with MAJOR in index.html and functions/api/live.js.
MAJOR = {
    "americanfootball_nfl", "americanfootball_ncaaf", "basketball_nba", "basketball_ncaab", "icehockey_nhl", "baseball_mlb",
    "mma_mixed_martial_arts", "boxing_boxing",
    "cricket_test_match", "cricket_odi", "cricket_international_t20", "cricket_ipl",
    "soccer_epl", "soccer_spain_la_liga", "soccer_italy_serie_a", "soccer_germany_bundesliga", "soccer_france_ligue_one",
    "soccer_netherlands_eredivisie", "soccer_portugal_primeira_liga", "soccer_mexico_ligamx", "soccer_usa_mls",
    "soccer_spl", "soccer_belgium_first_div", "soccer_brazil_campeonato", "soccer_argentina_primera_division",
    "soccer_saudi_arabia_pro_league", "soccer_uefa_champs_league", "soccer_uefa_europa_league",
    "soccer_uefa_europa_conference_league", "soccer_uefa_nations_league", "soccer_fifa_world_cup", "soccer_fa_cup",
    "soccer_england_efl_cup", "soccer_spain_copa_del_rey", "soccer_italy_coppa_italia", "soccer_germany_dfb_pokal",
    "soccer_france_coupe_de_france",
}


def is_major(key):
    # Tennis: The Odds API only lists the ATP/WTA tour events (Slams and Masters), so all of them stay.
    return key in MAJOR or key.startswith(("tennis_atp", "tennis_wta"))


def sport_list():
    """SPORTS=all: every in-season major sport The Odds API lists (the /sports call is free)."""
    if SPORTS != ["all"]:
        return [{"key": k, "title": NAMES.get(k, k), "group": ""} for k in SPORTS]
    active = [s for s in get("/sports") if s.get("active") and not s.get("has_outrights") and is_major(s["key"])]
    rank = lambda s: (FIRST.index(s["key"]) if s["key"] in FIRST else 99, s["group"], s["title"])
    return [{"key": s["key"], "title": NAMES.get(s["key"], s["title"]), "group": s["group"]} for s in sorted(active, key=rank)]


def main():
    global PLAN
    if not KEY:
        sys.exit("ODDS_API_KEY is not set")
    out = {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "plan": PLAN, "sports": []}
    plan = PLAN
    for sp in sport_list():
        key = sp["key"]
        try:
            PLAN = plan if key in PAID_SPORTS else "free"
            block = sport_block(key)
            block["title"] = sp["title"] if sp["group"] else block["title"]
            block["group"] = sp["group"] or GROUPS.get(key.split("_")[0], "")
            if block["games"]:
                out["sports"].append(block)
        except Exception as e:  # one sport failing (off-season, typo) shouldn't stop the rest
            print(f"skip {key}: {e}", file=sys.stderr)
    # Keep live scores and recent results that live_scores.py added, so a schedule refresh doesn't wipe them.
    try:
        prev = {s["key"]: s for s in json.load(open(OUT)).get("sports", [])}
    except Exception:
        prev = {}
    for s in out["sports"]:
        old = {g["id"]: g for g in prev.get(s["key"], {}).get("games", [])}
        for g in s["games"]:
            o = old.get(g["id"])
            if o and o.get("status") in ("live", "final") and g["status"] != "final":
                g.update(status=o["status"], hs=o.get("hs"), **{"as": o.get("as")})
        ids = {g["id"] for g in s["games"]}
        cutoff = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        # Games that have started leave the free /events list after a while. Keep them for two days, so the
        # scoreboard can show their final score (the site fills it in from its live feeds).
        now = datetime.now(timezone.utc).isoformat()
        s["games"] += [g for g in old.values() if g["id"] not in ids and cutoff < g["start"] < now]
        s["games"].sort(key=lambda g: g["start"])
    with open(OUT, "w") as f:
        json.dump(out, f, separators=(",", ":"))


if __name__ == "__main__":
    main()
