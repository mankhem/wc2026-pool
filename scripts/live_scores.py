"""Add soccer live scores and recent results from football-data.org (free plan) to data/sports.json.

Free plan: Serie A, Premier League, La Liga, Champions League (and more), 10 requests a minute.
Scores on the free plan can be a few minutes behind. Uses 1 request per run. Needs FOOTBALL_DATA_TOKEN.
Never touches The Odds API, so it costs the picks bot nothing.
"""
import json
import os
import re
import sys
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone

TOKEN = os.environ.get("FOOTBALL_DATA_TOKEN", "").strip()
OUT = os.path.join(os.path.dirname(__file__), "..", "data", "sports.json")
COMPS = {"SA": ("soccer_italy_serie_a", "Serie A"), "PL": ("soccer_epl", "Premier League"),
         "PD": ("soccer_spain_la_liga", "La Liga"), "CL": ("soccer_uefa_champs_league", "Champions League")}
STATUS = {"IN_PLAY": "live", "PAUSED": "live", "FINISHED": "final", "AWARDED": "final"}
STOP = {"fc", "cf", "ac", "as", "ss", "ssc", "sc", "afc", "cd", "rc", "ud", "rcd", "de", "la", "real", "club", "calcio",
        "the", "and", "hotspur", "united", "city", "albion", "hove", "wanderers", "1907", "1909", "1913"}


def words(name):
    n = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return {w for w in re.findall(r"[a-z0-9]+", n) if w not in STOP and len(w) > 1} or set(re.findall(r"[a-z0-9]+", n))


def same_team(a, b):
    # "Inter Milan" vs "FC Internazionale Milano": compare the first 4 letters of each word
    return bool({w[:4] for w in words(a)} & {w[:4] for w in words(b)})


def fetch():
    today = datetime.now(timezone.utc).date()
    url = ("https://api.football-data.org/v4/matches?competitions=" + ",".join(COMPS)
           + f"&dateFrom={today - timedelta(days=2)}&dateTo={today + timedelta(days=1)}")
    req = urllib.request.Request(url, headers={"X-Auth-Token": TOKEN})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)["matches"]


def main():
    if not TOKEN:
        print("FOOTBALL_DATA_TOKEN not set, skipping live scores", file=sys.stderr)
        return
    data = json.load(open(OUT))
    by_key = {s["key"]: s for s in data.get("sports", [])}
    changed = False
    for m in fetch():
        comp = COMPS.get(m["competition"]["code"])
        status = STATUS.get(m["status"])
        if not comp or not status:
            continue
        key, title = comp
        sport = by_key.setdefault(key, {"key": key, "title": title, "games": []})
        if sport not in data["sports"]:
            data["sports"].append(sport)
        home, away = m["homeTeam"]["name"] or "", m["awayTeam"]["name"] or ""
        ft = m["score"]["fullTime"]
        start = m["utcDate"]
        game = next((g for g in sport["games"] if same_team(g["home"], home) and same_team(g["away"], away)
                     and abs(datetime.fromisoformat(g["start"].replace("Z", "+00:00"))
                             - datetime.fromisoformat(start.replace("Z", "+00:00"))) < timedelta(hours=3)), None)
        if game is None:
            game = {"id": f"fd{m['id']}", "start": start, "home": m["homeTeam"].get("shortName") or home,
                    "away": m["awayTeam"].get("shortName") or away, "ml": None}
            sport["games"].append(game)
        new = {"status": status, "detail": "HT" if m["status"] == "PAUSED" else "", "hs": None if ft["home"] is None else str(ft["home"]),
               "as": None if ft["away"] is None else str(ft["away"])}
        if any(game.get(k) != v for k, v in new.items()):
            game.update(new)
            changed = True
    for s in data["sports"]:
        s["games"].sort(key=lambda g: g["start"])
    if changed:
        data["scores_updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with open(OUT, "w") as f:
            json.dump(data, f, separators=(",", ":"))
    print("changed" if changed else "no change", file=sys.stderr)


if __name__ == "__main__":
    main()
