// Free game clocks, live scores and scorers straight from the leagues' own public feeds.
// NBA: period + clock + top scorer per team. NHL: period + clock + goal scorers.
// No API key and no Odds API credits. Cached for 30 seconds so a busy site makes ~2 calls a minute.
const NBA = "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json";
const NHL = "https://api-web.nhle.com/v1/score/now";

async function json(url) {
  const r = await fetch(url, { headers: { "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36", Accept: "application/json", Referer: url.includes("nba.com") ? "https://www.nba.com/" : "https://www.nhl.com/", Origin: url.includes("nba.com") ? "https://www.nba.com" : "https://www.nhl.com" } });
  if (!r.ok) throw new Error(url + " " + r.status);
  return r.json();
}
const ord = n => n === 1 ? "1st" : n === 2 ? "2nd" : n === 3 ? "3rd" : n + "th";
// "PT05M12.00S" -> "5:12"
const isoClock = s => { const m = /PT(\d+)M([\d.]+)S/.exec(s || ""); return m ? `${+m[1]}:${String(Math.floor(+m[2])).padStart(2, "0")}` : ""; };

async function nba() {
  const d = await json(NBA);
  return ((d.scoreboard || {}).games || []).filter(g => g.gameStatus >= 2).map(g => {
    const live = g.gameStatus === 2, p = g.period || 0, c = isoClock(g.gameClock);
    const per = p > 4 ? (p === 5 ? "OT" : (p - 4) + "OT") : "Q" + p;
    const lead = (L, t) => L && L.name ? { team: t, name: L.name, line: `${L.points} pts, ${L.rebounds} reb, ${L.assists} ast` } : null;
    const gl = g.gameLeaders || {};
    return {
      key: "basketball_nba", start: g.gameTimeUTC, done: !live,
      home: `${g.homeTeam.teamCity} ${g.homeTeam.teamName}`, away: `${g.awayTeam.teamCity} ${g.awayTeam.teamName}`,
      hs: g.homeTeam.score, as: g.awayTeam.score,
      clock: live ? (/half/i.test(g.gameStatusText) ? "Halftime" : c && c !== "0:00" ? `${per} ${c}` : `End ${per}`) : "",
      leaders: [lead(gl.awayLeaders, g.awayTeam.teamName), lead(gl.homeLeaders, g.homeTeam.teamName)].filter(Boolean),
    };
  });
}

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

export async function onRequestGet({ request, waitUntil }) {
  const headers = { "Content-Type": "application/json", "Cache-Control": "public, max-age=30" };
  const cache = caches.default, key = new Request(new URL("/api/clock-cache", request.url).toString());
  const hit = await cache.match(key);
  if (hit) return hit;
  const parts = await Promise.allSettled([nba(), nhl()]);
  const games = parts.flatMap(p => p.status === "fulfilled" ? p.value : []);
  const res = new Response(JSON.stringify({ updated: new Date().toISOString(), games }), { headers });
  waitUntil(cache.put(key, res.clone()));
  return res;
}
