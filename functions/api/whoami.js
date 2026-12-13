// Is this visitor a signed-up member? Admins count as members too.
import { json, currentMember, currentUser, clearMemberCookie } from "../_auth.js";

export async function onRequestGet({ request, env }) {
  const m = await currentMember(env, request);
  if (m) return json({ member: m });
  const admin = await currentUser(env, request);
  if (admin) return json({ member: { email: admin, tier: "admin" } });
  return json({ member: null, codeLogin: !!(env.RESEND_API_KEY && env.MAIL_FROM) });
}

export async function onRequestDelete() { // sign out
  return json({ ok: true }, 200, { "Set-Cookie": clearMemberCookie });
}
