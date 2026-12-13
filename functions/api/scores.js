// Live soccer scores straight from football-data.org, cached for 60 seconds.
// Needs FOOTBALL_DATA_TOKEN in the Cloudflare project's Variables and Secrets.
// With the cache, a busy site still makes about one call a minute (free plan allows 10).
// Every top league the free plan covers.
const COMPS = { SA: "soccer_italy_serie_a", PL: "soccer_epl", PD: "soccer_spain_la_liga", CL: "soccer_uefa_champs_league",
  BL1: "soccer_germany_bundesliga", FL1: "soccer_france_ligue_one", DED: "soccer_netherlands_eredivisie", PPL: "soccer_portugal_primeira_liga",
  BSA: "soccer_brazil_campeonato", WC: "soccer_fifa_world_cup" };
const STATUS = { IN_PLAY: "live", PAUSED: "live", FINISHED: "final", AWARDED: "final" };

export async function onRequestGet({ env, request, waitUntil }) {
  const headers = { "Content-Type": "application/json", "Cache-Control": "public, max-age=60" };
  if (!env.FOOTBALL_DATA_TOKEN) return new Response('{"error":"not configured","matches":[]}', { status: 200, headers });
  const cache = caches.default;
  const key = new Request(new URL("/api/scores-cache", request.url).toString());
  const hit = await cache.match(key);
  if (hit) return hit;
  const d = new Date(), day = n => new Date(d.getTime() + n * 864e5).toISOString().slice(0, 10);
  const r = await fetch(`https://api.football-data.org/v4/matches?competitions=${Object.keys(COMPS).join(",")}&dateFrom=${day(-1)}&dateTo=${day(1)}`,
    { headers: { "X-Auth-Token": env.FOOTBALL_DATA_TOKEN } });
  if (!r.ok) return new Response(JSON.stringify({ error: "upstream " + r.status, matches: [] }), { status: 200, headers: { ...headers, "Cache-Control": "no-store" } });
  const data = await r.json();
  const matches = (data.matches || []).filter(m => COMPS[m.competition.code] && STATUS[m.status]).map(m => ({
    key: COMPS[m.competition.code], start: m.utcDate, status: STATUS[m.status], detail: m.status === "PAUSED" ? "HT" : "",
    home: m.homeTeam.name || "", away: m.awayTeam.name || "",
    homeShort: m.homeTeam.shortName || m.homeTeam.name || "", awayShort: m.awayTeam.shortName || m.awayTeam.name || "",
    hs: m.score.fullTime.home, as: m.score.fullTime.away,
  }));
  const res = new Response(JSON.stringify({ updated: new Date().toISOString(), matches }), { headers });
  waitUntil(cache.put(key, res.clone()));
  return res;
}
