"""Discord #requests channel <-> GitHub issues bridge.

Runs every few minutes from .github/workflows/discord-requests.yml. Uses only the
Python standard library and Discord's REST API, so it needs no server.

What it does each run:
  1. Finds (or creates) a private #requests channel in the server.
  2. Every new message there becomes a GitHub issue labelled `request` + `todo`.
     A reply to one of the bot's messages is added to that request instead.
  3. When Claude has a preview ready (label `preview-ready`), it posts the preview
     link in Discord. React ✅ (or reply with just ✅) to put it live, ❌ to cancel,
     or reply with changes.
  4. When Claude has a question (label `question`), it posts the question in Discord.

Labels are the only state: nothing is written to the repo, so no extra deploys.
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

DISCORD = "https://discord.com/api/v10"
GH = "https://api.github.com"

TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()
GH_TOKEN = os.environ["GITHUB_TOKEN"]
REPO = os.environ["GITHUB_REPOSITORY"]
CHANNEL_NAME = os.environ.get("REQUESTS_CHANNEL_NAME", "requests")
CHANNEL_ID = os.environ.get("REQUESTS_CHANNEL_ID", "").strip()
GUILD_ID = os.environ.get("GUILD_ID", "").strip()
PAGES_PROJECT = os.environ.get("PAGES_PROJECT", "swamiji-sports-edge")
LIVE_URL = os.environ.get("LIVE_URL", "https://www.swamijisportsedge.com")
# Optional: comma-separated Discord user IDs allowed to make requests. Empty = anyone
# who can see the (private) channel.
# Draft PR that Claude watches; a comment on it wakes Claude within seconds.
INBOX_PR = os.environ.get("INBOX_PR", "").strip()
ALLOWED = {x.strip() for x in os.environ.get("ALLOWED_USER_IDS", "").split(",") if x.strip()}

WORKING = "🔨"
SEEN = "👀"
OK = "✅"
CANCEL = "❌"
VIEW, SEND, EMBED, HISTORY, REACT = 1024, 2048, 16384, 65536, 64

LABELS = {
    "request": ("5865F2", "Came from the Discord #requests channel"),
    "todo": ("FBCA04", "Waiting for Claude to work on it"),
    "working": ("F9D0C4", "Claude is working on it (bot adds 🔨 in Discord)"),
    "preview-ready": ("0E8A16", "Claude finished; preview link not yet sent to Discord"),
    "awaiting-ok": ("1D76DB", "Preview sent; waiting for a ✅ in Discord"),
    "question": ("D876E3", "Claude asked something; not yet sent to Discord"),
    "waiting-answer": ("C5DEF5", "Question sent to Discord; waiting for a reply"),
    "live": ("2EA043", "Approved in Discord and merged"),
}


# ---------------------------------------------------------------- http helpers

def _req(method, url, headers, body=None, ok404=False):
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(4):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            text = e.read().decode(errors="replace")
            if e.code == 429 and attempt < 3:
                try:
                    wait = float(json.loads(text).get("retry_after", 2))
                except Exception:
                    wait = 2
                time.sleep(min(wait, 10) + 0.2)
                continue
            if e.code == 404 and ok404:
                return None
            raise RuntimeError(f"{method} {url} -> {e.code}: {text[:300]}") from None
    raise RuntimeError(f"{method} {url} kept rate-limiting")


def dc(method, path, body=None, ok404=False):
    return _req(method, DISCORD + path, {
        "Authorization": f"Bot {TOKEN}",
        "User-Agent": "DiscordBot (https://github.com/" + REPO + ", 1.0)",
    }, body, ok404)


def gh(method, path, body=None, ok404=False):
    return _req(method, GH + path, {
        "Authorization": f"Bearer {GH_TOKEN}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "discord-requests-bot",
    }, body, ok404)


def emoji(e):
    return urllib.parse.quote(e)


def say(channel, text, reply_to=None):
    body = {"content": text[:1990], "allowed_mentions": {"parse": []}}
    if reply_to:
        body["message_reference"] = {"message_id": reply_to, "fail_if_not_exists": False}
    return dc("POST", f"/channels/{channel}/messages", body)


def react(channel, msg_id, e):
    try:
        dc("PUT", f"/channels/{channel}/messages/{msg_id}/reactions/{emoji(e)}/@me")
    except RuntimeError as err:
        print("react failed:", err)


# ---------------------------------------------------------------- setup

def ensure_labels():
    have = {l["name"] for l in gh("GET", f"/repos/{REPO}/labels?per_page=100")}
    for name, (color, desc) in LABELS.items():
        if name not in have:
            gh("POST", f"/repos/{REPO}/labels", {"name": name, "color": color, "description": desc})


def find_channel(bot_id):
    global GUILD_ID
    if CHANNEL_ID:
        return CHANNEL_ID
    if not GUILD_ID:
        guilds = dc("GET", "/users/@me/guilds")
        if not guilds:
            sys.exit("The bot is not in any Discord server yet.")
        GUILD_ID = guilds[0]["id"]
    for ch in dc("GET", f"/guilds/{GUILD_ID}/channels"):
        if ch.get("type") == 0 and ch.get("name") == CHANNEL_NAME:
            return ch["id"]
    # Create it: hidden from @everyone, visible to the bot. The server owner sees it anyway.
    allow = VIEW | SEND | EMBED | HISTORY | REACT
    ch = dc("POST", f"/guilds/{GUILD_ID}/channels", {
        "name": CHANNEL_NAME,
        "type": 0,
        "topic": "Website change requests. Each message becomes a task for Claude.",
        "permission_overwrites": [
            {"id": GUILD_ID, "type": 0, "deny": str(VIEW)},
            {"id": bot_id, "type": 1, "allow": str(allow)},
        ],
    })
    say(ch["id"],
        "👋 **Website requests**\n"
        "Type what you want changed on the site, one request per message. Example: "
        "*\"Make the Join Discord button bigger on phones\"*.\n\n"
        "• I'll answer with a request number, then Claude builds it and I post a **preview link** here.\n"
        f"• React {OK} on the preview to put it live, {CANCEL} to drop it, or **reply** to it with changes.\n"
        "• Replying to any of my messages adds to that request.")
    print("Created #" + CHANNEL_NAME, ch["id"])
    return ch["id"]


# ---------------------------------------------------------------- discord -> github

def issue_number_from(text):
    m = re.search(r"request #(\d+)", text or "")
    return int(m.group(1)) if m else None


def reacted_by_me(msg, *emojis):
    for r in msg.get("reactions") or []:
        if r.get("me") and r["emoji"].get("name") in emojis:
            return True
    return False


def message_text(msg):
    text = msg.get("content") or ""
    for a in msg.get("attachments") or []:
        text += f"\n\nAttachment: {a.get('filename')} {a.get('url')}"
    return text.strip()


def author_name(msg):
    a = msg["author"]
    return a.get("global_name") or a.get("username") or "someone"


def ring(text):
    if INBOX_PR:
        try:
            gh("POST", f"/repos/{REPO}/issues/{INBOX_PR}/comments", {"body": text})
        except RuntimeError as err:
            print("inbox comment failed:", err)


def label(n, add=(), remove=()):
    if add:
        gh("POST", f"/repos/{REPO}/issues/{n}/labels", {"labels": list(add)})
    for name in remove:
        gh("DELETE", f"/repos/{REPO}/issues/{n}/labels/{urllib.parse.quote(name)}", ok404=True)


def handle_new_messages(channel, bot_id):
    msgs = dc("GET", f"/channels/{channel}/messages?limit=50")
    cutoff = datetime.now(timezone.utc) - timedelta(days=2)
    # Messages the bot already answered (safety net in case a reaction failed).
    answered = {(m.get("message_reference") or {}).get("message_id")
                for m in msgs if m["author"]["id"] == bot_id}
    for msg in sorted(msgs, key=lambda m: int(m["id"])):
        if msg["author"].get("bot") or msg.get("type") not in (0, 19):
            continue
        if reacted_by_me(msg, SEEN, OK) or msg["id"] in answered:
            continue
        if datetime.fromisoformat(msg["timestamp"]) < cutoff:
            continue
        if ALLOWED and msg["author"]["id"] not in ALLOWED:
            continue
        text = message_text(msg)
        if not text:
            continue
        who = author_name(msg)
        ref = msg.get("referenced_message") or {}
        n = None
        if ref and ref.get("author", {}).get("id") == bot_id:
            n = issue_number_from(ref.get("content"))
        issue = gh("GET", f"/repos/{REPO}/issues/{n}", ok404=True) if n else None

        # A reply that is just ✅ to the request's latest preview message counts as approval,
        # the same as a ✅ reaction on it.
        if (issue and issue["state"] == "open" and is_ok_reply(msg.get("content"))
                and any(l["name"] == "awaiting-ok" for l in issue.get("labels") or [])
                and ref.get("id") and ref.get("id") == latest_tag(n, "preview")):
            react(channel, msg["id"], SEEN)
            approve(channel, issue, msg["id"])
            continue

        if issue and issue["state"] == "open":
            gh("POST", f"/repos/{REPO}/issues/{n}/comments",
               {"body": f"**{who}** (Discord):\n\n{text}"})
            label(n, add=["todo"], remove=["awaiting-ok", "waiting-answer", "question", "preview-ready"])
            react(channel, msg["id"], SEEN)
            ring(f"📨 Follow-up on request #{n}")
            say(channel, f"📝 Added to request #{n}. Claude will update it and post a new preview here.",
                reply_to=msg["id"])
            continue

        first = (msg.get("content") or "").strip() or f"Screenshot from {who}"
        title = re.sub(r"\s+", " ", first.split("\n")[0]).strip()
        title = (title[:77] + "...") if len(title) > 80 else title
        body = (f"{text}\n\n---\nRequested by **{who}** in Discord #{CHANNEL_NAME}."
                + (f" Follows up on #{n}, which was already closed." if n else "")
                + f"\n<!-- discord-message:{msg['id']} -->")
        new = gh("POST", f"/repos/{REPO}/issues",
                 {"title": title or "Website request", "body": body, "labels": ["request", "todo"]})
        react(channel, msg["id"], SEEN)
        ring(f"📨 New request #{new['number']}")
        say(channel,
            f"📝 Got it, this is **request #{new['number']}**. Claude starts on it within a few minutes "
            f"and adds 🔨 here when it does. The preview link comes next. "
            f"Reply to this message to add details.",
            reply_to=msg["id"])
        print("Opened issue", new["number"])


# ---------------------------------------------------------------- github -> discord

def open_request_issues(lbl):
    return gh("GET", f"/repos/{REPO}/issues?state=open&labels=request,{lbl}&per_page=50")


def pr_for(n):
    for pr in gh("GET", f"/repos/{REPO}/pulls?state=open&per_page=100"):
        if pr["head"]["ref"] == f"request-{n}":
            return pr
    return None


def preview_url(n):
    return f"https://request-{n}.{PAGES_PROJECT}.pages.dev"


def url_works(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status == 200
    except Exception:
        return False


def last_claude_comment(n):
    comments = gh("GET", f"/repos/{REPO}/issues/{n}/comments?per_page=100")
    for c in reversed(comments):
        if c["user"]["login"] != "github-actions[bot]":
            return c["body"]
    return ""


def tag_comment(n, kind, msg_id):
    gh("POST", f"/repos/{REPO}/issues/{n}/comments",
       {"body": f"Sent to Discord.\n<!-- discord-{kind}:{msg_id} -->"})


def latest_tag(n, kind):
    found = None
    for c in gh("GET", f"/repos/{REPO}/issues/{n}/comments?per_page=100"):
        m = re.search(rf"<!-- discord-{kind}:(\d+) -->", c["body"] or "")
        if m:
            found = m.group(1)
    return found


def short(text, limit=600):
    text = re.sub(r"<!--.*?-->", "", text or "", flags=re.S).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "..."


def send_previews(channel):
    for issue in open_request_issues("preview-ready"):
        n = issue["number"]
        pr = pr_for(n)
        if not pr:
            continue
        url = preview_url(n)
        # Cloudflare needs a minute or two to build the preview; try again next run.
        updated = datetime.fromisoformat(pr["updated_at"].replace("Z", "+00:00"))
        if not url_works(url) and datetime.now(timezone.utc) - updated < timedelta(minutes=20):
            print("preview not ready yet", url)
            continue
        note = short(last_claude_comment(n))
        m = say(channel,
                f"👀 **Preview for request #{n}: {issue['title']}**\n{url}\n\n"
                + (f"{note}\n\n" if note else "")
                + f"React {OK} to put it live, {CANCEL} to drop it, or reply here with changes.")
        tag_comment(n, "preview", m["id"])
        label(n, add=["awaiting-ok"], remove=["preview-ready"])


def mark_working(channel):
    for issue in open_request_issues("working"):
        m = re.search(r"<!-- discord-message:(\d+) -->", issue.get("body") or "")
        if m:
            react(channel, m.group(1), WORKING)
        label(issue["number"], remove=["working"])


def send_questions(channel):
    for issue in open_request_issues("question"):
        n = issue["number"]
        q = short(last_claude_comment(n), 1500) or "Claude needs a bit more detail."
        m = say(channel, f"❓ **Question on request #{n}: {issue['title']}**\n{q}\n\nReply to this message to answer.")
        tag_comment(n, "question", m["id"])
        label(n, add=["waiting-answer"], remove=["question"])


def reaction_count(msg, e):
    for r in msg.get("reactions") or []:
        if r["emoji"].get("name") == e:
            return r.get("count", 0) - (1 if r.get("me") else 0)
    return 0


def is_ok_reply(content):
    """True for a message that is only ✅ (one or more, any spacing or variation selector)."""
    t = re.sub(r"[\s\ufe0f]", "", content or "")
    return bool(t) and set(t) == {OK}


def approve(channel, issue, msg_id):
    """Put request `issue` live: squash-merge its PR, close the issue, say so in Discord."""
    n = issue["number"]
    pr = pr_for(n)
    if not pr:
        say(channel, f"Couldn't find the change for request #{n}. Claude will look at it again.", reply_to=msg_id)
        label(n, add=["todo"], remove=["awaiting-ok"])
        return
    try:
        gh("PUT", f"/repos/{REPO}/pulls/{pr['number']}/merge",
           {"merge_method": "squash", "commit_title": f"{issue['title']} (request #{n})"})
    except RuntimeError as err:
        print("merge failed:", err)
        gh("POST", f"/repos/{REPO}/issues/{n}/comments",
           {"body": f"Approved in Discord, but the merge failed: `{str(err)[:300]}`. "
                    "Please update the branch from main so it can merge."})
        label(n, add=["todo"], remove=["awaiting-ok"])
        say(channel, f"⚠️ Request #{n} couldn't go live yet (it clashes with a newer change). "
                     "Claude will fix it and post a fresh preview.", reply_to=msg_id)
        ring(f"📨 Request #{n} was approved but the merge failed; please update the branch")
        return
    gh("DELETE", f"/repos/{REPO}/git/refs/heads/request-{n}", ok404=True)
    gh("PATCH", f"/repos/{REPO}/issues/{n}", {"state": "closed", "state_reason": "completed"})
    label(n, add=["live"], remove=["awaiting-ok"])
    react(channel, msg_id, SEEN)
    say(channel, f"🚀 Request #{n} is going live now. It'll show on {LIVE_URL} in about a minute.",
        reply_to=msg_id)


def check_approvals(channel):
    for issue in open_request_issues("awaiting-ok"):
        n = issue["number"]
        msg_id = latest_tag(n, "preview")
        if not msg_id:
            continue
        msg = dc("GET", f"/channels/{channel}/messages/{msg_id}", ok404=True)
        if not msg:
            continue
        pr = pr_for(n)
        if reaction_count(msg, CANCEL) > 0:
            if pr:
                gh("PATCH", f"/repos/{REPO}/pulls/{pr['number']}", {"state": "closed"})
            gh("PATCH", f"/repos/{REPO}/issues/{n}", {"state": "closed", "state_reason": "not_planned"})
            label(n, remove=["awaiting-ok"])
            react(channel, msg_id, SEEN)
            say(channel, f"🗑️ Dropped request #{n}. Nothing changed on the site.", reply_to=msg_id)
            continue
        if reaction_count(msg, OK) <= 0:
            continue
        approve(channel, issue, msg_id)


# ---------------------------------------------------------------- main

def main():
    if not TOKEN:
        print("DISCORD_TOKEN secret is missing. Add it under Settings > Secrets and variables > Actions.")
        return
    ensure_labels()
    me = dc("GET", "/users/@me")
    channel = find_channel(me["id"])
    # GitHub's timer is unreliable on this repo, so each run keeps checking for a while.
    end = time.time() + 60 * float(os.environ.get("LOOP_MINUTES", "0"))
    while True:
        try:
            handle_new_messages(channel, me["id"])
            mark_working(channel)
            send_questions(channel)
            send_previews(channel)
            check_approvals(channel)
        except Exception as err:  # keep looping; one bad call shouldn't stop the bot
            print("cycle failed:", err)
        if time.time() + 30 > end:
            break
        time.sleep(30)


if __name__ == "__main__":
    main()
