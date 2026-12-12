// Live US scores and best moneyline odds from The Odds API, with a strict credit budget.
// Needs ODDS_API_KEY (Cloudflare secret) and the CONTENT KV binding (shared cache).
//
// Budget (paid plan, 20K/month shared with the picks bot; site target under 15K):
//  - Scores: 2 credits per sport, at most every 10 minutes, and only while that sport has a game in progress.
//    About 20 sport-hours a day (college basketball included) -> ~7,200 credits a month.
//  - Odds: 1 credit per sport, at most every 3 hours, only for sports with games in the next 2 days.
//    Up to 24 sports -> at most ~5,800 credits a month.
//  - Cricket/rugby/AFL live scores while in play -> ~1,500 credits a month.
//  Worst case total about 14,500 a month.
const BASE = "https://api.the-odds-api.com/v4";
const SCORE_SPORTS = ["americanfootball_nfl", "basketball_nba", "icehockey_nhl", "baseball_mlb", "americanfootball_ncaaf", "basketball_ncaab"];
// Also try live scores for these sport groups (The Odds API covers scores for some of them; unsupported ones are skipped for a day).
const SCORE_GROUPS = ["Cricket", "Rugby League", "Rugby Union", "Aussie Rules"];
const ODDS_FIRST = ["soccer_italy_serie_a", "soccer_epl", "soccer_uefa_champs_league", "soccer_spain_la_liga",
  "americanfootball_nfl", "basketball_nba", "icehockey_nhl", "baseball_mlb"];
// Odds for every in-season sport in these groups too, up to MAX_ODDS sports in total (1 credit each per 3 hours).
const ODDS_GROUPS = ["Mixed Martial Arts", "Boxing", "Tennis", "Cricket", "Rugby League", "Rugby Union", "Aussie Rules", "Soccer", "Basketball", "Ice Hockey"];
const MAX_ODDS = 24;
const SCORE_TTL = 10 * 60e3, ODDS_TTL = 3 * 3600e3;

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

export async function onRequestGet({ env, request }) {
  const headers = { "Content-Type": "application/json", "Cache-Control": "public, max-age=60" };
  if (!env.ODDS_API_KEY || !env.CONTENT) return new Response('{"scores":{},"odds":{}}', { headers });
  let sched = { sports: [] };
  try { sched = await (await env.ASSETS.fetch(new URL("/data/sports.json", request.url))).json(); } catch {}
  const now = Date.now();
  const games = k => (sched.sports.find(s => s.key === k) || { games: [] }).games;
  const inPlay = k => games(k).some(g => { const t = Date.parse(g.start); return t < now && t > now - 4 * 3600e3 && g.status !== "final"; });
  const soon = k => games(k).some(g => { const t = Date.parse(g.start); return t > now && t < now + 48 * 3600e3; });

  const byGroup = gs => sched.sports.filter(s => gs.includes(s.group)).map(s => s.key);
  const scoreSports = [...new Set([...SCORE_SPORTS, ...byGroup(SCORE_GROUPS)])];
  const oddsSports = [...new Set([...ODDS_FIRST, ...byGroup(ODDS_GROUPS)])].filter(soon).slice(0, MAX_ODDS);
  const scores = {}, odds = {};
  await Promise.all([
    ...scoreSports.filter(inPlay).map(async k => {
      if (await env.CONTENT.get("noscore:" + k)) return;
      const d = await cached(env, "sc:" + k, SCORE_TTL, async () =>
        (await api(env, `/sports/${k}/scores`, { daysFrom: "1", dateFormat: "iso" }))
          .filter(e => e.scores || e.completed)
          .map(e => ({ id: e.id, done: e.completed,
            hs: (e.scores || []).find(s => s.name === e.home_team)?.score ?? null,
            as: (e.scores || []).find(s => s.name === e.away_team)?.score ?? null })));
      if (d) for (const e of d) scores[e.id] = e;
    }),
    ...oddsSports.map(async k => {
      const d = await cached(env, "od:" + k, ODDS_TTL, async () => {
        const out = {};
        for (const e of await api(env, `/sports/${k}/odds`, { regions: "us", markets: "h2h", oddsFormat: "decimal" })) {
          const best = {};
          for (const b of e.bookmakers || []) for (const m of b.markets || []) if (m.key === "h2h")
            for (const o of m.outcomes) if (!best[o.name] || o.price > best[o.name]) best[o.name] = o.price;
          out[e.id] = { home: best[e.home_team] ? { price: best[e.home_team] } : null,
            away: best[e.away_team] ? { price: best[e.away_team] } : null, draw: best.Draw ? { price: best.Draw } : null };
        }
        return out;
      });
      if (d) Object.assign(odds, d);
    }),
  ]);
  return new Response(JSON.stringify({ updated: new Date().toISOString(), scores, odds }), { headers });
}
