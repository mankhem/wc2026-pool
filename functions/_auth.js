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

// ---- Site members (email sign-up). Cookie sje_member, signed with SESSION_SECRET, valid 1 year.
export async function makeMemberCookie(env, email, tier) {
  const payload = btoa(JSON.stringify({ e: email, t: tier || "free", exp: Math.floor(Date.now() / 1000) + 365 * DAY }));
  const sig = await hmac(env.SESSION_SECRET, payload);
  return `sje_member=${payload}.${sig}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${365 * DAY}`;
}
export const clearMemberCookie = "sje_member=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0";
export async function currentMember(env, request) {
  if (!env.SESSION_SECRET) return null;
  const m = (request.headers.get("Cookie") || "").match(/(?:^|;\s*)sje_member=([^;]+)/);
  if (!m) return null;
  const [payload, sig] = m[1].split(".");
  if (!payload || !sig || !same(sig, await hmac(env.SESSION_SECRET, payload))) return null;
  try { const d = JSON.parse(atob(payload)); return d.exp > Date.now() / 1000 ? { email: d.e, tier: d.t } : null; } catch { return null; }
}
export const normEmail = v => { const e = String(v || "").trim().toLowerCase(); return /^[^\s@<>"']{1,64}@[^\s@<>"']{1,190}\.[a-z]{2,24}$/.test(e) ? e : ""; };
