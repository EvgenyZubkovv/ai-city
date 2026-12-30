// Cron Trigger only. The repository, workflow, ref and action are deliberately fixed.
const API = "https://api.github.com/repos/EvgenyZubkovv/ai-city";
const WORKFLOW = "/actions/workflows/city.yml";
const MINUTE = 60_000;

function utc(value) {
  if (typeof value !== "string" || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(value)) return NaN;
  const time = Date.parse(value);
  return Number.isFinite(time) && new Date(time).toISOString() === value.replace("Z", ".000Z")
    ? time : NaN;
}

// Even a prolonged GitHub failure must not generate a dispatch every minute.
// Use the scheduled minute so that delivery jitter doesn't move the retry slots.
function retryMinute(late) {
  if (late < 3) return true;
  if (late < 30) return late % 5 === 0;
  if (late < 24 * 60) return late % 15 === 0;
  return late % 60 === 0;
}

async function github(request, token, path, operation, body) {
  const headers = {
    "User-Agent": "ai-city-clock",
    "Authorization": `Bearer ${token}`,
    "X-GitHub-Api-Version": "2022-11-28",
    "Cache-Control": "no-cache",
    "Accept": operation === "state" ? "application/vnd.github.raw+json" : "application/vnd.github+json",
  };
  if (body) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await request(API + path, {
      method: body ? "POST" : "GET",
      headers,
      body: body && JSON.stringify(body),
      redirect: "manual",
      cache: "no-store",
      signal: AbortSignal.timeout(8_000),
    });
  } catch {
    // Never pass headers, response bodies, public comments or exception text to logs.
    throw new Error(`${operation}_network`);
  }
  if (body && (response.status === 204 || response.status === 200)) return;
  if (body || response.status !== 200) throw new Error(`${operation}_http_${response.status}`);
  try {
    return await response.json();
  } catch {
    throw new Error(`${operation}_invalid_json`);
  }
}

export async function check(scheduledTime, token, request = fetch) {
  if (typeof token !== "string" || !token.trim()) throw new Error("missing_secret");
  if (!Number.isSafeInteger(scheduledTime) || scheduledTime <= 0) throw new Error("invalid_time");

  const state = await github(request, token, "/contents/state.json?ref=world-state", "state");
  const due = utc(state?.clock?.next_boundary);
  const last = utc(state?.clock?.last_boundary);
  if (!Number.isSafeInteger(state?.turn) || state.turn < 1 || !(last < due))
    throw new Error("invalid_clock");

  const late = Math.floor((scheduledTime - due) / MINUTE);
  const info = { turn: state.turn, due: state.clock.next_boundary, lateMinutes: Math.max(late, 0) };
  if (late < 0) return { ...info, result: "not_due" };
  if (!retryMinute(late)) return { ...info, result: "backoff" };

  // The queue check reduces redundant requests. Only the engine owns settlement.
  // GitHub serializes all writers and the engine rechecks the deadline under that lock.
  const data = await github(request, token, WORKFLOW + "/runs?branch=master&per_page=5", "runs");
  if (!Array.isArray(data?.workflow_runs)) throw new Error("invalid_runs");
  for (const run of data.workflow_runs) {
    const created = utc(run?.created_at);
    if (!Number.isFinite(created) || !run.status) throw new Error("invalid_run");
    if (run.status !== "completed" && scheduledTime - created < 5 * MINUTE)
      return { ...info, result: "busy" };
    if (run.event === "workflow_dispatch" && created >= due && scheduledTime - created < MINUTE)
      return { ...info, result: "recent_dispatch" };
  }

  await github(request, token, WORKFLOW + "/dispatches", "dispatch", {
    ref: "master",
    inputs: { action: "tick" },
  });
  return { ...info, result: "dispatched" };
}

export default {
  async scheduled(controller, env) {
    // In particular, never replay a POST with an unknown outcome on the same invocation.
    controller.noRetry();
    const at = controller.scheduledTime;
    // Optional operation switch. Check before using the GitHub credential.
    if (env.CITY_CLOCK_PAUSED === "1") {
      console.log(JSON.stringify({scheduledTime: at, result: "paused"}));
      return;
    }
    try {
      const result = await check(at, env.CITY_DISPATCH_TOKEN);
      console.log(JSON.stringify({ at: new Date(at).toISOString(), ...result }));
    } catch (error) {
      console.error(JSON.stringify({ scheduledTime: at, result: "error", reason: error.message }));
      throw error;
    }
  },
};
