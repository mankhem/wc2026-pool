import { currentUser, json } from "../_auth.js";
export async function onRequestGet({ request, env }) {
  const user = await currentUser(env, request);
  return user ? json({ user }) : json({ error: "Not logged in" }, 401);
}
