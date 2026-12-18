"""NBA Parlay of the Day for the Swami Ji website. Standalone: Python 3.10+, needs only `requests`.

Same method as the picks bot: fair line = Pinnacle (fallback LowVig, BetOnline) with the margin
removed; legs at one book, one per game; every +EV leg up to 4, topped up to 2 with legs that are
at most 1% under fair. Owner rules: every leg is plus money (+100 or longer, no laying odds), and
all games are on the same day (US Eastern). Writes a JSON file the site can render.

Usage:  ODDS_API_KEY=... python nba_parlay.py out/nba-parlay.json
        python nba_parlay.py out/nba-parlay.json --sample sample_events.json   (no key, test data)
Cost:   6 Odds API credits per run (h2h, spreads, totals x us, eu). Run once a day, e.g. 11:00 AST.
"""
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

SPORT = "basketball_nba"
SHARP = ["pinnacle", "lowvig", "betonlineag"]
BOOKS = ["draftkings", "fanduel", "betmgm", "williamhill_us", "espnbet", "betrivers",
         "fanatics", "bovada", "betonlineag", "mybookieag"]
MIN_ODDS, MAX_ODDS = 2.0, 3.5   # 2.0 = +100: plus-money legs only, no laying odds (-)
MIN_LEGS, MAX_LEGS, MIN_LEG_EV = 2, 4, -0.01
HOURS_AHEAD, MAX_SHARP_AGE_MIN = 16, 60
DAY_TZ = ZoneInfo("America/New_York")   # all legs must be played on the same day here
UNITS = 0.25


def t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def american(d):
    return f"+{round((d - 1) * 100)}" if d >= 2 else f"{round(-100 / (d - 1))}"


def fetch(key):
    r = requests.get(f"https://api.the-odds-api.com/v4/sports/{SPORT}/odds", timeout=20, params=dict(
        apiKey=key.strip(), regions="us,eu", markets="h2h,spreads,totals", oddsFormat="decimal"))
    if r.status_code >= 400:
        raise SystemExit(f"Odds API HTTP {r.status_code}: {r.json().get('message', '') if r.content else ''}")
    return r.json()


def label(market, name, point, home, away):
    if market == "h2h":
        return f"{name} ML"
    if market == "spreads":
        return f"{name} {point:+g}"
    return f"{name} {point:g}"


def legs_by_book(events, now):
    out = {}
    for e in events:
        start = t(e["commence_time"])
        if start <= now or start > now + timedelta(hours=HOURS_AHEAD):
            continue
        books = {b["key"]: b for b in e.get("bookmakers", [])}
        for mk in ("h2h", "spreads", "totals"):
            fair, sharp = None, None
            for sk in SHARP:
                m = next((m for m in books.get(sk, {}).get("markets", []) if m["key"] == mk), None)
                if m and len(m["outcomes"]) >= 2:
                    if now - t(books[sk]["last_update"]) > timedelta(minutes=MAX_SHARP_AGE_MIN):
                        break
                    tot = sum(1 / o["price"] for o in m["outcomes"])
                    fair = {(o["name"], o.get("point")): (1 / o["price"]) / tot for o in m["outcomes"]}
                    sharp = sk
                    break
            if not fair:
                continue
            for bk in BOOKS:
                if bk == sharp or bk not in books:
                    continue
                m = next((m for m in books[bk].get("markets", []) if m["key"] == mk), None)
                for o in (m or {}).get("outcomes", []):
                    p = fair.get((o["name"], o.get("point")))
                    if p is None or not (MIN_ODDS <= o["price"] <= MAX_ODDS):
                        continue
                    ev = p * o["price"] - 1
                    if ev < MIN_LEG_EV:
                        continue
                    out.setdefault(bk, []).append(dict(
                        game_id=e["id"], game=f"{e['away_team']} @ {e['home_team']}", start=e["commence_time"],
                        market=mk, pick=label(mk, o["name"], o.get("point"), e["home_team"], e["away_team"]),
                        odds_decimal=o["price"], odds_american=american(o["price"]),
                        fair_american=american(1 / p), edge_pct=round(ev * 100, 1), _p=p, _book=books[bk]["title"]))
    return out


def build(events, now=None):
    now = now or datetime.now(timezone.utc)
    best = None
    groups = {}
    for bk, cs in legs_by_book(events, now).items():
        for c in cs:
            groups.setdefault((bk, t(c["start"]).astimezone(DAY_TZ).date()), []).append(c)
    for (bk, _day), cs in groups.items():
        legs, games = [], set()
        for c in sorted(cs, key=lambda c: c["edge_pct"], reverse=True):
            if c["game_id"] in games:
                continue
            if len(legs) >= MAX_LEGS or (c["edge_pct"] < 0 and len(legs) >= MIN_LEGS):
                break
            legs.append(c)
            games.add(c["game_id"])
        if len(legs) < MIN_LEGS:
            continue
        price = math.prod(c["odds_decimal"] for c in legs)
        edge = math.prod(c["_p"] for c in legs) * price - 1
        if best is None or edge > best[2]:
            best = (legs, price, edge, legs[0]["_book"])
    if not best:
        return {"date": now.date().isoformat(), "available": False, "generated_at": now.isoformat(timespec="seconds"),
                "message": "No NBA parlay today: not enough plus-money legs on the same day priced close to fair at one book."}
    legs, price, edge, book = best
    note = ("Every leg is priced at or better than the sharp market." if edge >= 0 else
            "Legs are the closest to fair on today's board; this is a fun play, not a value bet.")
    return {
        "title": "NBA Parlay of the Day", "brand": "Swami Ji Sports Edge", "available": True,
        "date": now.date().isoformat(), "generated_at": now.isoformat(timespec="seconds"),
        "book": book, "legs_count": len(legs), "odds_decimal": round(price, 2), "odds_american": american(price),
        "edge_pct": round(edge * 100, 1), "units": UNITS, "note": note + " Small stake only.",
        "legs": [{k: v for k, v in c.items() if not k.startswith("_")} for c in sorted(legs, key=lambda c: c["start"])],
        "disclaimer": "For entertainment. No guarantees. 21+. Bet responsibly.",
    }


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "nba-parlay.json"
    if "--sample" in sys.argv:
        data = json.load(open(sys.argv[sys.argv.index("--sample") + 1]))
        result = build(data["events"], now=t(data["now"]))
    else:
        result = build(fetch(os.environ["ODDS_API_KEY"]))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    json.dump(result, open(out, "w"), indent=2)
    print(json.dumps(result, indent=2))
