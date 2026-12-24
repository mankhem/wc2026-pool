// Games around today for one sport, for the Previews, Lineups and Recaps tabs in the news section.
// /api/gameday?sport=NBA -> {games:[{id, lk, home, away, start, state, hs, as, recap, info, link}]}
// Uses ESPN's public scoreboard (no key, no Odds API credits). Only the leagues and days that have games in
// data/sports.json are fetched. Cached for 5 minutes.
import { GAMEDAY, espnJSON, espnLink, edgeCached } from "../_espn.js";

const SPORTS = {
  NFL: k => k === "americanfootball_nfl", CFB: k => k === "americanfootball_ncaaf", NBA: k => k === "basketball_nba",
  CBB: k => k === "basketball_ncaab", NHL: k => k === "icehockey_nhl", MLB: k => k === "baseball_mlb",
  Soccer: k => k.startsWith("soccer_"),
};
const MAX_BOARDS = 18; // stays under the Worker's subrequest limit
const etDay = t => new Date(t).toLocaleDateString("en-CA", { timeZone: "America/New_York" }).replace(/-/g, "");

export async function onRequestGet({ env, request, waitUntil }) {
  const sport = new URL(request.url).searchParams.get("sport") || "";
  if (!Object.hasOwn(SPORTS, sport)) return new Response('{"games":[]}', { status: 400, headers: { "Content-Type": "application/json" } });
  return edgeCached(request, waitUntil, "gameday-" + sport, 300, async () => {
    const sched = await (await env.ASSETS.fetch(new URL("/data/sports.json", request.url))).json();
    const now = Date.now(), pairs = new Map();
    for (const s of sched.sports || []) if (SPORTS[sport](s.key) && GAMEDAY[s.key]) for (const g of s.games || []) {
      const t = Date.parse(g.start);
      if (t > now - 48 * 3600e3 && t < now + 48 * 3600e3) pairs.set(s.key + "|" + etDay(t), Math.min(Math.abs(t - now), pairs.get(s.key + "|" + etDay(t)) ?? Infinity));
    }
    const near = [...pairs].sort((a, b) => a[1] - b[1]).slice(0, MAX_BOARDS).map(x => x[0].split("|"));
    const boards = await Promise.allSettled(near.map(async ([key, day]) => {
      const [path, q] = GAMEDAY[key].split("?");
      const d = await espnJSON(`https://site.api.espn.com/apis/site/v2/sports/${path}/scoreboard?dates=${day}${q ? "&" + q : ""}`);
      return (d.events || []).map(e => toGame(key, e)).filter(Boolean);
    }));
    if (near.length && boards.every(b => b.status === "rejected")) throw boards[0].reason;
    const seen = new Set();
    return { updated: new Date().toISOString(), games: boards.flatMap(b => b.status === "fulfilled" ? b.value : [])
      .filter(g => !seen.has(g.id) && seen.add(g.id)).sort((a, b) => a.start.localeCompare(b.start)) };
  });
}

function toGame(key, e) {
  const c = (e.competitions || [])[0] || {}, st = ((c.status || e.status || {}).type) || {};
  const side = h => (c.competitors || []).find(x => x.homeAway === h) || {}, H = side("home"), A = side("away");
  if (!H.team || !A.team) return null;
  const rec = x => ((x.records || [])[0] || {}).summary || "", hl = (c.headlines || []).find(x => /recap/i.test(x.type || ""));
  return {
    id: String(e.id), lk: key, start: c.date || e.date, state: st.state || "pre",
    home: H.team.displayName || "", away: A.team.displayName || "",
    hs: st.state === "pre" ? null : H.score ?? null, as: st.state === "pre" ? null : A.score ?? null,
    hrec: rec(H), arec: rec(A), venue: (c.venue || {}).fullName || "", tv: c.broadcast || "",
    recap: st.state === "post" && hl ? { title: hl.shortLinkText || "", text: hl.description || "" } : null,
    link: espnLink(((e.links || []).find(l => (l.rel || []).includes("summary")) || (e.links || [])[0] || {}).href),
  };
}
