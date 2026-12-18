// Extra markets for the big games, used by game details and the same-game parlay cards.
// Soccer: anytime goalscorer, total corners, both teams to score, shots on target.
// NFL: spread, game total, anytime touchdown scorer, QB passing yards.
// Costs 1 credit per market returned per call (up to 4 per game). Each game is cached 12 hours, and a daily cap
// per sport family stops spending: soccer at most ~1,200 credits a month (totals added for the same-game parlay), NFL ~24 a game day (~300 a month).
const BASE = "https://api.the-odds-api.com/v4";
const FAMILY = {
  soccer: { leagues: ["soccer_italy_serie_a", "soccer_epl", "soccer_spain_la_liga", "soccer_germany_bundesliga", "soccer_france_ligue_one"],
    markets: "player_goal_scorer_anytime,alternate_totals_corners,btts,player_shots_on_target,totals", cap: 40 },
  // Al Nassr (Ronaldo) games only: main total, BTTS and goalscorers; US + EU books for better Saudi coverage.
  saudi: { leagues: ["soccer_saudi_arabia_pro_league"], markets: "totals,btts,player_goal_scorer_anytime", regions: "us,eu", cap: 12 },
  nfl: { leagues: ["americanfootball_nfl"], markets: "spreads,totals,player_anytime_td,player_pass_yds", cap: 24 },
};
const TTL = 12 * 3600e3;
const famOf = s => Object.keys(FAMILY).find(f => FAMILY[f].leagues.includes(s));
const empty = h => new Response('{"props":null}', { headers: h });

// line where both sides are closest to even money
function mainLine(outs, a, b) {
  const lines = {};
  for (const o of outs) (lines[o.point] = lines[o.point] || {})[o.name] = o.price;
  let best = null;
  for (const [pt, x] of Object.entries(lines)) if (x[a] && x[b]) {
    const gap = Math.abs(x[a] - x[b]);
    if (!best || gap < best.gap) best = { line: +pt, [a.toLowerCase()]: x[a], [b.toLowerCase()]: x[b], gap };
  }
  if (best) delete best.gap;
  return best;
}

export async function onRequestGet({ env, request }) {
  const headers = { "Content-Type": "application/json", "Cache-Control": "public, max-age=600" };
  const q = new URL(request.url).searchParams, sport = q.get("sport") || "", ev = q.get("event") || "", fam = famOf(sport);
  if (!env.ODDS_API_KEY || !env.CONTENT || !fam || !/^[a-f0-9]{32}$/.test(ev)) return empty(headers);
  const key = "pr:" + ev, hit = await env.CONTENT.get(key, "json");
  if (hit && q.get("after") === "1") return new Response(JSON.stringify({ props: hit.d }), { headers }); // live/finished: cached only, no credits
  if (!hit && q.get("after") === "1") return empty(headers);
  if (hit && Date.now() - hit.t < TTL) return new Response(JSON.stringify({ props: hit.d }), { headers });
  const day = `prcap:${fam === "soccer" ? "" : fam + ":"}${new Date().toISOString().slice(0, 10)}`, used = +(await env.CONTENT.get(day) || 0);
  if (used >= FAMILY[fam].cap) return new Response(JSON.stringify({ props: hit ? hit.d : null }), { headers });
  const r = await fetch(`${BASE}/sports/${sport}/events/${ev}/odds?${new URLSearchParams({ apiKey: env.ODDS_API_KEY, regions: FAMILY[fam].regions || "us", markets: FAMILY[fam].markets, oddsFormat: "decimal" })}`);
  const cost = +(r.headers.get("x-requests-last") || 4);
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
  let d;
  if (fam === "soccer" || fam === "saudi") {
    const scorers = vals("player_goal_scorer_anytime").filter(o => o.name === "Yes" && o.who).sort((a, b) => a.price - b.price).slice(0, 8)
      .map(o => ({ name: o.who, price: o.price }));
    const bt = vals("btts"), btts = bt.length ? { yes: (bt.find(o => o.name === "Yes") || {}).price || null, no: (bt.find(o => o.name === "No") || {}).price || null } : null;
    const corners = mainLine(vals("alternate_totals_corners"), "Over", "Under");
    const shots = vals("player_shots_on_target").filter(o => o.name === "Over" && o.who && o.point === 0.5).sort((a, b) => a.price - b.price).slice(0, 6)
      .map(o => ({ name: o.who, price: o.price }));
    if (!scorers.length && !btts && !corners && !shots.length && hit) return new Response(JSON.stringify({ props: hit.d }), { headers });
    d = { scorers, btts, corners, shots, total: mainLine(vals("totals"), "Over", "Under") };
  } else {
    const home = e.home_team, away = e.away_team;
    // spread: the home line with the most books quoting it, best price on each side at that line
    const sp = vals("spreads"), cnt = {};
    for (const b of e.bookmakers || []) for (const m of b.markets || []) if (m.key === "spreads") for (const o of m.outcomes) if (o.name === home) cnt[o.point] = (cnt[o.point] || 0) + 1;
    const hp = Object.entries(cnt).sort((a, b) => b[1] - a[1])[0];
    let spread = null;
    if (hp) { const pt = +hp[0], h = sp.find(o => o.name === home && o.point === pt), a = sp.find(o => o.name === away && o.point === -pt);
      if (h && a) spread = { home: { point: pt, price: h.price }, away: { point: -pt, price: a.price } }; }
    const total = mainLine(vals("totals"), "Over", "Under");
    const tds = vals("player_anytime_td").filter(o => o.name === "Yes" && o.who).sort((a, b) => a.price - b.price).slice(0, 8).map(o => ({ name: o.who, price: o.price }));
    const qbs = {};
    for (const o of vals("player_pass_yds")) if (o.who && (o.name === "Over" || o.name === "Under")) ((qbs[o.who] = qbs[o.who] || []).push(o));
    const pass = Object.entries(qbs).map(([n, outs]) => { const l = mainLine(outs, "Over", "Under"); return l && { name: n, line: l.line, over: l.over }; })
      .filter(Boolean).sort((a, b) => b.line - a.line).slice(0, 2);
    if (!spread && !total && !tds.length && !pass.length && hit) return new Response(JSON.stringify({ props: hit.d }), { headers });
    d = { spread, total, tds, pass, home, away };
  }
  let ml = hit && hit.d && hit.d.ml || null;
  try { const od = await env.CONTENT.get("od:" + sport, "json"); if (od && od.d && od.d[ev]) ml = od.d[ev]; } catch {}
  d.ml = ml;
  await env.CONTENT.put(key, JSON.stringify({ t: Date.now(), d }), { expirationTtl: 3 * 86400 });
  return new Response(JSON.stringify({ props: d }), { headers });
}
