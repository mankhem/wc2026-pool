import { clearCookie, json } from "../_auth.js";
export const onRequestPost = () => json({ ok: true }, 200, { "Set-Cookie": clearCookie });
