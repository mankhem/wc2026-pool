// Free game clocks, live scores and scorers straight from the leagues' own public feeds.
// NHL: period + clock + goal scorers. Cricket and MMA: ESPN's scoreboard header.
// NBA (its own feed refuses Cloudflare's servers), NFL, college football, college basketball, MLB and the big soccer leagues: ESPN's public scoreboard,
// fetched only for leagues that have a game in play right now (from data/sports.json).
// No API key and no Odds API credits. Cached for 30 seconds so a busy site makes ~2 calls a minute.
import { ESPN } from "../_espn.js";
const NHL = "https://api-web.nhle.com/v1/score/now";

async function json(url) {
  // ESPN wants no NHL Referer or Origin.
  const r = url.includes("espn.com") ? await fetch(url, { headers: { "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36", Accept: "application/json" } }) : await fetch(url, { headers: { "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36", Accept: "application/json", Referer: "https://www.nhl.com/", Origin: "https://www.nhl.com" } });
  if (!r.ok) throw new Error(url + " " + r.status);
  return r.json();
}
const ord = n => n === 1 ? "1st" : n === 2 ? "2nd" : n === 3 ? "3rd" : n + "th";
async function nhl() {
  const d = await json(NHL);
  const nm = t => [(t.placeName || {}).default, (t.commonName || t.name || {}).default].filter(Boolean).join(" ") || (t.name || {}).default || t.abbrev;
  return (d.games || []).filter(g => ["LIVE", "CRIT", "FINAL", "OFF"].includes(g.gameState)).map(g => {
    const live = g.gameState === "LIVE" || g.gameState === "CRIT";
    const pd = g.periodDescriptor || {}, n = pd.number || g.period || 0, ck = g.clock || {};
    const per = pd.periodType === "SO" ? "SO" : pd.periodType === "OT" || n > 3 ? "OT" : ord(n);
    return {
      key: "icehockey_nhl", start: g.startTimeUTC, done: !live,
      home: nm(g.homeTeam), away: nm(g.awayTeam), hs: g.homeTeam.score, as: g.awayTeam.score,
      clock: live ? (ck.inIntermission ? `${per} int.` : `${per} ${ck.timeRemaining || ""}`.trim()) : "",
      goals: (g.goals || []).map(x => ({
        team: x.teamAbbrev && (x.teamAbbrev.default || x.teamAbbrev), name: (x.name || {}).default || "",
        min: `${ord((x.periodDescriptor || {}).number || x.period || 0)} ${x.timeInPeriod || ""}`.trim(),
        sc: x.awayScore != null ? `${x.awayScore}-${x.homeScore}` : "",
      })).filter(x => x.name),
    };
  });
}

// NBA: each side's top scorer so far.
const lead = x => {
  const p = ((((x.leaders || []).find(l => l.name === "points") || {}).leaders) || [])[0];
  return p && p.athlete ? { team: x.team.name || x.team.displayName || "", name: p.athlete.displayName || "", line: `${p.displayValue} pts` } : null;
};
async function espn(key) {
  const [path, q] = ESPN[key].split("?");
  const d = await json(`https://site.api.espn.com/apis/site/v2/sports/${path}/scoreboard${q ? "?" + q : ""}`);
  return (d.events || []).flatMap(e => {
    const c = (e.competitions || [])[0] || {}, st = (c.status || e.status || {}).type || {};
    if (st.state !== "in" && st.state !== "post") return [];
    const side = h => (c.competitors || []).find(x => x.homeAway === h) || {};
    const H = side("home"), A = side("away"), sc = x => x.score == null || x.score === "" ? null : x.score;
    if (!H.team || !A.team) return [];
    const live = st.state === "in";
    return [{ key, start: c.date || e.date, done: !live, home: H.team.displayName || "", away: A.team.displayName || "",
      hs: sc(H), as: sc(A), clock: live ? st.shortDetail || "" : "", ...(key === "basketball_nba" ? { leaders: [lead(A), lead(H)].filter(Boolean) } : {}) }];
  });
}

// Cricket: CricketData.org (CricAPI), which needs CRICKETDATA_KEY (free plan: 100 calls a day).
// Its match list is long (club and associate games first), so it is read only to find the CricketData ids of
// the big games in play (at most 4 pages, cached 6 hours). Each found match is then polled on its own,
// at most every 15 minutes. Two Tests on the same day come to about 70 calls.
// Sent with key "cricket"; the page matches it to the right cricket league by team names.
const CD = "https://api.cricapi.com/v1/";
const norm = t => String(t || "").toLowerCase().replace(/[^a-z ]/g, "").trim();
const sameSide = (a, b) => { const x = norm(a), y = norm(b); return x === y || (x.startsWith(y + " ") || y.startsWith(x + " ")) && /women/.test(x) === /women/.test(y); };
const pairs = (m, g) => (m.teams || []).length === 2 && ((sameSide(m.teams[0], g.home) && sameSide(m.teams[1], g.away)) || (sameSide(m.teams[0], g.away) && sameSide(m.teams[1], g.home)));

async function cdGet(env, path) {
  const r = await fetch(`${CD}${path}${path.includes("?") ? "&" : "?"}apikey=${encodeURIComponent(env.CRICKETDATA_KEY)}`);
  if (!r.ok) throw new Error("cricketdata " + r.status);
  const d = await r.json();
  if (d.status && d.status !== "success") throw new Error("cricketdata " + (d.reason || d.status));
  return d;
}

async function cachedJSON(request, name, ttl, waitUntil, load) {
  const cache = caches.default, ck = new Request(new URL("/api/cache/" + name, request.url).toString());
  const hit = await cache.match(ck);
  if (hit) return hit.json();
  const v = await load();
  waitUntil(cache.put(ck, new Response(JSON.stringify(v), { headers: { "Cache-Control": `public, max-age=${ttl}` } })));
  return v;
}

function toGame(m) {
  const [home, away] = m.teams;
  // "England Inning 1" -> that team's innings, joined like "325 & 180/4 (52 ov)".
  const inn = t => (m.score || []).filter(x => norm(x.inning).startsWith(norm(t)))
    .map((x, i, a) => `${x.r}${x.w < 10 ? "/" + x.w : ""}${i === a.length - 1 && !m.matchEnded && x.w < 10 ? ` (${x.o} ov)` : ""}`).join(" & ");
  return { key: "cricket", start: (m.dateTimeGMT || "") + (/Z$/.test(m.dateTimeGMT || "") ? "" : "Z"), done: !!m.matchEnded,
    home, away, hs: inn(home), as: inn(away), clock: m.matchEnded ? "" : "Live", status: m.status || "" };
}

async function cricket(env, request, waitUntil, big) {
  const key = big.map(g => g.home + "-" + g.away).sort().join("|").replace(/[^A-Za-z|-]/g, "");
  const ids = await cachedJSON(request, "cricket-ids-" + key, 6 * 3600, waitUntil, async () => {
    const found = {};
    for (let off = 0; off < 100 && Object.keys(found).length < big.length; off += 25) {
      const list = (await cdGet(env, `currentMatches?offset=${off}`)).data || [];
      for (const m of list) for (const g of big) if (pairs(m, g)) found[g.home + g.away] = m.id;
      if (list.length < 25) break;
    }
    return Object.values(found);
  });
  const games = await Promise.all(ids.map(id => cachedJSON(request, "cricket-match-" + id, 900, waitUntil, async () => {
    const m = (await cdGet(env, `match_info?id=${encodeURIComponent(id)}`)).data;
    return m && m.matchStarted && (m.teams || []).length === 2 ? toGame(m) : null;
  }).catch(() => null)));
  return games.filter(Boolean);
}

// ESPN's public scoreboard header (no key, no Odds API credits). The Odds API has no scores for cricket or MMA.
// Cricket: every live international from ESPNcricinfo in one call. MMA: one entry per fight (UFC, PFL...).
// ESPN can refuse some addresses or headers from Cloudflare's servers, so try a few until one answers.
async function espnHeader(q) {
  const tries = [
    [`https://site.api.espn.com/apis/v2/scoreboard/header?${q}`, {}],
    [`https://site.web.api.espn.com/apis/v2/scoreboard/header?${q}`, {}],
    [`https://site.api.espn.com/apis/v2/scoreboard/header?${q}`, { "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36", Accept: "application/json" }],
  ];
  const fails = [];
  for (const [url, headers] of tries) {
    try {
      const r = await fetch(url, { headers });
      if (r.ok) return ((((await r.json()).sports) || [])[0] || {}).leagues || [];
      fails.push(`${new URL(url).host}${headers["User-Agent"] ? " (browser UA)" : ""} ${r.status}`);
    } catch (e) { fails.push(`${new URL(url).host} ${e.message}`); }
  }
  throw new Error("ESPN header " + fails.join(", "));
}
const evState = e => (e.fullStatus && e.fullStatus.type && e.fullStatus.type.state) || e.status || "";
const sides = e => { const cs = e.competitors || [], H = cs.find(x => x.homeAway === "home") || cs[0] || {}, A = cs.find(x => x.homeAway === "away") || cs[1] || {}; return [H, A]; };

async function espnCricket() {
  const out = [];
  for (const l of await espnHeader("sport=cricket")) for (const e of l.events || []) {
    const st = evState(e); if (st !== "in" && st !== "post") continue;
    const [H, A] = sides(e); if (!H.displayName || !A.displayName) continue;
    const fs = e.fullStatus || {}, t = fs.type || {}, live = st === "in";
    // "127 & 285/7 (102.4 ov, target 282)" -> "127 & 285/7 (102.4 ov)"
    const sc = x => x.score ? String(x.score).replace(/,\s*target\s*\d+/i, "").trim() : null;
    const brk = /stumps|lunch|tea|innings break|rain|delay|drinks/i.exec(`${t.shortDetail || ""} ${t.description || ""}`);
    // Multi-day games (Tests) may be listed by another day's start, so the page matches them over a wider window.
    const multi = Date.parse(e.endDate) - Date.parse(e.date) > 30 * 3600e3 || /\btest\b/i.test(`${e.description || ""} ${e.name || ""} ${l.name || ""}`);
    out.push({ key: "cricket", multi, start: e.date, done: !live, home: H.displayName, away: A.displayName, hs: sc(H), as: sc(A),
      clock: live ? (brk ? brk[0].replace(/^\w/, c => c.toUpperCase()) : "Live") : "", status: fs.summary || e.summary || "",
      win: H.winner ? "h" : A.winner ? "a" : "" });
  }
  return out;
}

async function cricketSoon(env, request) {
  try {
    const sp = await (await env.ASSETS.fetch(new URL("/data/sports.json", request.url))).json(), now = Date.now();
    return (sp.sports || []).some(s => /^cricket_(test_match|odi|international_t20|ipl)$/.test(s.key) && (s.games || []).some(g => {
      const t = Date.parse(g.start); return t > now - 5 * 86400e3 && t < now + 2 * 86400e3 && g.status !== "final";
    }));
  } catch { return false; }
}

// MMA fights started in the last 8 hours (fight cards run long), per data/sports.json.
async function mmaLive(env, request) {
  try {
    const sp = await (await env.ASSETS.fetch(new URL("/data/sports.json", request.url))).json(), now = Date.now();
    return (sp.sports || []).some(s => s.key === "mma_mixed_martial_arts" && (s.games || []).some(g => {
      const t = Date.parse(g.start); return t <= now + 3600e3 && t > now - 8 * 3600e3;
    }));
  } catch { return false; }
}

async function espnMMA() {
  const seen = new Set(), out = [];
  const lists = await Promise.allSettled(["sport=mma", "sport=mma&league=ufc"].map(espnHeader));
  for (const p of lists) if (p.status === "fulfilled") for (const l of p.value) for (const e of l.events || []) {
    const id = String(e.competitionId || e.id); const st = evState(e); if ((st !== "in" && st !== "post") || seen.has(id)) continue; seen.add(id);
    const [H, A] = sides(e); if (!H.displayName || !A.displayName) continue;
    const fs = e.fullStatus || {}, live = st === "in", r = fs.result || {}, rd = fs.period ? `R${fs.period}` : "";
    const w = H.winner ? "h" : A.winner ? "a" : "";
    // Fights have no score: the winner gets W, the loser L. A finished fight with no winner is a draw or no contest.
    const hs = live ? null : w ? (w === "h" ? "W" : "L") : "D", as = live ? null : w ? (w === "a" ? "W" : "L") : "D";
    const how = [r.displayName, r.displayDescription && r.displayDescription !== r.displayName ? `(${r.displayDescription})` : "",
      rd && fs.displayClock ? `${rd} ${fs.displayClock}` : ""].filter(Boolean).join(" ");
    out.push({ key: "mma_mixed_martial_arts", start: e.date, done: !live, home: H.displayName, away: A.displayName, hs, as,
      clock: live ? [rd, fs.displayClock && fs.displayClock !== "-" ? fs.displayClock : ""].filter(Boolean).join(" ") || "Live" : "",
      status: live ? "" : w ? `${(w === "h" ? H : A).displayName} won${how ? " by " + how : ""}` : how || "Draw / no contest", win: w });
  }
  // The header can leave fights out on a long card, so also read the UFC and PFL scoreboards (one event per card,
  // one competition per fight). They have no finish method, so header entries win where both have a fight.
  const boards = await Promise.allSettled(["ufc", "pfl"].map(l => json(`https://site.api.espn.com/apis/site/v2/sports/mma/${l}/scoreboard`)));
  for (const b of boards) if (b.status === "fulfilled") for (const ev of b.value.events || []) for (const c of ev.competitions || []) {
    const t = (c.status || {}).type || {}, st = t.state, id = String(c.id);
    if ((st !== "in" && st !== "post") || seen.has(id)) continue; seen.add(id);
    const cs = [...(c.competitors || [])].sort((a, b) => (a.order || 0) - (b.order || 0));
    const nm = x => (x && (x.athlete || {}).displayName) || (x && x.displayName) || "", H = cs[0], A = cs[1];
    if (!nm(H) || !nm(A)) continue;
    const live = st === "in", w = H.winner ? "h" : A.winner ? "a" : "", fs = c.status || {}, rd = fs.period ? `R${fs.period}` : "";
    const ck = fs.displayClock && fs.displayClock !== "-" ? fs.displayClock : "";
    out.push({ key: "mma_mixed_martial_arts", start: c.startDate || c.date || ev.date, done: !live, home: nm(H), away: nm(A),
      hs: live ? null : w ? (w === "h" ? "W" : "L") : "D", as: live ? null : w ? (w === "a" ? "W" : "L") : "D",
      clock: live ? [rd, ck].filter(Boolean).join(" ") || "Live" : "",
      status: live ? "" : w ? `${nm(w === "h" ? H : A)} won${rd && ck ? ` (${rd} ${ck})` : ""}` : "Draw / no contest", win: w });
  }
  return out;
}

// Big cricket games under way (Tests run 5 days), per data/sports.json.
async function cricketLive(env, request) {
  try {
    const sp = await (await env.ASSETS.fetch(new URL("/data/sports.json", request.url))).json(), now = Date.now();
    return (sp.sports || []).filter(s => /^cricket_(test_match|odi|international_t20|ipl)$/.test(s.key)).flatMap(s => (s.games || []).filter(g => {
      const t = Date.parse(g.start), len = s.key === "cricket_test_match" ? 5 * 86400e3 : 10 * 3600e3;
      return t <= now && t > now - len && g.status !== "final";
    }));
  } catch { return []; }
}

// Leagues on ESPN with a game that started in the last 5 hours and isn't marked final.
async function liveLeagues(env, request) {
  try {
    const sp = await (await env.ASSETS.fetch(new URL("/data/sports.json", request.url))).json(), now = Date.now();
    return (sp.sports || []).filter(s => ESPN[s.key] && (s.games || []).some(g => {
      const t = Date.parse(g.start); return t <= now && t > now - 5 * 3600e3 && g.status !== "final";
    })).map(s => s.key).slice(0, 12); // keep well under the Worker's subrequest limit
  } catch { return []; }
}

export async function onRequestGet({ env, request, waitUntil }) {
  const headers = { "Content-Type": "application/json", "Cache-Control": "public, max-age=30" };
  const cache = caches.default, key = new Request(new URL("/api/clock-cache", request.url).toString());
  const hit = await cache.match(key);
  if (hit) return hit;
  const errors = []; // feed problems, shown in the response to help diagnose missing scores
  const parts = await Promise.allSettled([nhl(), ...(await liveLeagues(env, request)).map(espn),
    // Cricket from ESPN first; CricketData (100 calls a day) only if ESPN has nothing.
    // The Odds API sometimes lists a Test that is already under way by its next day's start, so ESPN is asked
    // whenever any big cricket game is on the schedule within 5 days; CricketData only for games already started.
    cricketSoon(env, request).then(async soon => {
      if (!soon) return [];
      const e = await espnCricket().catch(x => { errors.push("cricket: " + String(x && x.message || x).slice(0, 160)); return []; });
      if (!e.length) errors.push("cricket: ESPN had no live or finished matches");
      if (e.length || !env.CRICKETDATA_KEY) return e;
      const big = await cricketLive(env, request);
      return big.length ? cricket(env, request, waitUntil, big) : [];
    }),
    mmaLive(env, request).then(on => on ? espnMMA() : [])]);
  const games = parts.flatMap(p => p.status === "fulfilled" ? p.value : []);
  for (const p of parts) if (p.status === "rejected") errors.push(String(p.reason && p.reason.message || p.reason).slice(0, 160));
  const res = new Response(JSON.stringify({ updated: new Date().toISOString(), games, errors }), { headers });
  waitUntil(cache.put(key, res.clone()));
  return res;
}
