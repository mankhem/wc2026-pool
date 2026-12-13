// Admin only: list of signed-up emails. ?csv=1 downloads a spreadsheet file.
import { currentUser, json } from "../_auth.js";

export async function onRequestGet({ request, env }) {
  if (!(await currentUser(env, request))) return json({ error: "Please log in again." }, 401);
  const out = [];
  let cursor;
  do {
    const page = await env.CONTENT.list({ prefix: "member:", cursor, limit: 1000 });
    for (const k of page.keys) { const v = await env.CONTENT.get(k.name, "json"); if (v) out.push(v); }
    cursor = page.list_complete ? null : page.cursor;
  } while (cursor && out.length < 20000);
  out.sort((a, b) => String(b.created).localeCompare(String(a.created)));
  if (new URL(request.url).searchParams.get("csv")) {
    const q = v => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const csv = ["email,signed_up,tier,verified,last_seen", ...out.map(m => [m.email, m.created, m.tier, m.verified ? "yes" : "no", m.last].map(q).join(","))].join("\n");
    return new Response(csv, { headers: { "Content-Type": "text/csv; charset=utf-8", "Content-Disposition": 'attachment; filename="swamiji-members.csv"', "Cache-Control": "no-store" } });
  }
  return json({ count: out.length, members: out.slice(0, 500) });
}
