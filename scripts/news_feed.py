"""Athlete news headlines from public sports RSS feeds -> data/athlete-news.json.

Only the headline, the link to the original article, the source name and the time are kept,
so every story is read on the publisher's own site. Runs at most once an hour.
"""
import html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

OUT = os.path.join(os.path.dirname(__file__), "..", "data", "athlete-news.json")
FEEDS = [
    ("Yahoo Sports", "NFL", "https://sports.yahoo.com/nfl/rss/"),
    ("Yahoo Sports", "NBA", "https://sports.yahoo.com/nba/rss/"),
    ("Yahoo Sports", "NHL", "https://sports.yahoo.com/nhl/rss/"),
    ("Yahoo Sports", "MLB", "https://sports.yahoo.com/mlb/rss/"),
    ("Yahoo Sports", "Soccer", "https://sports.yahoo.com/soccer/rss/"),
    ("CBS Sports", "NFL", "https://www.cbssports.com/rss/headlines/nfl/"),
    ("CBS Sports", "NBA", "https://www.cbssports.com/rss/headlines/nba/"),
    ("BBC Sport", "Soccer", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("BBC Sport", "Tennis", "https://feeds.bbci.co.uk/sport/tennis/rss.xml"),
    ("BBC Sport", "Boxing", "https://feeds.bbci.co.uk/sport/boxing/rss.xml"),
    ("BBC Sport", "MMA", "https://feeds.bbci.co.uk/sport/mixed-martial-arts/rss.xml"),
    ("BBC Sport", "Cricket", "https://feeds.bbci.co.uk/sport/cricket/rss.xml"),
    ("Sky Sports", "Soccer", "https://www.skysports.com/rss/12040"),
    ("RotoWire", "NFL", "https://www.rotowire.com/rss/news.php?sport=NFL"),
    ("RotoWire", "NBA", "https://www.rotowire.com/rss/news.php?sport=NBA"),
    ("RotoWire", "NHL", "https://www.rotowire.com/rss/news.php?sport=NHL"),
    ("RotoWire", "MLB", "https://www.rotowire.com/rss/news.php?sport=MLB"),
    ("RotoWire", "Soccer", "https://www.rotowire.com/rss/news.php?sport=SOCCER"),
    ("Larry Brown Sports", "Sports", "https://larrybrownsports.com/feed/"),
    ("Bleacher Report", "Sports", "https://feeds.bleacherreport.com/articles"),
    ("FanSided", "Sports", "https://fansided.com/feed/"),
]
# NBA insiders on X. X has no free feed, so these search Google News for stories from the last
# two days that cite each reporter. At most INSIDER_CAP headlines per reporter.
INSIDERS = ["Shams Charania", "Marc Stein", "Chris Haynes", "Brian Windhorst", "Tim Bontemps"]
INSIDER_CAP = 6
FEEDS += [(n, "NBA", "https://news.google.com/rss/search?q=%22" + n.replace(" ", "+") + "%22+when:2d&hl=en-US&gl=US&ceid=US:en") for n in INSIDERS]
# Betting promos, picks and TV listings from other sites are left out.
SKIP = re.compile(r"\bpicks?\b|odds|parlay|best bets?|prediction|sportsbook|promo|bonus|polymarket|kalshi|bet ?365|draft ?kings|fan ?duel|betmgm|caesars|bovada|pinnacle|betrivers|espn ?bet|hard ?rock bet|fanatics sportsbook|william hill|paddy power|betfair|betway|where to watch|how to watch|live stream|\bDFS\b|fantasy", re.I)
TAGS = [
    ("Injury", r"injur|out for|ruled out|sidelined|surgery|torn|sprain|strain|concussion|hamstring|\bACL\b|day-to-day|questionable|doubtful|setback|fitness"),
    ("Transfer", r"transfer|joins|signs for|loan|bid for|move to|swap"),
    ("Contract", r"contract|extension|re-sign|signs|deal|agree|free agen|waive|released"),
    ("Trade", r"\btrade|traded|acquire"),
    ("Retirement", r"retire|hangs up|calls time|final season|last game|farewell"),
    ("Suspension", r"suspend|ban\b|banned"),
    ("Coach", r"sacked|fired|appointed|hires|manager|head coach"),
]


def tag(title):
    for name, rx in TAGS:
        if re.search(rx, title, re.I):
            return name
    return "News"


def fetch(source, sport, url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; sports-headlines/1.0)", "Accept": "application/rss+xml, application/xml, text/xml"})
    with urllib.request.urlopen(req, timeout=20) as r:
        root = ET.fromstring(r.read())
    out = []
    for it in root.iter("item"):
        title = html.unescape(it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        if not title or not link.startswith("https://") or SKIP.search(title):
            continue
        try:
            when = parsedate_to_datetime(it.findtext("pubDate")).astimezone(timezone.utc).isoformat(timespec="seconds")
        except Exception:
            when = None
        out.append({"title": title[:200], "link": link, "source": source, "sport": sport, "date": when, "tag": tag(title)})
    return out


def main():
    try:
        old = json.load(open(OUT))
        if datetime.now(timezone.utc) - datetime.fromisoformat(old["updated"]) < timedelta(minutes=55):
            print("news fresh, skipping", file=sys.stderr)
            return
    except Exception:
        pass
    items = []
    for f in FEEDS:
        try:
            items += fetch(*f)
        except Exception as e:
            print(f"skip {f[2]}: {e}", file=sys.stderr)
    if not items:
        return
    seen, keep, per = set(), [], {}
    for it in sorted(items, key=lambda x: x["date"] or "", reverse=True):
        k = it["title"].lower()
        cap = INSIDER_CAP if it["source"] in INSIDERS else 30
        if k in seen or per.get(it["source"], 0) >= cap:  # keep a mix of sources
            continue
        seen.add(k)
        per[it["source"]] = per.get(it["source"], 0) + 1
        keep.append(it)
    with open(OUT, "w") as f:
        json.dump({"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": keep[:80]}, f, separators=(",", ":"))


if __name__ == "__main__":
    main()
