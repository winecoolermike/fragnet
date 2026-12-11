// Backup refresh trigger: every 30 min, dispatch deploy.yml unless a run is queued/in progress.
// Secret: GH_DISPATCH_TOKEN (fine-grained PAT, only winecoolermike/fragnet, Actions: read & write).
const REPO = "winecoolermike/fragnet", WF = "deploy.yml", REF = "main";
const ACTIVE = ["queued", "in_progress", "waiting", "pending", "requested"];
// deploy.yml has timeout-minutes: 15, so an "active" run created over 60 min ago is a dead/zombie run and is ignored.
const STALE_MS = 60 * 60 * 1000;

export function hasLiveRun(listing, now = Date.now()) {
  const runs = Array.isArray(listing.workflow_runs) ? listing.workflow_runs : [];
  if (runs.length === 0) return (listing.total_count || 0) > 0; // no run details: fall back to old behaviour
  return runs.some(run => {
    const t = Date.parse(run.created_at);
    if (Number.isNaN(t)) return true; // unknown age: treat as live
    return now - t < STALE_MS;
  });
}

export async function decideAndDispatch(env, fetchFn = fetch, now = Date.now()) {
  if (!env.GH_DISPATCH_TOKEN) return "error: GH_DISPATCH_TOKEN missing";
  const h = { Authorization: "Bearer " + env.GH_DISPATCH_TOKEN, Accept: "application/vnd.github+json",
              "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "esb-cf-cron" };
  const base = `https://api.github.com/repos/${REPO}/actions/workflows/${WF}`;
  for (const s of ACTIVE) {
    const r = await fetchFn(`${base}/runs?status=${s}&per_page=20`, { headers: h });
    if (!r.ok) return `error: list ${s} HTTP ${r.status}`;
    const j = await r.json();
    if (hasLiveRun(j, now)) return `skip: run ${s}`;
  }
  const d = await fetchFn(`${base}/dispatches`, { method: "POST", headers: { ...h, "Content-Type": "application/json" }, body: JSON.stringify({ ref: REF }) });
  return d.status === 204 ? "dispatched" : `error: dispatch HTTP ${d.status}`;
}

export default {
  async scheduled(event, env, ctx) { console.log(await decideAndDispatch(env)); },
  async fetch() { return new Response("ok", { status: 200 }); }   // no public trigger
};
