// League top scorers (Serie A, Premier League, La Liga, Champions League) from football-data.org.
// Uses the same FOOTBALL_DATA_TOKEN; cached 6 hours, so it is about 16 calls a day.
const COMPS = { soccer_italy_serie_a: "SA", soccer_epl: "PL", soccer_spain_la_liga: "PD", soccer_uefa_champs_league: "CL" };

export async function onRequestGet({ env, request, waitUntil }) {
  const headers = { "Content-Type": "application/json", "Cache-Control": "public, max-age=3600" };
  const lk = new URL(request.url).searchParams.get("league") || "";
  const code = COMPS[lk];
  if (!code || !env.FOOTBALL_DATA_TOKEN) return new Response('{"scorers":[]}', { headers });
  const cache = caches.default, key = new Request(new URL("/api/scorers-cache/" + code, request.url).toString());
  const hit = await cache.match(key);
  if (hit) return hit;
  const r = await fetch(`https://api.football-data.org/v4/competitions/${code}/scorers?limit=10`, { headers: { "X-Auth-Token": env.FOOTBALL_DATA_TOKEN } });
  if (!r.ok) return new Response('{"scorers":[]}', { headers: { ...headers, "Cache-Control": "no-store" } });
  const d = await r.json();
  const scorers = (d.scorers || []).map(s => ({ name: (s.player || {}).name || "", team: (s.team || {}).shortName || (s.team || {}).name || "",
    goals: s.goals ?? 0, assists: s.assists ?? null, played: s.playedMatches ?? null })).filter(s => s.name);
  const res = new Response(JSON.stringify({ updated: new Date().toISOString(), scorers }), { headers: { ...headers, "Cache-Control": "public, max-age=21600" } });
  waitUntil(cache.put(key, res.clone()));
  return res;
}
