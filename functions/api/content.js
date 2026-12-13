// Public: what the site shows. Anything saved in Admin wins over the files in data/.
import { json } from "../_auth.js";
export const KEYS = ["free-pick", "news", "settings", "parlay", "fp-history"];

export async function onRequestGet({ env }) {
  const out = {};
  if (env.CONTENT) for (const k of KEYS) out[k] = await env.CONTENT.get(k, "json");
  return json(out, 200, { "Cache-Control": "public, max-age=30" });
}
