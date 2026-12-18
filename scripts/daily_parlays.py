"""Lock today's two Auto Parlays (big soccer games, US sports favorites) into data/daily-parlays.json.

Before this, the site rebuilt them in each visitor's browser from the live board, so they changed during
the day and could not be graded. Now they are built once a day (same rules as the site) and the site shows
this locked copy, which scripts/parlay_record.py adds to the parlay track record and grades the next day.

Schedule: data/sports.json. Prices: the site's own /api/live (best moneyline per game, cached there, so this
costs no extra Odds API credits). Rules owner asked for: no leg shorter than MIN_DEC (-500), so no -10000 or
broken prices get in.

    python scripts/daily_parlays.py [https://www.swamijisportsedge.com]
"""
import json
import math
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
OUT = os.path.join(ROOT, "data", "daily-parlays.json")
SITE = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("LIVE_URL", "https://www.swamijisportsedge.com")).rstrip("/")
ET = ZoneInfo("America/New_York")
MIN_DEC = 1.2   # -500: shorter favorites are left out (they add almost nothing to the price)
MAX_DEC = 50
# Same lists as index.html (RANK, BIG, the US leagues of the US favorites parlay).
RANK = ["soccer_italy_serie_a", "soccer_uefa_champs_league", "soccer_epl", "soccer_spain_la_liga"]
BIG = re.compile(r"\b(real madrid|barcelona|atl[eé]tico|manchester city|man city|manchester united|man united|liverpool|arsenal|"
                 r"chelsea|tottenham|inter|ac milan|milan|juventus|napoli|roma|lazio|atalanta|bayern|dortmund|paris saint|psg|benfica|porto)\b", re.I)
US = ["basketball_nba", "icehockey_nhl", "americanfootball_nfl", "basketball_ncaab", "americanfootball_ncaaf"]


def t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def american(d):
    return f"+{round((d - 1) * 100)}" if d >= 2 else f"{round(-100 / (d - 1))}"


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "sports-edge-bot"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def n_big(g):
    return bool(BIG.search(g["home"])) + bool(BIG.search(g["away"]))


def hot(g):
    b = n_big(g)
    return (3 if g["lk"] in RANK else 1 if g["lk"].startswith("soccer") else 0) + b * 4 + (4 if b == 2 else 0)


def fav_leg(g):
    h = g["ml"]["home"]["price"] <= g["ml"]["away"]["price"]
    d = g["ml"]["home" if h else "away"]["price"]
    return {"id": g["id"], "sport": g["lk"], "game": f'{g["home"]} vs {g["away"]}', "home": g["home"], "away": g["away"],
            "pick": f'{g["home"] if h else g["away"]} to win', "side": "home" if h else "away",
            "dec": round(d, 3), "odds_american": american(d), "start": g["start"]}


def ok(g):
    ml = g.get("ml") or {}
    if not (ml.get("home") and ml.get("away")):
        return False
    fav = min(ml["home"]["price"], ml["away"]["price"])
    return MIN_DEC <= fav <= MAX_DEC


def card(kind, title, legs):
    price = math.prod(l["dec"] for l in legs)
    return {"type": kind, "title": title, "legs": legs, "odds_decimal": round(price, 2), "odds_american": american(price), "units": 1}


def build(sched, odds, now):
    games = []
    for s in sched.get("sports", []):
        for g in s.get("games", []):
            if t(g["start"]) <= now or not re.fullmatch(r"[a-f0-9]{32}", g.get("id", "")):
                continue
            g = {**g, "lk": s["key"], "ml": odds.get(g["id"]) or g.get("ml")}
            games.append(g)
    cards = []
    soc = [g for g in games if t(g["start"]) - now < timedelta(hours=48) and (n_big(g) or g["lk"] in RANK)]
    soc.sort(key=lambda g: g["start"])
    soc.sort(key=hot, reverse=True)
    soc = [fav_leg(g) for g in soc if ok(g)][:3]
    if len(soc) >= 2:
        cards.append(card("auto-soccer", "Auto parlay · big soccer games", soc))
    us = [g for g in games if g["lk"] in US and t(g["start"]) - now < timedelta(hours=24) and ok(g)]
    us.sort(key=lambda g: min(g["ml"]["home"]["price"], g["ml"]["away"]["price"]))
    us = [fav_leg(g) for g in us[:3]]
    if len(us) >= 2:
        cards.append(card("auto-us", "Auto parlay · US sports favorites", us))
    return cards


def main():
    now = datetime.now(timezone.utc)
    sched = json.load(open(os.path.join(ROOT, "data", "sports.json")))
    odds = (get_json(f"{SITE}/api/live") or {}).get("odds") or {}
    cards = build(sched, odds, now)
    out = {"date": now.astimezone(ET).date().isoformat(), "generated_at": now.isoformat(timespec="seconds"), "cards": cards,
           "note": "Built automatically once a day from the market favorites on the board. Not Swami Ji picks."}
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
