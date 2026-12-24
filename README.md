# Swami Ji Sports Edge website

A one-page site with live scores, schedules, best moneyline odds and a public track record, built to send visitors to the paid Discord. It runs free on GitHub Pages.

## Go live (about 10 minutes, all in the GitHub website)

1. **Odds API key:** repo Settings > Secrets and variables > Actions > New repository secret. Name `ODDS_API_KEY`, value: your key.
2. **Turn on the site:** Settings > Pages > Source: Deploy from a branch, branch `main`, folder `/ (root)`. Save.
3. **First data refresh:** Actions tab > "Update scores and odds" > Run workflow. After that it runs by itself every 3 hours.
4. The Join buttons point to https://discord.gg/ysWMvqCke. Change it in `index.html` if the invite changes.

## Track record

The record is kept in units and shown in dollars. `UNIT_USD` in `index.html` is the dollars per unit (100).

`data/record.json` is filled from the picks bot's `picks.db`:

    python scripts/export_record.py path/to/picks.db

Only picks that were posted and have been graded are exported, so live picks stay in the Discord.

Free picks count in the public record too (1 unit each at the posted odds). Graded free picks live in `data/free-picks.json` plus Cloudflare KV `fp-history`: when a new free pick is saved in Admin, the old one moves there by itself with its result (set in Admin, or worked out from the final score).

**Standing rule for every track record entry:** show the date the pick was called, the sport and league, the game, the pick and odds, the final score and the result (plus profit in units).

## Odds API credits

The free Odds API plan has 500 credits a month. With `PLAN: free` in the workflow the site shows schedules only and uses 0 credits, so it never eats into the picks bot. Live scores and odds need `PLAN: paid` and a paid plan ($30 a month for 20,000 credits covers the bot and the site together).


Each refresh costs 3 credits per sport (scores + moneyline odds). 8 leagues every 3 hours is about 5,800 credits a month, on top of what the picks bot uses. Change the schedule in `.github/workflows/update-data.yml` or the sports list there.

## Weekly free pick

**Standing rule for every pick banner (free pick and any future ones):** show Sport · League · day · kickoff time, for example "American Football · NFL · Sunday, Dec 13 · 8:20 PM ET". The site finds the sport, league and kickoff from the schedule by the team names, so in Admin you only need the teams and the pick. The write-up (Admin "Write-up") always goes under the pick.


Edit `data/free-pick.json` on GitHub (open the file, tap the pencil, change the text, Commit changes). `game` is "Team A vs Team B", `short` is the text on the picture, `colors` are the two team colors. Set `result` to `win`, `loss` or `push` after the game to show the badge. Leave `pick` empty to hide the banner.

## News section

Headlines come from `scripts/news_feed.py`, sorted by sport. Starting lineups, game previews and recaps come from ESPN's public feeds through `functions/api/gameday.js` and `functions/api/game.js`; the player search uses `functions/api/player.js`. None of these use Odds API credits. The X accounts are the `NS` list in `index.html`.

## Previews and news

Add posts to `data/news.json`, newest first: `{"tag":"Preview","sport":"NFL","date":"2026-12-13","title":"...","body":"..."}`. A tag with "Injury" in it shows in red.

## Email sign-up (Google Form, free)

1. Go to forms.google.com, make a blank form with one "Short answer" question called Email. Settings > Responses: turn off "Collect email addresses" and "Limit to 1 response".
2. Responses tab > Link to Sheets, so every sign-up lands in a Google Sheet you can view and download as CSV.
3. Send Claude the form's share link. Claude fills in `SIGNUP` at the top of the script in `index.html`.

Until `SIGNUP` is filled in, the form tells visitors to join the Discord instead.

## Changing the wording

All the text is plain HTML in `index.html`. On GitHub open the file, tap the pencil, search for the sentence, change it, Commit changes.

## Cloudflare hosting with Admin login (free)

The site runs on Cloudflare Pages. `/admin` has a username and password login where you edit the free pick, news posts and links. What you save there shows on the site within a minute, with no GitHub needed.

1. Make a free account at dash.cloudflare.com.
2. Storage & Databases > KV > Create. Name it `swamiji-content`.
3. Workers & Pages > Create application > Pages > Import an existing Git repository > GitHub. Allow access to `wc2026-pool` only, then Begin setup.
4. Production branch `main`. Framework preset None. Leave Build command and Build output directory empty. Save and Deploy.
5. Your project > Settings > Variables and Secrets: add `ADMIN_USER`, `ADMIN_PASS` (a long password), `SESSION_SECRET` (any long random text, 30+ characters). Optional second login: `ADMIN2_USER`, `ADMIN2_PASS`. Mark the passwords as Secret. For live cricket scores add `CRICKETDATA_KEY` (Secret), a free API key from cricketdata.org.
6. Your project > Settings > Bindings > Add > KV namespace. Variable name `CONTENT`, namespace `swamiji-content`.
7. Deployments > latest > Retry deployment, so the settings take effect.
8. Open `https://<your-project>.pages.dev/admin` and log in.

The scores and schedule still come from the GitHub workflow, which saves `data/sports.json` and makes Cloudflare redeploy.

## Website requests from Discord

Post in the private Discord **#requests** channel and Claude makes the change for you.

1. Type what you want changed, one request per message. The bot answers with a request number (it becomes a GitHub issue here, labelled `request`).
2. Claude checks for new requests every hour, makes the change on its own branch, and the bot posts a **preview link** (`https://request-N.swamiji-sports-edge.pages.dev`) in #requests.
3. React ✅ on the preview to put it live, ❌ to drop it, or reply to the preview with changes. Replying to any bot message adds to that request.

How it runs, all free: `.github/workflows/discord-requests.yml` runs `scripts/discord_requests.py` every 5 minutes. It needs one repository secret, `DISCORD_TOKEN` (the same bot token as the picks bot). On its first run it creates the private #requests channel. Only the server owner and the bot can see it until you add people (channel settings > Permissions > Add members). To limit who can make requests, put Discord user IDs in `ALLOWED_USER_IDS` in the workflow.

The issue labels are the to-do list: `todo` (Claude's turn), `preview-ready` / `question` (bot will post to Discord), `awaiting-ok` / `waiting-answer` (your turn), `live` (done). Nothing goes live without a ✅.
