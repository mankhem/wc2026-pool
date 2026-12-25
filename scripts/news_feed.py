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
    ("CBS Sports", "NHL", "https://www.cbssports.com/rss/headlines/nhl/"),
    ("CBS Sports", "MLB", "https://www.cbssports.com/rss/headlines/mlb/"),
    ("CBS Sports", "College Basketball", "https://www.cbssports.com/rss/headlines/college-basketball/"),
    ("CBS Sports", "College Football", "https://www.cbssports.com/rss/headlines/college-football/"),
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


# Feeds that mix sports ("Sports") are sorted by the story's address first, then by names in the headline,
# so the site can group athlete news by sport. Anything unclear stays under "Sports" (shown as "Other").
IN_LINK = [
    ("College Basketball", r"college-basketball|ncaa-?basketball|ncaab|march-madness"), ("College Football", r"college-football|ncaa-?football|ncaaf"),
    ("NFL", r"/nfl|/football/"), ("NBA", r"/nba|/basketball/"), ("NHL", r"/nhl|/hockey/"), ("MLB", r"/mlb|/baseball/"),
    ("Soccer", r"/soccer|world-cup|premier-league"), ("MMA", r"/mma|/ufc"), ("Boxing", r"/boxing"),
    ("Tennis", r"/tennis"), ("Cricket", r"/cricket"), ("Golf", r"/golf"),
]
IN_TITLE = [
    ("College Basketball", r"college basketball|\bNCAA tournament\b"), ("College Football", r"college football|\bCFP\b|\bbowl game\b|transfer portal|heisman"),
    ("MMA", r"\bUFC\b|\bMMA\b|\bPFL\b|octagon"), ("Boxing", r"\bboxing\b|\bboxer\b|heavyweight|\bWBC\b|\bIBF\b|Jake Paul|Canelo|Tyson Fury"),
    ("NBA", r"\bNBA\b|\b(Lakers|Celtics|Warriors|Knicks|Nets|76ers|Sixers|Bucks|Bulls|Cavaliers|Cavs|Pistons|Pacers|Hawks|Heat|Hornets|Magic|Wizards|Nuggets|Timberwolves|Thunder|Trail Blazers|Blazers|Jazz|Mavericks|Mavs|Rockets|Grizzlies|Pelicans|Spurs|Suns|Clippers|Raptors)\b|LeBron|Wembanyama|Doncic|Giannis|Anthony Edwards|Steph(en)? Curry|Kevin Durant|Tatum"),
    ("NFL", r"\bNFL\b|\bSuper Bowl\b|quarterback|\bQB\b|\b(Cowboys|Eagles|Commanders|Packers|Bears|Vikings|Lions|49ers|Niners|Seahawks|Rams|Buccaneers|Bucs|Saints|Falcons|Chiefs|Raiders|Chargers|Broncos|Bills|Dolphins|Patriots|Steelers|Ravens|Browns|Bengals|Texans|Colts|Jaguars|Titans)\b|Mahomes"),
    ("NHL", r"\bNHL\b|Stanley Cup|\b(Bruins|Maple Leafs|Canadiens|Red Wings|Blackhawks|Penguins|Flyers|Capitals|Islanders|Oilers|Flames|Canucks|Avalanche|Golden Knights|Sabres|Predators|Canes|Hurricanes|Kraken)\b|McDavid|Ovechkin"),
    ("MLB", r"\bMLB\b|World Series|\b(Yankees|Dodgers|Red Sox|Cubs|Mets|Phillies|Astros|Braves|Padres|Blue Jays|Orioles|Mariners|Guardians|Twins|White Sox|Brewers|Pirates|Nationals|Marlins|Diamondbacks|Rockies|Athletics)\b|Ohtani|Aaron Judge|pitcher"),
    ("Soccer", r"\bsoccer\b|\bSoccer\b|\bFIFA\b|\bUEFA\b|World Cup|Premier League|Champions League|La Liga|Serie A|Bundesliga|\bMLS\b|\b(Arsenal|Chelsea|Liverpool|Tottenham|Everton|Barcelona|Real Madrid|Juventus|Napoli|Bayern|Dortmund|PSG|Manchester (United|City)|Man (Utd|United|City))\b|Messi|Ronaldo|Mbapp"),
    ("Tennis", r"\btennis\b|\bATP\b|\bWTA\b|Wimbledon|Djokovic|Alcaraz|Sinner\b"), ("Cricket", r"\bcricket\b|\bIPL\b|Test match|the Ashes"),
    ("Golf", r"\bgolf\b|\bPGA\b|Ryder Cup|Tiger Woods|Scheffler|McIlroy"),
]


def sport_of(sport, link, title):
    if sport != "Sports":
        return sport
    for where, rules in ((link, IN_LINK), (title, IN_TITLE)):
        for name, rx in rules:
            if re.search(rx, where, re.I if rules is IN_LINK else 0):
                return name
    return "Sports"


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
        out.append({"title": title[:200], "link": link, "source": source, "sport": sport_of(sport, link, title), "date": when, "tag": tag(title)})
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
    seen, keep, per, by_sport = set(), [], {}, {}
    for it in sorted(items, key=lambda x: x["date"] or "", reverse=True):
        k = it["title"].lower()
        # Caps are per sport, so a busy NFL day can't push hockey or tennis out.
        who = (it["source"], it["sport"])
        if k in seen or per.get(who, 0) >= (INSIDER_CAP if it["source"] in INSIDERS else 12) or by_sport.get(it["sport"], 0) >= 30:
            continue
        seen.add(k)
        per[who] = per.get(who, 0) + 1
        by_sport[it["sport"]] = by_sport.get(it["sport"], 0) + 1
        keep.append(it)
    with open(OUT, "w") as f:
        json.dump({"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": keep[:240]}, f, separators=(",", ":"))


if __name__ == "__main__":
    main()
