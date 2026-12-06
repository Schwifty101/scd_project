// API client. Base URL is runtime config (window.APP_CONFIG from /config.js), never hard-coded.
import { parseSSE } from "./render.js";

export const base = () => (globalThis.APP_CONFIG && globalThis.APP_CONFIG.apiBase) || "/api";
let token = globalThis.localStorage ? localStorage.getItem("token") : null;
export const setToken = (t) => { token = t; t ? localStorage.setItem("token", t) : localStorage.removeItem("token"); };
export const loggedIn = () => !!token;

export async function api(method, path, body) {
  const r = await fetch(base() + path, {
    method,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : r.status === 422 ? "Invalid input" : `Error ${r.status}`);
  return data;
}

/** fetch-based SSE so the Authorization header can be sent (EventSource can't). */
export async function streamEvents(runId, onEvent, signal) {
  const r = await fetch(`${base()}/runs/${runId}/events`, { headers: { Authorization: "Bearer " + token }, signal });
  if (!r.ok) throw new Error(`stream ${r.status}`);
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    const p = parseSSE(buf);
    buf = p.rest;
    p.events.forEach(onEvent);
  }
}
