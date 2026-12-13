// Extra markets for the big soccer games: anytime goalscorer, total corners, both teams to score.
// Costs 1 credit per market returned per call (so up to 4 per game, shots on target included). Each game is cached 12 hours,
// and a daily cap stops spending after DAILY_CAP credits: at most ~960 credits a month.
const BASE = "https://api.the-odds-api.com/v4";
const LEAGUES = ["soccer_italy_serie_a", "soccer_epl", "soccer_spain_la_liga", "soccer_germany_bundesliga", "soccer_france_ligue_one"];
const MARKETS = "player_goal_scorer_anytime,alternate_totals_corners,btts,player_shots_on_target";
const TTL = 12 * 3600e3, DAILY_CAP = 32;

const empty = h => new Response('{"props":null}', { headers: h });

export async function onRequestGet({ env, request }) {
  const headers = { "Content-Type": "application/json", "Cache-Control": "public, max-age=600" };
  const q = new URL(request.url).searchParams, sport = q.get("sport") || "", ev = q.get("event") || "";
  if (!env.ODDS_API_KEY || !env.CONTENT || !LEAGUES.includes(sport) || !/^[a-f0-9]{32}$/.test(ev)) return empty(headers);
  const key = "pr:" + ev, hit = await env.CONTENT.get(key, "json");
  if (hit && q.get("after") === "1") return new Response(JSON.stringify({ props: hit.d }), { headers }); // finished/live game: cached only, no credits
  if (!hit && q.get("after") === "1") return empty(headers);
  if (hit && Date.now() - hit.t < TTL) return new Response(JSON.stringify({ props: hit.d }), { headers });
  // daily spend cap
  const day = "prcap:" + new Date().toISOString().slice(0, 10), used = +(await env.CONTENT.get(day) || 0);
  if (used >= DAILY_CAP) return new Response(JSON.stringify({ props: hit ? hit.d : null }), { headers });
  const r = await fetch(`${BASE}/sports/${sport}/events/${ev}/odds?${new URLSearchParams({ apiKey: env.ODDS_API_KEY, regions: "us", markets: MARKETS, oddsFormat: "decimal" })}`);
  const cost = +(r.headers.get("x-requests-last") || 3);
  await env.CONTENT.put(day, String(used + cost), { expirationTtl: 2 * 86400 });
  if (!r.ok) return new Response(JSON.stringify({ props: hit ? hit.d : null }), { headers });
  const e = await r.json();
  const best = {}; // market -> outcome key -> best price
  for (const b of e.bookmakers || []) for (const m of b.markets || []) for (const o of m.outcomes || []) {
    const k = [o.name, o.description || "", o.point ?? ""].join("|");
    const M = best[m.key] || (best[m.key] = {});
    if (!M[k] || o.price > M[k].price) M[k] = { name: o.name, who: o.description || "", point: o.point ?? null, price: o.price };
  }
  const vals = m => Object.values(best[m] || {});
  const scorers = vals("player_goal_scorer_anytime").filter(o => o.name === "Yes" && o.who).sort((a, b) => a.price - b.price).slice(0, 8)
    .map(o => ({ name: o.who, price: o.price }));
  const bt = vals("btts"), btts = bt.length ? { yes: (bt.find(o => o.name === "Yes") || {}).price || null, no: (bt.find(o => o.name === "No") || {}).price || null } : null;
  // corners: pick the line where Over and Under are closest to even
  let corners = null;
  const lines = {};
  for (const o of vals("alternate_totals_corners")) (lines[o.point] = lines[o.point] || {})[o.name] = o.price;
  for (const [pt, x] of Object.entries(lines)) if (x.Over && x.Under) {
    const gap = Math.abs(x.Over - x.Under);
    if (!corners || gap < corners.gap) corners = { line: +pt, over: x.Over, under: x.Under, gap };
  }
  if (corners) delete corners.gap;
  const shots = vals("player_shots_on_target").filter(o => o.name === "Over" && o.who && o.point === 0.5).sort((a, b) => a.price - b.price).slice(0, 6)
    .map(o => ({ name: o.who, price: o.price }));
  if (!scorers.length && !btts && !corners && !shots.length && hit) return new Response(JSON.stringify({ props: hit.d }), { headers }); // game over: keep the last good data
  let ml = hit && hit.d && hit.d.ml || null;
  try { const od = await env.CONTENT.get("od:" + sport, "json"); if (od && od.d && od.d[ev]) ml = od.d[ev]; } catch {}
  const d = { scorers, btts, corners, shots, ml };
  await env.CONTENT.put(key, JSON.stringify({ t: Date.now(), d }), { expirationTtl: 3 * 86400 });
  return new Response(JSON.stringify({ props: d }), { headers });
}
