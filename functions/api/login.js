import { checkPassword, makeCookie, json, users } from "../_auth.js";

export async function onRequestPost({ request, env }) {
  if (!users(env).length || !env.SESSION_SECRET || !env.CONTENT)
    return json({ error: "Admin is not set up yet. Add ADMIN_USER, ADMIN_PASS, SESSION_SECRET and the CONTENT KV binding in Cloudflare." }, 500);
  let body = {};
  try { body = await request.json(); } catch {}
  if (!checkPassword(env, body.user || "", body.pass || "")) {
    await new Promise(r => setTimeout(r, 1200)); // slows down password guessing
    return json({ error: "Wrong username or password." }, 401);
  }
  return json({ ok: true, user: body.user }, 200, { "Set-Cookie": await makeCookie(env, body.user) });
}
