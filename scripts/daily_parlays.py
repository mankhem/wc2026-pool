"""Lock today's Auto Parlays (big soccer games, US sports favorites) and Same-game parlays into data/daily-parlays.json.

Before this, the site rebuilt them in each visitor's browser from the live board, so they changed during
the day and could not be graded. Now they are built once a day (same rules as the site) and the site shows
this locked copy, which scripts/parlay_record.py adds to the parlay track record and grades the next day.

Schedule: data/sports.json. Prices: the site's own /api/live (best moneyline per game, cached there, so this
costs no extra Odds API credits). Rules owner asked for: no leg shorter than MIN_DEC (-500), so no -10000 or
broken prices get in.

Same-game parlays: one per sport family (big soccer game, Al Nassr game, NFL game), from the site's /api/props
(cached there, same daily credit caps). Owner rule: only legs a final score can settle (winner, both teams to
score, total, spread), so every one can be graded. The most likely idea (lowest price) is picked, as before.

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


PROPL = ["soccer_italy_serie_a", "soccer_epl", "soccer_spain_la_liga", "soccer_germany_bundesliga", "soccer_france_ligue_one"]


def short(t):
    return re.sub(r"\s+", " ", re.sub(r"\b(fc|bc|ac|as|ss|ssc|cf|afc|sc|cd|ud|rc|club)\b\.?", "", t, flags=re.I)).strip()


def soccer_ideas(g, p, nassr=False):
    ml = g.get("ml") or {}
    if nassr:
        fav = "home" if re.search("nassr", g["home"], re.I) else "away"
    else:
        fav = ("home" if ml["home"]["price"] <= ml["away"]["price"] else "away") if ml.get("home") and ml.get("away") else None
    ft = g[fav] if fav else None
    W = fav and ml.get(fav) and {"x": f"{ft} to win", "d": ml[fav]["price"], "g": {"k": "win", "side": fav}, "team": ft}
    t, b = p.get("total"), p.get("btts") or {}
    O = t and t.get("over") and {"x": f"Over {t['line']:g} goals", "d": t["over"], "g": {"k": "tot", "side": "over", "line": t["line"]}}
    U = t and t.get("under") and {"x": f"Under {t['line']:g} goals", "d": t["under"], "g": {"k": "tot", "side": "under", "line": t["line"]}}
    BY = b.get("yes") and {"x": "Both teams to score", "d": b["yes"], "g": {"k": "btts", "v": "yes"}}
    BN = b.get("no") and {"x": "Both teams to score: No", "d": b["no"], "g": {"k": "btts", "v": "no"}}
    name = "Al Nassr" if nassr else short(ft or "")
    return [(f"{name} in command", [W, BN, U]), ("End to end action", [BY, O]), (f"{name} win a thriller", [W, BY, O]),
            ("Goal hunters", [W, O]), (f"{name} keep it tight", [W, BN]), (f"{name} win, both score", [W, BY])]


def nfl_ideas(g, p):
    ml, sp, t = g.get("ml") or {}, p.get("spread"), p.get("total")
    fav = ("home" if sp["home"]["point"] < 0 else "away") if sp else (
        "home" if ml.get("home") and ml.get("away") and ml["home"]["price"] <= ml["away"]["price"] else "away" if ml.get("home") else None)
    if not fav:
        return []
    dog = "away" if fav == "home" else "home"
    ft, dt, nick = g[fav], g[dog], g[fav].split(" ")[-1]
    W = ml.get(fav) and {"x": f"{ft} to win", "d": ml[fav]["price"], "g": {"k": "win", "side": fav}, "team": ft}
    FS = sp and {"x": f"{ft} {sp[fav]['point']:+g}", "d": sp[fav]["price"], "g": {"k": "spr", "side": fav, "point": sp[fav]["point"]}, "team": ft}
    DS = sp and {"x": f"{dt} {sp[dog]['point']:+g}", "d": sp[dog]["price"], "g": {"k": "spr", "side": dog, "point": sp[dog]["point"]}, "team": dt}
    O = t and {"x": f"Over {t['line']:g} total points", "d": t["over"], "g": {"k": "tot", "side": "over", "line": t["line"]}}
    U = t and {"x": f"Under {t['line']:g} total points", "d": t["under"], "g": {"k": "tot", "side": "under", "line": t["line"]}}
    return [(f"{nick} roll", [FS, O]), ("Shootout", [W, O]), ("Grind it out", [U, DS, W]), ("Defensive battle", [W, U])]


def sgp_cards(games, now, props):
    def fams():
        top = [g for g in games if t(g["start"]) - now < timedelta(hours=48) and (n_big(g) or g["lk"] in RANK)]
        top.sort(key=lambda g: g["start"])
        top.sort(key=hot, reverse=True)
        soc = [g for g in top[:4] if g["lk"] in PROPL]
        soc.sort(key=hot, reverse=True)
        sau = [g for g in games if g["lk"] == "soccer_saudi_arabia_pro_league" and re.search("nassr", g["home"] + " " + g["away"], re.I)
               and t(g["start"]) - now < timedelta(hours=48)][:1]
        nfl = sorted([g for g in games if g["lk"] == "americanfootball_nfl" and t(g["start"]) - now < timedelta(hours=24)],
                     key=lambda g: g["start"])
        return [("soccer", soc[:2]), ("saudi", sau), ("nfl", nfl[:2])]
    cards = []
    for fam, gs in fams():
        for g in gs:
            p = props(g)
            if not p:
                continue
            ideas = nfl_ideas(g, p) if fam == "nfl" else soccer_ideas(g, p, fam == "saudi")
            ideas = [(n, legs) for n, legs in ideas if all(l and l.get("d") and 1 < l["d"] <= MAX_DEC for l in legs)]
            if not ideas:
                continue
            name, legs = min(ideas, key=lambda i: math.prod(l["d"] for l in i[1]))
            price = math.prod(l["d"] for l in legs)
            cards.append({"type": "sgp", "title": name, "id": g["id"], "sport": g["lk"], "home": g["home"], "away": g["away"],
                          "start": g["start"], "units": 1, "odds_decimal": round(price, 2), "odds_american": american(price),
                          "legs": [{**l, "d": round(l["d"], 3), "odds_american": american(l["d"])} for l in legs]})
            break
    return cards


def card(kind, title, legs):
    price = math.prod(l["dec"] for l in legs)
    return {"type": kind, "title": title, "legs": legs, "odds_decimal": round(price, 2), "odds_american": american(price), "units": 1}


def build(sched, odds, now, props=None):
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
    if props:
        cards += sgp_cards(games, now, props)
    return cards


def main():
    now = datetime.now(timezone.utc)
    # Locked means locked: if today's parlays were already built (GitHub can run the job late or twice),
    # keep them, so the site and the track record always show the same parlays.
    old = {}
    try:
        old = json.load(open(OUT))
    except (OSError, ValueError):
        pass
    if old.get("date") == now.astimezone(ET).date().isoformat() and old.get("cards"):
        print("Today's parlays are already locked; keeping them.")
        return
    sched = json.load(open(os.path.join(ROOT, "data", "sports.json")))
    odds = (get_json(f"{SITE}/api/live") or {}).get("odds") or {}
    def props(g):
        try:
            return get_json(f"{SITE}/api/props?sport={g['lk']}&event={g['id']}").get("props")
        except Exception as e:
            print("props failed", g["id"], e, file=sys.stderr)
            return None
    cards = build(sched, odds, now, props)
    out = {"date": now.astimezone(ET).date().isoformat(), "generated_at": now.isoformat(timespec="seconds"), "cards": cards,
           "note": "Built automatically once a day from the market favorites on the board. Not Swami Ji picks."}
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
