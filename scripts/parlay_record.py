"""Separate public track records for the daily parlays (data/parlay-record.json), one per type:
  nba          NBA Parlay of the Day (data/nba-parlay.json, scripts/nba_parlay.py)
  auto-soccer  Auto parlay · big soccer games   (data/daily-parlays.json, scripts/daily_parlays.py)
  auto-us      Auto parlay · US sports favorites (same file)
  sgp          Same-game parlay of the day, one per sport (same file); only legs a final score can settle

Runs after those scripts in .github/workflows/nba-parlay.yml:
  1. adds today's parlays to the record as "pending",
  2. grades every pending parlay whose games are over, from The Odds API scores endpoint
     (2 credits per sport, only for sports that have a leg waiting to be graded).

A parlay wins only if every leg wins. A pushed leg drops out and the price is worked out
from the legs that are left; if every leg pushes, the parlay is a push. Profit is in units
at the stake the parlay was posted with (NBA 0.25 units, Auto parlays 1 unit).
A soccer "to win" leg loses on a draw.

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
DAILY = os.path.join(ROOT, "data", "daily-parlays.json")
TITLES = {"nba": "NBA Parlay of the Day", "auto-soccer": "Auto parlay · big soccer games", "auto-us": "Auto parlay · US sports favorites",
          "sgp": "Same-game parlay of the day"}
OUT = os.path.join(ROOT, "data", "parlay-record.json")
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
    g = leg.get("g")
    if g:   # same-game parlay legs carry how to grade them
        if g["k"] == "tot":
            return cmp(hs + as_, g["line"]) if g["side"] == "over" else cmp(g["line"], hs + as_)
        if g["k"] == "btts":
            return "win" if ((hs > 0 and as_ > 0) == (g["v"] == "yes")) else "loss"
        mine, theirs = (hs, as_) if g["side"] == "home" else (as_, hs)
        if g["k"] == "spr":
            return cmp(mine + g["point"], theirs)
        r = cmp(mine, theirs)
        return "loss" if r == "push" and str(leg.get("sport", "")).startswith("soccer") else r
    m = re.match(r"(Over|Under)\s+([\d.]+)", pick)
    if market == "totals" or m:
        line, tot = float(m.group(2)), hs + as_
        return cmp(tot, line) if m.group(1) == "Over" else cmp(line, tot)
    team = re.sub(r"\s+(ML|to win|[-+][\d.]+)$", "", pick)
    mine, theirs = (hs, as_) if team == home else (as_, hs) if team == away else (None, None)
    if mine is None:
        return None
    m = re.search(r"([-+][\d.]+)$", pick)
    if market == "spreads" and m:
        return cmp(mine + float(m.group(1)), theirs)
    r = cmp(mine, theirs)
    return "loss" if r == "push" and str(leg.get("sport", "")).startswith("soccer") else r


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


def fetch_scores(sport):
    url = f"https://api.the-odds-api.com/v4/sports/{sport}/scores?" + urllib.parse.urlencode(
        {"apiKey": KEY, "daysFrom": 3, "dateFormat": "iso"})
    with urllib.request.urlopen(url, timeout=30) as r:
        print("scores credits left:", r.headers.get("x-requests-remaining"), file=sys.stderr)
        return json.load(r)


def main():
    rec = load(OUT, {"parlays": []})
    parlays = rec.setdefault("parlays", [])
    now = datetime.now(timezone.utc)

    for p in parlays:
        p.setdefault("type", "nba")

    def add(kind, date, src, legs):
        key = (kind, date, src.get("id"))
        if any((p["type"], p["date"], p.get("id")) == key for p in parlays):
            return
        parlays.append({
            "type": kind, "date": date, **({"id": src["id"], "title": src["title"]} if src.get("id") else {}), "book": src.get("book", ""), "odds_american": src["odds_american"],
            "odds_decimal": src.get("odds_decimal"), "units": src.get("units", 1), "result": "pending", "profit": None,
            "legs": legs})
        print("Added", kind, "parlay of", date)

    # 1. Add today's parlays (once per type and day).
    today = load(TODAY, {})
    if today.get("available") and len(today.get("legs") or []) >= 2:
        add("nba", today["date"], {**today, "units": today.get("units", 0.25)}, [
            {**{k: l.get(k) for k in ("game", "market", "pick", "odds_american", "odds_decimal", "start")},
             "id": l.get("game_id"), "sport": "basketball_nba"} for l in today["legs"]])
    daily = load(DAILY, {})
    for c in daily.get("cards") or []:
        if c.get("type") == "sgp" and len(c.get("legs") or []) >= 2:
            add("sgp", daily["date"], c, [
                {"id": c["id"], "sport": c["sport"], "game": f'{c["away"]} @ {c["home"]}', "market": "sgp", "pick": l["x"],
                 "g": l["g"], "odds_american": l["odds_american"], "odds_decimal": l["d"], "start": c["start"]} for l in c["legs"]])
        elif c.get("type") in TITLES and len(c.get("legs") or []) >= 2:
            add(c["type"], daily["date"], c, [
                {"id": l["id"], "sport": l["sport"], "game": f'{l["away"]} @ {l["home"]}', "market": "h2h",
                 "pick": l["pick"], "odds_american": l["odds_american"], "odds_decimal": l["dec"], "start": l["start"]}
                for l in c["legs"]])

    # 2. Grade pending parlays whose games are over.
    due = [p for p in parlays if p["result"] == "pending" and all(
        l.get("start") and now > t(l["start"]) + timedelta(hours=GAME_HOURS) for l in p["legs"])]
    if due and KEY:
        events = []
        for sport in sorted({l.get("sport") or "basketball_nba" for p in due for l in p["legs"] if not l.get("result")}):
            try:
                events += fetch_scores(sport)
            except Exception as e:   # leave them pending and try again tomorrow
                print("Scores not available for", sport, e, file=sys.stderr)
        for p in due:
            for l in p["legs"]:
                if l.get("result"):
                    continue
                away, home = l["game"].split(" @ ")
                e = next((e for e in events if e.get("completed") and (e["id"] == l.get("id") or (
                    e["home_team"] == home and e["away_team"] == away
                    and abs(t(e["commence_time"]) - t(l["start"])) < timedelta(hours=12)))), None)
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

    # 3. Summary, one per type.
    parlays.sort(key=lambda p: p["date"], reverse=True)

    def summary(ps):
        done = [p for p in ps if p["result"] in ("win", "loss", "push")]
        staked = sum(p["units"] for p in done if p["result"] != "push")
        profit = round(sum(p["profit"] or 0 for p in done), 2)
        return {"parlays": len(done), "wins": sum(p["result"] == "win" for p in done),
                "losses": sum(p["result"] == "loss" for p in done), "pushes": sum(p["result"] == "push" for p in done),
                "pending": len(ps) - len(done), "units": profit, "roi": round(profit / staked, 4) if staked else 0,
                "staked": round(staked, 2)}
    rec["types"] = [{"type": k, "title": v, "started": min((p["date"] for p in parlays if p["type"] == k), default=None),
                     "summary": summary([p for p in parlays if p["type"] == k])} for k, v in TITLES.items()]
    rec["summary"] = summary([p for p in parlays if p["type"] == "nba"])   # kept for older pages
    rec["updated"] = now.isoformat(timespec="seconds")
    rec["note"] = ("Daily parlays, graded after the games, one record per type. Kept separate from the picks record. "
                   "Profit is in units at the posted stake.")
    with open(OUT, "w") as f:
        json.dump(rec, f, indent=1)
    print(json.dumps(rec["types"]))


if __name__ == "__main__":
    main()
