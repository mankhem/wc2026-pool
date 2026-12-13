// Confirms the 6-digit code from /api/register (only used when RESEND_API_KEY is set).
import { json, makeMemberCookie, normEmail } from "../_auth.js";
import { saveMember } from "./register.js";

export async function onRequestPost({ request, env }) {
  let body; try { body = await request.json(); } catch { return json({ error: "Bad data" }, 400); }
  const email = normEmail(body.email), code = String(body.code || "").trim();
  if (!email || !/^\d{6}$/.test(code)) return json({ error: "Enter the 6-digit code from the email." }, 400);
  const k = "code:" + email, rec = await env.CONTENT.get(k, "json");
  if (!rec) return json({ error: "That code expired. Ask for a new one." }, 400);
  if (rec.code !== code) {
    rec.tries++;
    if (rec.tries >= 5) await env.CONTENT.delete(k); else await env.CONTENT.put(k, JSON.stringify(rec), { expirationTtl: 15 * 60 });
    return json({ error: "Wrong code. Check the email and try again." }, 400);
  }
  await env.CONTENT.delete(k);
  const m = await saveMember(env, email, { verified: true });
  return json({ ok: true, member: { email, tier: m.tier } }, 200, { "Set-Cookie": await makeMemberCookie(env, email, m.tier) });
}
