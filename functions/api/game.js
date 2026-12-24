// One game's starting lineups and preview. /api/game?league=basketball_nba&event=401910172
// Source: ESPN's public game summary. Only the preview's headline and short description are passed on, with a link
// to the full story. Soccer lineups come out about an hour before kickoff; basketball starters once the game tips off.
import { GAMEDAY, espnJSON, espnLink, edgeCached } from "../_espn.js";

export async function onRequestGet({ request, waitUntil }) {
  const q = new URL(request.url).searchParams, lk = q.get("league") || "", ev = q.get("event") || "";
  if (!Object.hasOwn(GAMEDAY, lk) || !/^\d{4,12}$/.test(ev)) return new Response("{}", { status: 400, headers: { "Content-Type": "application/json" } });
  return edgeCached(request, waitUntil, `game-${lk}-${ev}`, 120, async () => {
    const d = await espnJSON(`https://site.api.espn.com/apis/site/v2/sports/${GAMEDAY[lk].split("?")[0]}/summary?event=${ev}`);
    const a = d.article || {}, preview = /preview/i.test(a.type || "")
      ? { title: a.headline || "", text: a.description || "", link: espnLink(((a.links || {}).web || {}).href) } : null;
    return { lineups: lineups(d), preview };
  });
}

function lineups(d) {
  const man = p => ({ name: (p.athlete || {}).displayName || "", pos: (p.position || (p.athlete || {}).position || {}).abbreviation || "",
    no: p.jersey || (p.athlete || {}).jersey || "" });
  // Soccer and baseball list their starters under rosters; basketball under the box score.
  let teams = (d.rosters || []).map(r => ({ team: (r.team || {}).displayName || "", side: r.homeAway || "", formation: r.formation || "",
    players: (r.roster || []).filter(p => p.starter).map(man) }));
  if (!teams.some(t => t.players.length)) teams = ((d.boxscore || {}).players || []).map(t => ({ team: (t.team || {}).displayName || "", side: "", formation: "",
    players: ((t.statistics || [])[0] || { athletes: [] }).athletes?.filter(p => p.starter).map(man) || [] }));
  return teams.map(t => ({ ...t, players: t.players.filter(p => p.name) })).filter(t => t.players.length);
}
