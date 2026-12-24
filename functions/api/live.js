import { gradeCurrent } from "../_freepick.js";

// Live US scores and best moneyline odds from The Odds API, with a strict credit budget.
// Needs ODDS_API_KEY (Cloudflare secret) and the CONTENT KV binding (shared cache).
//
// Budget (paid plan, 20K/month shared with the picks bot; site target under 15K):
//  - Scores: 2 credits per sport, at most every 10 minutes, and only while that sport has a game in progress.
//    About 20 sport-hours a day (college basketball included) -> ~7,200 credits a month.
//  - Odds: 1 credit per sport, at most every 3 hours, only for sports with games in the next 2 days.
//    Sports whose next game is 2 to 7 days away: 1 credit each every 12 hours.
//    About 15 near + 11 far sports -> ~4,300 credits a month; at most ~6,200 if all 26 had games every day.
//  - Cricket live scores while in play -> ~1,500 credits a month, plus ~500 per five-day Test match.
//  - Soccer scores for top leagues football-data does not cover (Belgium, Scotland, Liga MX, MLS, Europa, cups) while in play -> ~1,000.
//  - Final scores: one more check (2 credits) per sport at most every 30 min after play, until all are final.
//  - Golf tournament winners: ~240 a month.
//  - Big-game extra markets (api/props.js): soccer capped at ~960, NFL ~300, Al Nassr games ~50 a month.
//  Typical about 12,000; worst case about 17,000 a month (bot not included).
const BASE = "https://api.the-odds-api.com/v4";
const SCORE_SPORTS = ["americanfootball_nfl", "basketball_nba", "icehockey_nhl", "baseball_mlb", "americanfootball_ncaaf", "basketball_ncaab"];
// Also try live scores for these sport groups (The Odds API covers scores for some of them; unsupported ones are skipped for a day).
const SCORE_GROUPS = ["Cricket"]; // rugby and Aussie rules are no longer on the site
const ODDS_FIRST = ["soccer_italy_serie_a", "soccer_epl", "soccer_uefa_champs_league", "soccer_spain_la_liga",
  "americanfootball_nfl", "basketball_nba", "icehockey_nhl", "baseball_mlb"];
// Odds for every in-season sport in these groups too, up to MAX_ODDS sports in total (1 credit each per 3 hours).
const ODDS_GROUPS = ["Mixed Martial Arts", "Boxing", "Tennis", "Cricket", "Soccer"];
// College basketball stays in; other basketball/hockey leagues (Euroleague, AHL, Liiga, PWHL, SHL...) are left out.
const ODDS_EXTRA = ["americanfootball_ncaaf", "basketball_ncaab"];
// Cricket: only internationals and the IPL.
const CRICKET_OK = ["cricket_test_match", "cricket_odi", "cricket_international_t20", "cricket_ipl"];
const okCricket = k => !k.startsWith("cricket_") || CRICKET_OK.includes(k);
// Soccer odds: only each country's top division, the European cups and the big domestic cups (no 2nd divisions, women's or minor leagues).
const SOCCER_OK = ["soccer_epl", "soccer_spain_la_liga", "soccer_italy_serie_a", "soccer_germany_bundesliga", "soccer_france_ligue_one",
  "soccer_netherlands_eredivisie", "soccer_portugal_primeira_liga", "soccer_mexico_ligamx", "soccer_usa_mls",
  "soccer_spl", "soccer_belgium_first_div", "soccer_brazil_campeonato", "soccer_argentina_primera_division", "soccer_saudi_arabia_pro_league",
  "soccer_uefa_champs_league", "soccer_uefa_europa_league", "soccer_uefa_europa_conference_league", "soccer_uefa_nations_league",
  "soccer_fifa_world_cup", "soccer_fa_cup", "soccer_england_efl_cup", "soccer_spain_copa_del_rey", "soccer_italy_coppa_italia",
  "soccer_germany_dfb_pokal", "soccer_france_coupe_de_france"];
const okSoccer = k => !k.startsWith("soccer_") || SOCCER_OK.includes(k);
const MAX_ODDS = 26; // sports with a game in the next 2 days come first; the rest refresh only twice a day
// Golf: The Odds API only has tournament-winner prices (majors). Free /sports list cached 12 h,
// winner odds cached 12 h: about 4 tournaments x 2 a day = ~240 credits a month.
const GOLF_TTL = 12 * 3600e3;
const SCORE_TTL = 10 * 60e3, ODDS_TTL = 3 * 3600e3, FAR_ODDS_TTL = 12 * 3600e3;
const KEEP = 60 * 3600e3; // finished games keep their score and last pre-game odds this long

async function cached(env, key, ttl, load) {
  const hit = await env.CONTENT.get(key, "json");
  if (hit && Date.now() - hit.t < ttl) return hit.d;
  try {
    const d = await load();
    await env.CONTENT.put(key, JSON.stringify({ t: Date.now(), d }), { expirationTtl: 3 * 86400 });
    return d;
  } catch (e) {
    if ((e.status === 404 || e.status === 422) && key.startsWith("sc:"))
      await env.CONTENT.put("no" + key.replace("sc:", "score:"), "1", { expirationTtl: 86400 }); // sport has no scores feed
    return hit ? hit.d : null; // keep showing the last good data if the API hiccups
  }
}

async function api(env, path, params) {
  const q = new URLSearchParams({ ...params, apiKey: env.ODDS_API_KEY });
  const r = await fetch(`${BASE}${path}?${q}`);
  if (!r.ok) { const e = new Error("odds api " + r.status); e.status = r.status; throw e; }
  return r.json();
}

export async function onRequestGet({ env, request, waitUntil }) {
  try { waitUntil(gradeCurrent(env, request.url).catch(() => {})); } catch {}
  const headers = { "Content-Type": "application/json", "Cache-Control": "public, max-age=60" };
  if (!env.ODDS_API_KEY || !env.CONTENT) return new Response('{"scores":{},"odds":{}}', { headers });
  let sched = { sports: [] };
  try { sched = await (await env.ASSETS.fetch(new URL("/data/sports.json", request.url))).json(); } catch {}
  const now = Date.now();
  // Saudi Pro League: only Al Nassr (Ronaldo) games count, so it takes an odds slot only when they play.
  const ONLY_TEAM = { soccer_saudi_arabia_pro_league: /nassr/i };
  const games = k => ((sched.sports.find(s => s.key === k) || { games: [] }).games).filter(g => !ONLY_TEAM[k] || ONLY_TEAM[k].test(`${g.home} ${g.away}`));
  // Cricket ODIs and Tests run far longer than other sports, so their in-play window is longer.
  // Test matches run over five days.
  const win = k => (k === "cricket_test_match" ? 120 : k.startsWith("cricket_") ? 10 : 4) * 3600e3;
  const inPlay = k => games(k).some(g => { const t = Date.parse(g.start); return t < now && t > now - win(k) && g.status !== "final"; });
  // Finished lately: keep showing the final score (checked again for 12 hours, then only the saved copy).
  const since = (k, h) => games(k).some(g => { const t = Date.parse(g.start); return t < now && t > now - h * 3600e3; });
  const ended = k => since(k, 48);
  const within = (k, h) => games(k).some(g => { const t = Date.parse(g.start); return t > now && t < now + h * 3600e3; });
  const soon = k => within(k, 48);
  // Merge fresh data over the saved copy, so finished games stay for KEEP.
  const saved = async key => { const hit = await env.CONTENT.get(key, "json"); return (hit && hit.d) || null; };
  const fresh = s => s && Date.parse(s) > now - KEEP;

  // In the order of the group list, so fight nights (MMA, boxing) come before the long soccer list.
  const byGroup = gs => gs.flatMap(g => sched.sports.filter(s => s.group === g).map(s => s.key)).filter(okCricket);
  // Top soccer leagues that football-data's free plan does not cover get scores here, only while a game is in play.
  const FD_FREE = ["soccer_italy_serie_a", "soccer_epl", "soccer_spain_la_liga", "soccer_uefa_champs_league", "soccer_germany_bundesliga",
    "soccer_france_ligue_one", "soccer_netherlands_eredivisie", "soccer_portugal_primeira_liga", "soccer_brazil_campeonato", "soccer_fifa_world_cup"];
  const soccerScores = SOCCER_OK.filter(k => !FD_FREE.includes(k));
  const scoreSports = [...new Set([...SCORE_SPORTS, ...byGroup(SCORE_GROUPS), ...soccerScores])];
  const oddsSports = [...new Set([...ODDS_FIRST, ...ODDS_EXTRA, ...byGroup(ODDS_GROUPS)])].filter(okSoccer);
  const oddsLive = [...oddsSports.filter(soon), ...oddsSports.filter(k => !soon(k) && within(k, 7 * 24))].slice(0, MAX_ODDS);
  // Odds shown for games already started or finished, read from the saved copy only (no credits).
  const oddsPast = oddsSports.filter(k => !oddsLive.includes(k) && ended(k));
  const scores = {}, odds = {}, golf = [];
  await Promise.all([
    ...scoreSports.filter(k => inPlay(k) || ended(k)).map(async k => {
      if (await env.CONTENT.get("noscore:" + k)) return;
      // After play: reuse the saved scores once every game in them is final; otherwise check again
      // at most every 30 minutes, so final scores show up without spending credits all day.
      // Test matches: every 30 minutes (about 500 credits per five-day Test instead of about 1,450).
      let ttl = k === "cricket_test_match" ? 30 * 60e3 : SCORE_TTL;
      if (!inPlay(k)) {
        const hit = await env.CONTENT.get("sc:" + k, "json");
        ttl = hit && hit.d && !since(k, 12) ? Infinity : hit && hit.d && hit.d.every(e => e.done) && games(k).every(g => Date.parse(g.start) > now || hit.t > Date.parse(g.start) + win(k))
          ? Infinity : 30 * 60e3;
      }
      const d = await cached(env, "sc:" + k, ttl, async () => {
        const list = (await api(env, `/sports/${k}/scores`, { daysFrom: "1", dateFormat: "iso" }))
          .filter(e => e.scores || e.completed)
          .map(e => ({ id: e.id, s: e.commence_time, done: e.completed,
            hs: (e.scores || []).find(s => s.name === e.home_team)?.score ?? null,
            as: (e.scores || []).find(s => s.name === e.away_team)?.score ?? null }));
        const old = ((await saved("sc:" + k)) || []).filter(e => e.done && fresh(e.s) && !list.some(x => x.id === e.id));
        return [...list, ...old];
      });
      if (d) for (const e of d) scores[e.id] = e;
    }),
    ...oddsPast.map(async k => { Object.assign(odds, (await saved("od:" + k)) || {}); }),
    ...oddsLive.map(async k => {
      const d = await cached(env, "od:" + k, soon(k) ? ODDS_TTL : FAR_ODDS_TTL, async () => {
        // Prices move in play, so once a game has started its last pre-game price is kept.
        const out = {};
        for (const [id, o] of Object.entries((await saved("od:" + k)) || {})) if (fresh(o.s) && Date.parse(o.s) <= now) out[id] = o;
        for (const e of await api(env, `/sports/${k}/odds`, { regions: "us", markets: "h2h", oddsFormat: "decimal" })) {
          if (Date.parse(e.commence_time) <= now) continue;
          const best = {};
          for (const b of e.bookmakers || []) for (const m of b.markets || []) if (m.key === "h2h")
            for (const o of m.outcomes) if (!best[o.name] || o.price > best[o.name]) best[o.name] = o.price;
          out[e.id] = { s: e.commence_time, home: best[e.home_team] ? { price: best[e.home_team] } : null,
            away: best[e.away_team] ? { price: best[e.away_team] } : null, draw: best.Draw ? { price: best.Draw } : null };
        }
        return out;
      });
      if (d) Object.assign(odds, d);
    }),
    (async () => {
      const list = await cached(env, "golfsports", GOLF_TTL, async () =>
        (await api(env, "/sports", {})).filter(s => s.active && s.group === "Golf").map(s => ({ key: s.key, title: s.title })));
      for (const t of (list || []).slice(0, 6)) {
        const d = await cached(env, "golf:" + t.key, GOLF_TTL, async () => {
          const best = {};
          for (const e of await api(env, `/sports/${t.key}/odds`, { regions: "us", markets: "outrights", oddsFormat: "decimal" }))
            for (const b of e.bookmakers || []) for (const m of b.markets || []) for (const o of m.outcomes || [])
              if (!best[o.name] || o.price > best[o.name]) best[o.name] = o.price;
          return Object.entries(best).sort((a, b) => a[1] - b[1]).slice(0, 25).map(([name, price]) => ({ name, price }));
        });
        if (d && d.length) golf.push({ key: t.key, title: t.title.replace(/\s*-?\s*Winner$/i, ""), field: d });
      }
    })(),
  ]);
  return new Response(JSON.stringify({ updated: new Date().toISOString(), scores, odds, golf }), { headers });
}
