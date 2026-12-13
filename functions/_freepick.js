// When a new free pick is saved, the old one moves to the public track record (KV "fp-history").
// Its result is the one set in Admin, or worked out from the final score (schedule file first,
// then The Odds API scores endpoint, 2 credits, only if the schedule has no score).
const STOPW = new Set("fc cf ac as ss ssc sc afc cd rc ud rcd de la real club calcio the and hotspur united city albion hove wanderers 1907 1909 1913".split(" "));
const tw = n => { const w = String(n).normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().match(/[a-z0-9]+/g) || [];
  const f = w.filter(x => !STOPW.has(x) && x.length > 1); return new Set((f.length ? f : w).map(x => x.slice(0, 4))); };
const sameT = (a, b) => { const B = tw(b); for (const x of tw(a)) if (B.has(x)) return true; return false; };

export function grade(f, g) {
  if (!g || g.hs == null || g.as == null) return "";
  const h = +g.hs, a = +g.as, tot = h + a, pk = String(f.pick || ""), cmp = (x, y) => (x > y ? "win" : x < y ? "loss" : "push");
  let m;
  if ((m = /\bover\s*([\d.]+)/i.exec(pk))) return cmp(tot, +m[1]);
  if ((m = /\bunder\s*([\d.]+)/i.exec(pk))) return cmp(+m[1], tot);
  if (/both teams to score|\bbtts\b/i.test(pk)) return (/\bno\b/i.test(pk) ? h === 0 || a === 0 : h > 0 && a > 0) ? "win" : "loss";
  if (/^\s*draw\b/i.test(pk)) return h === a ? "win" : "loss";
  const team = pk.replace(/[-+][\d.]+.*$|\b(to win|ml|moneyline|win)\b.*$/gi, "");
  const side = sameT(team, g.home) ? "h" : sameT(team, g.away) ? "a" : null;
  if (!side) return "";
  const mine = side === "h" ? h : a, theirs = side === "h" ? a : h;
  if ((m = /([-+]\d+(?:\.\d+)?)\s*$/.exec(pk.replace(/\s*(goals?|points?|runs?)\s*$/i, "")))) return cmp(mine + +m[1], theirs);
  if (/\b(to win|ml|moneyline|win)\b/i.test(pk)) return mine > theirs ? "win" : mine < theirs ? "loss" : /soccer/.test(g.key) ? "loss" : "push";
  return "";
}

async function findGame(f, origin, env) {
  const t = String(f.game || "").split(/\s+(?:vs\.?|v\.?|-|@)\s+/i);
  if (t.length < 2) return null;
  const day = f.date ? Date.parse(f.date + "T12:00:00Z") : null;
  let sched;
  try { sched = await (await fetch(new URL("/data/sports.json", origin))).json(); } catch { return null; }
  for (const s of sched.sports || []) for (const g of s.games || []) {
    const hit = ((sameT(g.home, t[0]) && sameT(g.away, t[1])) || (sameT(g.home, t[1]) && sameT(g.away, t[0])))
      && (!day || Math.abs(Date.parse(g.start) - day) < 36 * 36e5);
    if (!hit) continue;
    const out = { ...g, key: s.key, group: s.group, league: s.title };
    if (out.hs == null && env.ODDS_API_KEY && /^[a-f0-9]{32}$/.test(g.id)) {
      try {
        const r = await fetch(`https://api.the-odds-api.com/v4/sports/${s.key}/scores?apiKey=${env.ODDS_API_KEY}&daysFrom=3&dateFormat=iso`);
        const e = r.ok ? (await r.json()).find(x => x.id === g.id) : null;
        if (e && e.completed) { out.hs = (e.scores || []).find(x => x.name === e.home_team)?.score ?? null; out.as = (e.scores || []).find(x => x.name === e.away_team)?.score ?? null; }
      } catch {}
    }
    return out;
  }
  return null;
}

export async function archiveOld(env, origin, next) {
  let old = await env.CONTENT.get("free-pick", "json");
  if (!old) { try { old = await (await fetch(new URL("/data/free-pick.json", origin))).json(); } catch { old = null; } }
  if (!old || !old.pick || !old.game || (old.game === next.game && old.pick === next.pick)) return;
  const hist = (await env.CONTENT.get("fp-history", "json")) || [];
  if (hist.some(h => h.game === old.game && h.pick === old.pick && h.called === (old.called || old.date))) return;
  const g = await findGame(old, origin, env);
  const final = g && g.hs != null ? `${g.home} ${g.hs}-${g.as} ${g.away}` : "";
  hist.unshift({
    called: old.called || old.date || "", gameDate: old.date || (g ? g.start.slice(0, 10) : ""),
    sport: old.sport || (g && g.group) || "", league: (g && g.league) || old.league || "",
    game: old.game, pick: old.pick, odds: old.odds || "", final, result: old.result || grade(old, g),
  });
  await env.CONTENT.put("fp-history", JSON.stringify(hist.slice(0, 200)));
}
