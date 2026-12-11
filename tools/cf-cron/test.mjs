import { decideAndDispatch } from "./worker.js";
// active: { status: [runs] }; runs are { created_at } objects, or a bare total_count for listings without run details.
const mk = (active = {}) => { const calls = []; return { calls, f: async (u, o = {}) => { calls.push((o.method || "GET") + " " + u);
  if (u.endsWith("/dispatches")) return { status: 204, ok: true };
  const s = new URL(u).searchParams.get("status"); const a = active[s];
  if (a === undefined) return { ok: true, json: async () => ({ total_count: 0, workflow_runs: [] }) };
  if (typeof a === "number") return { ok: true, json: async () => ({ total_count: a }) };
  return { ok: true, json: async () => ({ total_count: a.length, workflow_runs: a }) }; } }; };
const now = Date.parse("2026-12-11T04:40:00Z");
const ago = (min) => ({ created_at: new Date(now - min * 60000).toISOString() });
const env = { GH_DISPATCH_TOKEN: "x" };
const posted = (m) => m.calls.some(c => c.startsWith("POST"));

// nothing active -> dispatch
let m = mk(); console.assert(await decideAndDispatch(env, m.f, now) === "dispatched" && posted(m));
console.assert(m.calls.every(c => !c.startsWith("GET") || c.includes("per_page=20")), "should fetch per_page=20");

// fresh in_progress -> skip
m = mk({ in_progress: [ago(5)] }); let r = await decideAndDispatch(env, m.f, now);
console.assert(r === "skip: run in_progress" && !posted(m), r);

// fresh queued -> skip
m = mk({ queued: [ago(59)] }); r = await decideAndDispatch(env, m.f, now);
console.assert(r === "skip: run queued" && !posted(m), r);

// stale zombie queued run (e.g. run 47899690307 from 2026-12-07) -> dispatch
m = mk({ queued: [{ created_at: "2026-12-07T19:13:52Z" }] }); r = await decideAndDispatch(env, m.f, now);
console.assert(r === "dispatched" && posted(m), r);

// stale queued but fresh in_progress -> skip
m = mk({ queued: [ago(3 * 24 * 60)], in_progress: [ago(2)] }); r = await decideAndDispatch(env, m.f, now);
console.assert(r === "skip: run in_progress" && !posted(m), r);

// stale + fresh queued in the same list -> skip
m = mk({ queued: [ago(5000), ago(10)] }); r = await decideAndDispatch(env, m.f, now);
console.assert(r === "skip: run queued" && !posted(m), r);

// listing without run details but total_count > 0 -> skip (old behaviour)
m = mk({ pending: 1 }); r = await decideAndDispatch(env, m.f, now);
console.assert(r === "skip: run pending" && !posted(m), r);

// missing token -> error
console.assert((await decideAndDispatch({}, m.f, now)).startsWith("error"));
console.log("PASS cf-cron logic");
