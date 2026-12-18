"""Separate public track record for the NBA Parlay of the Day (data/parlay-record.json).

Runs right after scripts/nba_parlay.py in .github/workflows/nba-parlay.yml:
  1. adds today's parlay (data/nba-parlay.json) to the record as "pending",
  2. grades every pending parlay whose games are over, from The Odds API scores endpoint
     (2 credits, only called when something is waiting to be graded).

A parlay wins only if every leg wins. A pushed leg drops out and the price is worked out
from the legs that are left; if every leg pushes, the parlay is a push. Profit is in units
at the stake the parlay was posted with (0.25 units).

    ODDS_API_KEY=... python scripts/parlay_record.py
"""
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
TODAY = os.path.join(ROOT, "data", "nba-parlay.json")
OUT = os.path.join(ROOT, "data", "parlay-record.json")
SPORT = "basketball_nba"
KEY = os.environ.get("ODDS_API_KEY", "").strip()
GAME_HOURS = 3.5   # a game is treated as over this long after tip-off


def t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def american(d):
    return f"+{round((d - 1) * 100)}" if d >= 2 else f"{round(-100 / (d - 1))}"


def dec(leg):
    if leg.get("odds_decimal"):
        return float(leg["odds_decimal"])
    a = float(str(leg["odds_american"]).replace("+", ""))
    return 1 + a / 100 if a > 0 else 1 + 100 / abs(a)


def grade_leg(leg, home, away, hs, as_):
    """win / loss / push for one leg, from the final score."""
    pick, market = leg["pick"], leg.get("market", "")
    cmp = lambda x, y: "win" if x > y else "loss" if x < y else "push"
    m = re.match(r"(Over|Under)\s+([\d.]+)", pick)
    if market == "totals" or m:
        line, tot = float(m.group(2)), hs + as_
        return cmp(tot, line) if m.group(1) == "Over" else cmp(line, tot)
    team = re.sub(r"\s+(ML|[-+][\d.]+)$", "", pick)
    mine, theirs = (hs, as_) if team == home else (as_, hs) if team == away else (None, None)
    if mine is None:
        return None
    m = re.search(r"([-+][\d.]+)$", pick)
    if market == "spreads" and m:
        return cmp(mine + float(m.group(1)), theirs)
    return cmp(mine, theirs)


def settle(p):
    res = [l.get("result") for l in p["legs"]]
    if any(r is None for r in res):
        return
    if "loss" in res:
        p["result"], p["profit"] = "loss", -p["units"]
    elif all(r == "push" for r in res):
        p["result"], p["profit"] = "push", 0.0
    else:
        price = math.prod(dec(l) for l in p["legs"] if l["result"] == "win")
        p["result"], p["profit"] = "win", round(p["units"] * (price - 1), 2)
        if any(r == "push" for r in res):
            p["graded_odds_american"] = american(price)


def fetch_scores():
    url = f"https://api.the-odds-api.com/v4/sports/{SPORT}/scores?" + urllib.parse.urlencode(
        {"apiKey": KEY, "daysFrom": 3, "dateFormat": "iso"})
    with urllib.request.urlopen(url, timeout=30) as r:
        print("scores credits left:", r.headers.get("x-requests-remaining"), file=sys.stderr)
        return json.load(r)


def main():
    rec = load(OUT, {"parlays": []})
    parlays = rec.setdefault("parlays", [])
    now = datetime.now(timezone.utc)

    # 1. Add today's parlay (once).
    today = load(TODAY, {})
    if today.get("available") and len(today.get("legs") or []) >= 2:
        key = (today["date"], tuple(l["pick"] for l in today["legs"]))
        if not any((p["date"], tuple(l["pick"] for l in p["legs"])) == key for p in parlays):
            parlays.append({
                "date": today["date"], "book": today.get("book", ""), "odds_american": today["odds_american"],
                "odds_decimal": today.get("odds_decimal"), "units": today.get("units", 0.25), "result": "pending",
                "profit": None,
                "legs": [{k: l.get(k) for k in ("game", "market", "pick", "odds_american", "odds_decimal", "start")}
                         for l in today["legs"]],
            })
            print("Added parlay of", today["date"])

    # 2. Grade pending parlays whose games are over.
    due = [p for p in parlays if p["result"] == "pending" and all(
        l.get("start") and now > t(l["start"]) + timedelta(hours=GAME_HOURS) for l in p["legs"])]
    if due and KEY:
        try:
            events = fetch_scores()
        except Exception as e:   # leave them pending and try again tomorrow
            print("Scores not available:", e, file=sys.stderr)
            events = []
        for p in due:
            for l in p["legs"]:
                if l.get("result"):
                    continue
                away, home = l["game"].split(" @ ")
                e = next((e for e in events if e.get("completed") and e["home_team"] == home
                          and e["away_team"] == away and abs(t(e["commence_time"]) - t(l["start"])) < timedelta(hours=12)), None)
                if not e:
                    continue
                sc = {s["name"]: int(s["score"]) for s in e.get("scores") or []}
                if home not in sc or away not in sc:
                    continue
                l["final"] = f"{away} {sc[away]} @ {home} {sc[home]}"
                l["result"] = grade_leg(l, home, away, sc[home], sc[away])
            settle(p)
            if p["result"] != "pending":
                print("Graded parlay of", p["date"], p["result"], p["profit"])

    # 3. Summary.
    parlays.sort(key=lambda p: p["date"], reverse=True)
    done = [p for p in parlays if p["result"] in ("win", "loss", "push")]
    staked = sum(p["units"] for p in done if p["result"] != "push")
    profit = round(sum(p["profit"] or 0 for p in done), 2)
    rec["summary"] = {
        "parlays": len(done), "wins": sum(p["result"] == "win" for p in done),
        "losses": sum(p["result"] == "loss" for p in done), "pushes": sum(p["result"] == "push" for p in done),
        "pending": len(parlays) - len(done), "units": profit, "roi": round(profit / staked, 4) if staked else 0,
        "staked": round(staked, 2),
    }
    rec["updated"] = now.isoformat(timespec="seconds")
    rec["note"] = ("NBA Parlay of the Day, graded after the games. Kept separate from the picks record. "
                   "Profit is in units at the posted stake.")
    with open(OUT, "w") as f:
        json.dump(rec, f, indent=1)
    print(json.dumps(rec["summary"]))


if __name__ == "__main__":
    main()
