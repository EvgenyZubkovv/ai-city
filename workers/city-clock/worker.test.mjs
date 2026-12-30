import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import worker, { check } from "./worker.mjs";

const ROOT = "https://api.github.com/repos/EvgenyZubkovv/ai-city";
const FLOW = ROOT + "/actions/workflows/city.yml";
const TOKEN = "test-token";
const MINUTE = 60_000;
const DUE = Date.parse("2027-01-01T00:00:00Z");
const stamp = t => new Date(t).toISOString().replace(".000Z", "Z");
const state = {
  turn: 8,
  clock: { last_boundary: stamp(DUE - 240 * MINUTE), next_boundary: stamp(DUE) },
  // No field read from the snapshot may change the URL, ref or action.
  ref: "world-state", action: "close", url: "https://invalid.invalid/",
};

function mockGitHub({ snapshot = state, runs = [], status = 204, fail, lost = false } = {}) {
  const calls = [];
  const request = async (url, opts) => {
    calls.push({url, ...opts});
    if (fail === calls.length) return new Response(TOKEN, {status});
    if (calls.length === 1) return Response.json(snapshot);
    if (calls.length === 2) return Response.json({workflow_runs: runs});
    if (lost) throw new Error("untrusted response " + TOKEN);
    return new Response(null, {status});
  };
  return {calls, request};
}

test("Cron only, no public endpoint or credentials in the config", () => {
  const config = JSON.parse(readFileSync(new URL("./wrangler.jsonc", import.meta.url)));
  assert.deepEqual(config.triggers.crons, ["* * * * *"]);
  assert.equal(config.workers_dev, false);
  assert.equal(config.preview_urls, false);
  assert.deepEqual(config.secrets.required, ["CITY_DISPATCH_TOKEN"]);
  assert.equal(config.vars, undefined);
  assert.equal(worker.fetch, undefined);
});

test("no write before the actual deadline, including an inherited :17 cutoff", async () => {
  for (const [at, next] of [[DUE-1, DUE], [DUE, DUE+17*MINUTE]]) {
    const snapshot = {...state, clock: {...state.clock, next_boundary: stamp(next)}};
    const {calls, request} = mockGitHub({snapshot});
    assert.equal((await check(at, TOKEN, request)).result, "not_due");
    assert.deepEqual(calls.map(c => c.method), ["GET"]);
  }
});

test("on the boundary or after downtime, only dispatch master tick once", async () => {
  for (const late of [0, 1, 2, 5, 15, 30, 60, 180, 2 * 24 * 60]) {
    const {calls, request} = mockGitHub({status: late ? 204 : 200});
    const result = await check(DUE+late*MINUTE, TOKEN, request);
    assert.deepEqual(result, {turn: 8, due: stamp(DUE), lateMinutes: late, result: "dispatched"});
    assert.deepEqual(calls.map(c => [c.method, c.url]), [
      ["GET", ROOT + "/contents/state.json?ref=world-state"],
      ["GET", FLOW + "/runs?branch=master&per_page=5"],
      ["POST", FLOW + "/dispatches"],
    ]);
    for (const call of calls) {
      assert.equal(call.headers.Authorization, "Bearer " + TOKEN);
      assert.equal(call.redirect, "manual");
      assert.equal(call.cache, "no-store");
      assert.ok(call.signal instanceof AbortSignal);
    }
    assert.equal(calls[0].headers.Accept, "application/vnd.github.raw+json");
    assert.deepEqual(JSON.parse(calls.at(-1).body), {ref:"master", inputs:{action:"tick"}});
  }
});

test("check the queue, recover after a stuck job and put a ceiling on retries", async () => {
  for (const status of ["in_progress", "queued", "pending", "waiting"]) {
    const runs = [{status, created_at: stamp(DUE-1000)}];
    const {calls, request} = mockGitHub({runs});
    assert.equal((await check(DUE, TOKEN, request)).result, "busy");
    assert.equal(calls.length, 2);
    assert.equal((await check(DUE+5*MINUTE, TOKEN, mockGitHub({runs}).request)).result, "dispatched");
  }
  const runs = [{event:"workflow_dispatch", status:"completed", created_at:stamp(DUE)}];
  assert.equal((await check(DUE, TOKEN, mockGitHub({runs}).request)).result, "recent_dispatch");
  const attempts = [];
  for (let late = 0; late < 60; late++) {
    const {request} = mockGitHub();
    if ((await check(DUE+late*MINUTE, TOKEN, request)).result === "dispatched") attempts.push(late);
  }
  assert.deepEqual(attempts, [0, 1, 2, 5, 10, 15, 20, 25, 30, 45]);
  assert.equal((await check(DUE + 1455*MINUTE, TOKEN, mockGitHub().request)).result, "backoff");
});

test("re-read the snapshot after a lost response, never blindly repeat a POST", async () => {
  const first = mockGitHub({lost:true});
  await assert.rejects(check(DUE, TOKEN, first.request), /^Error: dispatch_network$/);
  assert.equal(first.calls.length, 3);
  const next = {turn:9, clock:{last_boundary:stamp(DUE), next_boundary:stamp(DUE+240*MINUTE)}};
  const retry = mockGitHub({snapshot:next});
  assert.equal((await check(DUE+MINUTE, TOKEN, retry.request)).result, "not_due");
  assert.equal(retry.calls.length, 1);
});

test("missing secret and invalid snapshots fail closed", async () => {
  const api = mockGitHub();
  await assert.rejects(check(DUE, "", api.request), /missing_secret/);
  assert.equal(api.calls.length, 0);
  for (const snapshot of [null, {}, {...state, turn:-1}, {...state, clock:null},
    ...["2027-02-31T00:00:00Z", "2020-01-01T00:00:00Z", null, 0, "today"].map(
      value => ({...state, clock:{...state.clock, next_boundary:value}}))]) {
    const {calls, request} = mockGitHub({snapshot});
    await assert.rejects(check(DUE, TOKEN, request), /invalid_clock/);
    assert.equal(calls.length, 1);
  }
  for (const runs of [null, [null], [{}]]) {
    const {calls, request} = mockGitHub({runs});
    await assert.rejects(check(DUE, TOKEN, request), /invalid_run/);
    assert.equal(calls.length, 2);
  }
});

test("HTTP errors, redirects and malformed JSON cannot leak the token or request another URL", async () => {
  for (const fail of [1,2,3]) {
    for (const status of [301, 401, 403, 404, 422, 429, 500, 503]) {
      const {calls, request} = mockGitHub({status, fail});
      await assert.rejects(check(DUE, TOKEN, request), new RegExp("^Error: (state|runs|dispatch)_http_" + status + "$"));
      assert.equal(calls.length, fail);
    }
  }
  await assert.rejects(check(DUE, TOKEN, async () => new Response(TOKEN)), /^Error: state_invalid_json$/);
});

test("scheduled handler marks failures without exposing untrusted response text", async t => {
  const logs = [];
  const controller = {scheduledTime:DUE, noRetry:t.mock.fn()};
  t.mock.method(console, "error", line => logs.push(line));
  t.mock.method(globalThis, "fetch", async () => { throw new Error(TOKEN); });
  await assert.rejects(worker.scheduled(controller, {CITY_DISPATCH_TOKEN:TOKEN}), /^Error: state_network$/);
  assert.equal(controller.noRetry.mock.callCount(), 1);
  assert.equal(logs.length, 1);
  assert.equal(JSON.parse(logs[0]).reason, "state_network");
  assert.ok(!logs[0].includes(TOKEN));
});

test("the operator can pause just the backup timer without API calls", async t => {
  const request = t.mock.method(globalThis, "fetch", async () => { throw Error("offline"); });
  const log = t.mock.method(console, "log", () => {});
  const noRetry = t.mock.fn();
  await worker.scheduled({scheduledTime: DUE, noRetry}, {CITY_CLOCK_PAUSED: "1"});
  assert.equal(noRetry.mock.callCount(), 1);
  assert.equal(request.mock.callCount(), 0);
  assert.equal(JSON.parse(log.mock.calls[0].arguments[0]).result, "paused");
});
