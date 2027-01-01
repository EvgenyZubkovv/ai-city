"""Deterministic, render-only motion helpers for the island map."""
from pathlib import Path
import subprocess
import unittest


class MapMotionTests(unittest.TestCase):
    def test_walk_cycle_contract(self):
        """Exercise docs/motion.js in Node without a browser or a city snapshot."""
        motion = Path(__file__).parent / "docs" / "motion.js"
        script = r"""
const assert = require("node:assert/strict");
const M = require(process.argv[1]);
assert.equal(M.version, "1.0");
assert.equal(typeof M.createWalker, "function");
assert.equal(typeof M.sampleWalker, "function");
assert.equal(typeof M.registerGait, "function");

const route = [10, 20, 130, 50];
assert.throws(() => M.createWalker({route: [1, 2, 3]}), TypeError);
const walker = M.createWalker({route, index: 0, active: true, role: "producer"});
assert.notEqual(walker.route, route, "walker owns its route copy");
assert.deepEqual(M.sampleWalker(walker, 1.25), M.sampleWalker(walker, 1.25));

const idle = M.sampleWalker(M.createWalker({route, index: 0, active: false}), 1.25);
assert.deepEqual([idle.x, idle.y, idle.facing], [10, 20, 1]);
for (const joint of ["legLeft", "legRight", "kneeLeft", "kneeRight", "armLeft", "armRight"])
  assert.equal(idle[joint], 0, "an idle figure does not march in place: " + joint);

let sawLeftForward = false, sawRightForward = false, sawLeftKnee = false, sawRightKnee = false;
for (let i = 0; i <= 800; i++) {
  const p = M.sampleWalker(walker, i * 0.02);
  assert(p.x >= 10 && p.x <= 130, "walker stays on its route");
  assert(Math.abs(p.y - (20 + (p.x - 10) * 0.25)) < 1e-9, "walker follows its road");
  assert(Math.abs(p.legLeft + p.legRight) < 1e-9, "thighs counter-swing");
  assert(Math.abs(p.armLeft + p.armRight) < 1e-9, "arms counter-swing");
  assert(Math.abs(p.armLeft) <= 27 + 1e-9);
  assert(p.kneeLeft >= 0 && p.kneeLeft <= 32 + 1e-9);
  assert(p.kneeRight >= 0 && p.kneeRight <= 32 + 1e-9);
  assert(Math.min(p.kneeLeft, p.kneeRight) < 1e-9, "only the passing leg folds");
  assert(p.bob <= 1e-9 && p.bob >= -1.4 - 1e-9);
  assert(Math.abs(p.roll) <= 1.25 + 1e-9);
  if (p.legLeft > 8) sawLeftForward = true;
  if (p.legRight > 8) sawRightForward = true;
  if (p.kneeLeft > 8) sawLeftKnee = true;
  if (p.kneeRight > 8) sawRightKnee = true;
}
assert(sawLeftForward && sawRightForward, "both legs take turns");
assert(sawLeftKnee && sawRightKnee, "both knees lift their foot");

// At the endpoint the trajectory pauses and the feet settle instead of running on the spot.
const turn = M.sampleWalker(walker, 3 * Math.PI / 2);
assert(Math.abs(turn.legLeft) < 1e-6 && Math.abs(turn.kneeLeft) < 1e-6);
assert(Math.abs(turn.bob) < 1e-6);
// The same walker turns around and is mirrored once its horizontal velocity changes sign.
assert.equal(M.sampleWalker(walker, 0).facing, 1);
assert.equal(M.sampleWalker(walker, 6).facing, -1);
assert(Math.abs(M.sampleWalker(walker, 6).roll) <= 1.25 + 1e-9);

// A future profession can register a pose profile without changing gameplay.
const old = M.gaitFor("builder");
const neutral = M.gaitFor("never-registered");
M.registerGait("u-test", {legSwing: 37, stride: 9});
const custom = M.gaitFor("u-test");
assert.equal(custom.legSwing, 37);
assert.equal(custom.stride, 9);
assert.equal(custom.armSwing, neutral.armSwing);
assert.equal(M.gaitFor("builder").legSwing, old.legSwing, "registering does not mutate other roles");
assert.equal(M.gaitFor("future-role"), neutral);
let largestCustom = 0;
const testWalker = M.createWalker({route, index: 0, active: true, role: "u-test"});
for (let i = 0; i < 500; i++) largestCustom = Math.max(largestCustom, Math.abs(M.sampleWalker(testWalker, i * .03).legLeft));
assert(largestCustom > 30 && largestCustom <= 37 + 1e-9);
assert.throws(() => M.registerGait("", {legSwing: 20}), TypeError);
assert.throws(() => M.registerGait("x", {notAPose: 1}), TypeError);
assert.throws(() => M.registerGait("x", {stride: 0}), RangeError);

// Roads may have corners and waypoints. A polyline walker still stays on the
// polyline, uses the same distance-driven gait and owns its route copy.
const path = [0, 0, 30, 0, 30, 40, 70, 40];
const pathWalker = M.createWalker({route: path, index: 1, active: true, role: "farmer"});
assert.notEqual(pathWalker.route, path);
assert.deepEqual(pathWalker.route, path);
assert.throws(() => M.createWalker({route: [0, 0, 10, 10, 20]}), TypeError);
assert.throws(() => M.createWalker({route: [0, 0, 10, Infinity]}), TypeError);
const usedSegments = new Set();
let farthest = 0;
for (let i = 0; i <= 900; i++) {
  const pose = M.sampleWalker(pathWalker, i * .01);
  let near = Infinity, segment = -1;
  for (let s = 0; s < path.length - 2; s += 2) {
    const ax = path[s], ay = path[s + 1], bx = path[s + 2], by = path[s + 3];
    const dx = bx - ax, dy = by - ay;
    const t = Math.max(0, Math.min(1, ((pose.x - ax) * dx + (pose.y - ay) * dy) / (dx * dx + dy * dy)));
    const d = Math.hypot(pose.x - (ax + dx * t), pose.y - (ay + dy * t));
    if (d < near) { near = d; segment = s / 2; }
  }
  farthest = Math.max(farthest, near);
  usedSegments.add(segment);
  assert(Math.abs(pose.facing) === 1);
  assert(pose.kneeLeft >= 0 && pose.kneeRight >= 0);
}
assert(farthest < 1e-6, "walker stays exactly on the route polyline");
assert.deepEqual([...usedSegments].sort(), [0, 1, 2], "walker visits every waypoint segment");

// Long roads and new territories produce long routes. Their duration must
// stretch with distance instead of turning the walkers into sprinters.
function topSpeed(walker) {
  let previous = M.sampleWalker(walker, 0), best = 0;
  for (let i = 1; i <= 2000; i++) {
    const current = M.sampleWalker(walker, i * .02);
    best = Math.max(best, Math.hypot(current.x - previous.x, current.y - previous.y) / .02);
    previous = current;
  }
  return best;
}
const longRoute = M.createWalker({route: [0, 0, 1200, 0], index: 0, active: true, role: "farmer"});
assert(topSpeed(longRoute) <= 20 + 1e-6, "a long straight route is scaled to walking speed");
const longPath = M.createWalker({
  route: [0, 0, 300, 0, 300, 300, 1200, 300], index: 1, active: true, role: "builder",
});
assert(topSpeed(longPath) <= 20 + 1e-6, "a long polyline route is scaled to walking speed");
"""
        done = subprocess.run(
            ["node", "-e", script, str(motion)],
            text=True,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(done.returncode, 0, done.stderr or done.stdout)


if __name__ == "__main__":
    unittest.main()
