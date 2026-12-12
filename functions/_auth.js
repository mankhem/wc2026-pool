// Shared helpers for the admin login. Users come from Cloudflare environment variables:
// ADMIN_USER / ADMIN_PASS (required) and optionally ADMIN2_USER / ADMIN2_PASS for a second person.
// SESSION_SECRET signs the login cookie (any long random text).
const enc = new TextEncoder();
const DAY = 86400;

async function hmac(secret, msg) {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode(msg));
  return btoa(String.fromCharCode(...new Uint8Array(sig))).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
}

function same(a, b) {
  a = String(a); b = String(b);
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return diff === 0;
}

export function users(env) {
  const out = [];
  if (env.ADMIN_USER && env.ADMIN_PASS) out.push([env.ADMIN_USER, env.ADMIN_PASS]);
  if (env.ADMIN2_USER && env.ADMIN2_PASS) out.push([env.ADMIN2_USER, env.ADMIN2_PASS]);
  return out;
}

export function checkPassword(env, user, pass) {
  let ok = false;
  for (const [u, p] of users(env)) if (same(u.toLowerCase(), String(user).toLowerCase()) & same(p, pass)) ok = true;
  return ok;
}

export async function makeCookie(env, user) {
  const payload = btoa(JSON.stringify({ u: user, exp: Math.floor(Date.now() / 1000) + 7 * DAY }));
  const sig = await hmac(env.SESSION_SECRET, payload);
  return `sje_admin=${payload}.${sig}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=${7 * DAY}`;
}

export const clearCookie = "sje_admin=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0";

export async function currentUser(env, request) {
  if (!env.SESSION_SECRET) return null;
  const m = (request.headers.get("Cookie") || "").match(/(?:^|;\s*)sje_admin=([^;]+)/);
  if (!m) return null;
  const [payload, sig] = m[1].split(".");
  if (!payload || !sig || !same(sig, await hmac(env.SESSION_SECRET, payload))) return null;
  try {
    const data = JSON.parse(atob(payload));
    return data.exp > Date.now() / 1000 ? data.u : null;
  } catch { return null; }
}

export const json = (data, status = 200, headers = {}) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...headers } });
