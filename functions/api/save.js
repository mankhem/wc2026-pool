// Admin only: save the free pick, news posts or site settings.
import { currentUser, json } from "../_auth.js";
import { archiveOld } from "../_freepick.js";

const clip = (v, n) => String(v ?? "").slice(0, n);
const color = v => (/^#[0-9a-f]{6}$/i.test(v) ? v : "#333333");
const url = v => (/^https:\/\/[^\s"'<>]+$/.test(v || "") ? v : "");

const clean = {
  "free-pick": v => ({
    label: clip(v.label, 40), game: clip(v.game, 80), league: clip(v.league, 60), pick: clip(v.pick, 80),
    odds: clip(v.odds, 12), short: clip(v.short, 24), date: /^\d{4}-\d{2}-\d{2}$/.test(v.date) ? v.date : "",
    time: clip(v.time, 30), result: ["", "win", "loss", "push"].includes(v.result) ? v.result : "",
    sport: clip(v.sport, 40), note: clip(v.note, 600), called: /^\d{4}-\d{2}-\d{2}$/.test(v.called) ? v.called : new Date().toISOString().slice(0, 10),
    updated: new Date().toISOString(),
    colors: [color(v.colors?.[0]), color(v.colors?.[1])],
  }),
  news: v => ({
    posts: (Array.isArray(v.posts) ? v.posts : []).slice(0, 30).map(p => ({
      tag: clip(p.tag, 30), sport: clip(p.sport, 40), date: /^\d{4}-\d{2}-\d{2}$/.test(p.date) ? p.date : "",
      title: clip(p.title, 140), body: clip(p.body, 6000), featured: !!p.featured,
    })),
    updated: new Date().toISOString(),
  }),
  parlay: v => {
    const one = c => ({
      title: clip(c.title, 60), date: /^\d{4}-\d{2}-\d{2}$/.test(c.date) ? c.date : "", note: clip(c.note, 300),
      result: ["", "win", "loss", "push"].includes(c.result) ? c.result : "",
      legs: (Array.isArray(c.legs) ? c.legs : []).slice(0, 8).map(l => ({ game: clip(l.game, 80), pick: clip(l.pick, 80), odds: clip(l.odds, 8).trim() }))
        .filter(l => l.pick && /^[+-]?\d{3,5}$/.test(l.odds)),
    });
    const cards = (Array.isArray(v.cards) ? v.cards : [v]).slice(0, 3).map(one).filter(c => c.legs.length >= 2);
    return { cards };
  },
  settings: v => ({
    discord: url(v.discord), signupForm: url(v.signupForm), signupField: /^entry\.\d+$/.test(v.signupField || "") ? v.signupField : "",
  }),
};

export async function onRequestPost({ request, env }) {
  const user = await currentUser(env, request);
  if (!user) return json({ error: "Please log in again." }, 401);
  let body;
  try { body = await request.json(); } catch { return json({ error: "Bad data" }, 400); }
  if (!clean[body.key] || typeof body.value !== "object") return json({ error: "Unknown item" }, 400);
  const value = clean[body.key](body.value);
  if (body.key === "free-pick") { try { await archiveOld(env, request.url, value); } catch {} }
  await env.CONTENT.put(body.key, JSON.stringify(value));
  await env.CONTENT.put("log:" + Date.now(), JSON.stringify({ user, key: body.key }), { expirationTtl: 60 * 60 * 24 * 90 });
  return json({ ok: true, value });
}
