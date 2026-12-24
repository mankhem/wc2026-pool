// The Odds API sport key -> ESPN public scoreboard path (+ query for the full college slate).
// Shared by api/clock.js (live scores) and api/gameday.js / api/game.js (lineups, previews, recaps).
export const ESPN = {
  basketball_nba: "basketball/nba",
  americanfootball_nfl: "football/nfl", americanfootball_ncaaf: "football/college-football?groups=80&limit=300",
  basketball_ncaab: "basketball/mens-college-basketball?groups=50&limit=400", baseball_mlb: "baseball/mlb",
  soccer_epl: "soccer/eng.1", soccer_spain_la_liga: "soccer/esp.1", soccer_italy_serie_a: "soccer/ita.1",
  soccer_germany_bundesliga: "soccer/ger.1", soccer_france_ligue_one: "soccer/fra.1", soccer_netherlands_eredivisie: "soccer/ned.1",
  soccer_portugal_primeira_liga: "soccer/por.1", soccer_mexico_ligamx: "soccer/mex.1", soccer_usa_mls: "soccer/usa.1",
  soccer_spl: "soccer/sco.1", soccer_belgium_first_div: "soccer/bel.1", soccer_brazil_campeonato: "soccer/bra.1",
  soccer_argentina_primera_division: "soccer/arg.1", soccer_saudi_arabia_pro_league: "soccer/ksa.1",
  soccer_uefa_champs_league: "soccer/uefa.champions", soccer_uefa_europa_league: "soccer/uefa.europa",
  soccer_uefa_europa_conference_league: "soccer/uefa.europa.conf", soccer_uefa_nations_league: "soccer/uefa.nations",
  soccer_fifa_world_cup: "soccer/fifa.world", soccer_fa_cup: "soccer/eng.fa", soccer_england_efl_cup: "soccer/eng.league_cup",
  soccer_spain_copa_del_rey: "soccer/esp.copa_del_rey", soccer_italy_coppa_italia: "soccer/ita.coppa_italia",
  soccer_germany_dfb_pokal: "soccer/ger.dfb_pokal", soccer_france_coupe_de_france: "soccer/fra.coupe_de_france",
};
// NHL live scores come from the NHL's own feed, so it is only used for the lineups/previews/recaps lists.
export const GAMEDAY = { ...ESPN, icehockey_nhl: "hockey/nhl" };

const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36";
export async function espnJSON(url) {
  const r = await fetch(url, { headers: { "User-Agent": UA, Accept: "application/json" } });
  if (!r.ok) throw new Error("espn " + r.status);
  return r.json();
}
// Only links to ESPN's own pages are passed on.
export const espnLink = u => /^https?:\/\/(www\.)?espn\.(com|co\.uk)\//.test(u || "") ? u.replace(/^http:/, "https:") : "";

export async function edgeCached(request, waitUntil, name, ttl, load) {
  const headers = { "Content-Type": "application/json", "Cache-Control": `public, max-age=${ttl}` };
  const cache = caches.default, ck = new Request(new URL("/api/cache/" + name, request.url).toString());
  const hit = await cache.match(ck);
  if (hit) return hit;
  try {
    const res = new Response(JSON.stringify(await load()), { headers });
    waitUntil(cache.put(ck, res.clone()));
    return res;
  } catch (e) {
    return new Response(JSON.stringify({ error: String(e && e.message || e).slice(0, 160) }), { headers: { ...headers, "Cache-Control": "no-store" } });
  }
}
