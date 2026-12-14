"""Copy the picks bot's latest picks.json from the private Discord #site-feed channel to data/picks.json.

The picks engine (private repo) posts picks.json as an attachment whenever approved picks or
results change. Needs DISCORD_TOKEN (same Swami Ji Sports Edge bot). Writes only on change.
"""
import json
import os
import sys
import urllib.request

API = "https://discord.com/api/v10"
TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()
CHANNEL = os.environ.get("SITE_FEED_CHANNEL", "site-feed")
OUT = os.path.join(os.path.dirname(__file__), "..", "data", "picks.json")
UA = "DiscordBot (https://github.com/mankhem/wc2026-pool, 1.0)"


def get(url, auth=True):
    h = {"User-Agent": UA}
    if auth:
        h["Authorization"] = f"Bot {TOKEN}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
        return r.read()


def main():
    if not TOKEN:
        print("no DISCORD_TOKEN, skipping", file=sys.stderr)
        return
    me = json.loads(get(f"{API}/users/@me"))
    ch = None
    for g in json.loads(get(f"{API}/users/@me/guilds")):
        ch = next((c for c in json.loads(get(f"{API}/guilds/{g['id']}/channels"))
                   if c.get("type") == 0 and c.get("name") == CHANNEL), None)
        if ch:
            break
    if not ch:
        print(f"no #{CHANNEL} channel yet", file=sys.stderr)
        return
    for m in json.loads(get(f"{API}/channels/{ch['id']}/messages?limit=20")):
        if m["author"]["id"] != me["id"]:
            continue
        att = next((a for a in m.get("attachments", []) if a.get("filename") == "picks.json"), None)
        if not att or att.get("size", 0) > 1_000_000:
            continue
        data = json.loads(get(att["url"], auth=False))
        if not isinstance(data, dict) or not isinstance(data.get("picks"), list):
            print("picks.json has an unexpected shape, skipping", file=sys.stderr)
            return
        new = json.dumps(data, indent=1, ensure_ascii=False)
        try:
            old = open(OUT).read()
        except FileNotFoundError:
            old = ""
        if new != old:
            open(OUT, "w").write(new)
            print("updated data/picks.json", data.get("version"))
        return
    print("no picks.json posted yet", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # never break the scores job
        print("site feed failed:", e, file=sys.stderr)
