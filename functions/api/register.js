// Free sign-up: a visitor enters their email and gets in.
// Without RESEND_API_KEY: instant (email saved, signed in right away).
// With RESEND_API_KEY (+ MAIL_FROM, e.g. "Swami Ji <picks@swamijisportsedge.com>"): a 6-digit code is emailed first;
// the visitor confirms it at /api/verify. Members are stored in KV as member:<email>.
import { json, makeMemberCookie, normEmail } from "../_auth.js";

const HOUR = 3600;

async function limited(env, request) {
  const ip = request.headers.get("CF-Connecting-IP") || "x";
  const k = `rl:reg:${ip}:${Math.floor(Date.now() / 3600e3)}`;
  const n = +(await env.CONTENT.get(k) || 0);
  if (n >= 20) return true;
  await env.CONTENT.put(k, String(n + 1), { expirationTtl: 2 * HOUR });
  return false;
}

export async function saveMember(env, email, extra = {}) {
  const key = "member:" + email, old = await env.CONTENT.get(key, "json");
  const rec = { email, created: old?.created || new Date().toISOString(), tier: old?.tier || "free", verified: !!(old?.verified || extra.verified), last: new Date().toISOString() };
  await env.CONTENT.put(key, JSON.stringify(rec));
  return rec;
}

export async function onRequestPost({ request, env }) {
  if (!env.CONTENT || !env.SESSION_SECRET) return json({ error: "Sign-up is not set up yet." }, 503);
  let body; try { body = await request.json(); } catch { return json({ error: "Bad data" }, 400); }
  const email = normEmail(body.email);
  if (!email) return json({ error: "Please enter a valid email." }, 400);
  if (await limited(env, request)) return json({ error: "Too many tries. Please wait a bit." }, 429);

  if (env.RESEND_API_KEY && env.MAIL_FROM) {
    const code = String(100000 + (crypto.getRandomValues(new Uint32Array(1))[0] % 900000));
    await env.CONTENT.put("code:" + email, JSON.stringify({ code, tries: 0 }), { expirationTtl: 15 * 60 });
    const r = await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: { Authorization: `Bearer ${env.RESEND_API_KEY}`, "Content-Type": "application/json" },
      body: JSON.stringify({ from: env.MAIL_FROM, to: [email], subject: `Your Swami Ji code: ${code}`,
        html: `<div style="font-family:sans-serif;font-size:16px">Your Swami Ji Sports Edge code is<p style="font-size:32px;font-weight:700;letter-spacing:4px">${code}</p>It works for 15 minutes. If you didn't ask for it, ignore this email.</div>` }),
    });
    if (!r.ok) return json({ error: "Could not send the code. Please try again." }, 502);
    return json({ ok: true, need: "code" });
  }
  const rec = await saveMember(env, email);
  return json({ ok: true, member: { email, tier: rec.tier } }, 200, { "Set-Cookie": await makeMemberCookie(env, email, rec.tier) });
}
