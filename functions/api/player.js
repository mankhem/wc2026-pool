// Player search for the scoreboard: /api/player?q=lebron -> {players:[{name, team, league, sport}]}
// Uses ESPN's public search, so a player's name leads to their team's games. Cached for a day.
import { espnJSON, edgeCached } from "../_espn.js";

const OK = /^(nba|nfl|nhl|mlb|mens-college-basketball|college-football|[a-z]{3,4}\.[a-z0-9._]+)$/;
export async function onRequestGet({ request, waitUntil }) {
  const q = (new URL(request.url).searchParams.get("q") || "").trim().toLowerCase().replace(/\s+/g, " ").slice(0, 40);
  if (q.length < 3) return new Response('{"players":[]}', { headers: { "Content-Type": "application/json" } });
  return edgeCached(request, waitUntil, "player-" + encodeURIComponent(q), 86400, async () => {
    const d = await espnJSON(`https://site.web.api.espn.com/apis/search/v2?type=player&limit=10&query=${encodeURIComponent(q)}`);
    return { players: (d.results || []).filter(r => r.type === "player").flatMap(r => r.contents || [])
      .filter(p => p.displayName && p.subtitle && OK.test(p.defaultLeagueSlug || ""))
      .map(p => ({ name: p.displayName, team: p.subtitle, league: p.defaultLeagueSlug, sport: p.sport || "" })) };
  });
}
