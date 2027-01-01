"""Pure geometry checks for the map's obstacle-aware street planner."""
from pathlib import Path
import subprocess
import unittest


class RoadGeometryTests(unittest.TestCase):
    def test_every_plot_has_clear_reachable_streets(self):
        roads = Path(__file__).parent / "docs" / "roads.js"
        island = Path(__file__).parent / "docs" / "island.json"
        script = r"""
const assert = require("node:assert/strict");
const R = require(process.argv[1]);
const land = require(process.argv[2]);
const plan = R.create(land, [{x: 747, y: 508, width: 64}]);
assert.equal(R.CLEARANCE, 12);
assert(plan.isFree(...plan.hub), "hub must be outside every inflated plot");

function distanceToDiamond(x, y, p) {
  const a = p.width / 2, b = p.width / 4;
  const v = [[p.x, p.y - b], [p.x + a, p.y], [p.x, p.y + b], [p.x - a, p.y]];
  const inside = Math.abs(x - p.x) / a + Math.abs(y - p.y) / b <= 1;
  if (inside) return 0;
  let best = Infinity;
  for (let i = 0; i < 4; i++) {
    const A = v[i], B = v[(i + 1) % 4], vx = B[0] - A[0], vy = B[1] - A[1];
    const t = Math.max(0, Math.min(1, ((x - A[0]) * vx + (y - A[1]) * vy) / (vx * vx + vy * vy)));
    best = Math.min(best, Math.hypot(x - (A[0] + vx * t), y - (A[1] + vy * t)));
  }
  return best;
}

function checkPath(label, points) {
  assert(points.length >= 2, label + " must have at least two points");
  for (let i = 0; i < points.length - 1; i++) {
    const a = points[i], b = points[i + 1];
    const n = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 2);
    for (let j = 0; j <= n; j++) {
      const t = n ? j / n : 0;
      const x = a[0] + (b[0] - a[0]) * t, y = a[1] + (b[1] - a[1]) * t;
      assert(!plan.blockedAt(x, y), `${label} crosses an inflated plot at ${x.toFixed(1)},${y.toFixed(1)}`);
      for (const plot of Object.values(land.plots)) {
        assert(distanceToDiamond(x, y, plot) >= R.CLEARANCE - .01,
          `${label} road stroke enters plot at ${x.toFixed(1)},${y.toFixed(1)}`);
      }
    }
  }
  return points;
}

const gates = {};
for (const [code, plot] of Object.entries(land.plots)) {
  const gate = plan.gate(plot);
  assert(plan.isFree(gate[0], gate[1]), `${code} gate is blocked`);
  gates[code] = gate;
  const points = plan.path(gate, plan.hub);
  if (Math.hypot(gate[0] - plan.hub[0], gate[1] - plan.hub[1]) > 0.01)
    checkPath(`${code} street`, points);
}

// A resident walking between two buildings uses the two drawn hub streets.
const via = plan.viaHub(gates.C4, gates.D4);
assert.deepEqual(via, plan.viaHub(gates.C4, gates.D4), "routes are deterministic");
assert(via.some(p => Math.hypot(p[0] - plan.hub[0], p[1] - plan.hub[1]) < 0.01),
  "hub routing must pass the square");
checkPath("C4 to D4 walk", via);
const campGate = plan.gate({x: 747, y: 508, width: 64});
assert(plan.isFree(campGate[0], campGate[1]), "temporary camp gate must be free");
checkPath("camp access", plan.path(campGate, plan.hub));

// The diamond's front corner is strictly below its centre.
const house = land.plots.B2;
const gate = plan.gate(house);
assert(gate[1] > house.y + house.width / 4, "entrance lies outside the ground diamond");
"""
        done = subprocess.run(
            ["node", "-e", script, str(roads), str(island)],
            text=True, capture_output=True, timeout=30,
        )
        self.assertEqual(done.returncode, 0, done.stderr or done.stdout)

    def test_expansions_use_land_only_local_routes_and_clear_entrances(self):
        roads = Path(__file__).parent / "docs" / "roads.js"
        island = Path(__file__).parent / "docs" / "island.json"
        script = r"""
const assert = require("node:assert/strict");
const R = require(process.argv[1]);
const base = require(process.argv[2]);
const land = JSON.parse(JSON.stringify(base));
const regions = [];

function addRegion(x, y, prefix, kind, middleY) {
  const plots = {};
  [-75, 0, 75].forEach((dx, index) => {
    const code = prefix + (index + 1);
    plots[code] = {x: x + dx, y: y + (index === 1 ? middleY : -5),
      width: 72, zone: index === 2 ? "business" : "public"};
    land.plots[code] = plots[code];
  });
  regions.push({x, y, kind, name: "Новая земля " + prefix, plots});
}
addRegion(500, 94, "G", "coast", 14);
addRegion(220, 178, "H", "coast", 14);
addRegion(470, 683, "I", "coast", 14);
for (let i = 0; i < 6; i++)
  addRegion(1100 + 300 * Math.floor(i / 3), 148 + 234 * (i % 3),
    "JKLMNO"[i], "island", 9);
const camp = {x: 1030, y: 188, width: 16};
const plan = R.create(land, [camp], regions);

function distanceToDiamond(x, y, p) {
  const a = p.width / 2, b = p.width / 4;
  const v = [[p.x, p.y - b], [p.x + a, p.y], [p.x, p.y + b], [p.x - a, p.y]];
  if (Math.abs(x - p.x) / a + Math.abs(y - p.y) / b <= 1) return 0;
  let best = Infinity;
  for (let i = 0; i < 4; i++) {
    const A = v[i], B = v[(i + 1) % 4], vx = B[0] - A[0], vy = B[1] - A[1];
    const t = Math.max(0, Math.min(1, ((x - A[0]) * vx + (y - A[1]) * vy) / (vx * vx + vy * vy)));
    best = Math.min(best, Math.hypot(x - (A[0] + vx * t), y - (A[1] + vy * t)));
  }
  return best;
}
function checkPath(label, points) {
  assert(points && points.length >= 2, label + " has no route");
  for (let i = 0; i < points.length - 1; i++) {
    const a = points[i], b = points[i + 1];
    const n = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 2);
    for (let j = 0; j <= n; j++) {
      const t = n ? j / n : 0;
      const x = a[0] + (b[0] - a[0]) * t, y = a[1] + (b[1] - a[1]) * t;
      assert(!plan.blockedAt(x, y), `${label} crosses water/plot at ${x.toFixed(1)},${y.toFixed(1)}`);
      assert(R.inPolygon(x, y, R.LAND) || regions.some(r => R.inPolygon(x, y, R.regionPolygon(r))),
        `${label} leaves available land at ${x.toFixed(1)},${y.toFixed(1)}`);
    }
  }
}
const gates = {};
for (const [code, plot] of Object.entries(land.plots)) {
  const gate = plan.gate(plot);
  gates[code] = gate;
  assert(plan.isFree(gate[0], gate[1]), `${code} gate is blocked`);
  for (const other of Object.values(land.plots))
    assert(distanceToDiamond(gate[0], gate[1], other) >= R.CLEARANCE - .01,
      `${code} gate enters ${other.x},${other.y}`);
  const hub = plan.hubFor([plot.x, plot.y]);
  checkPath(code + " local street", plan.path(gate, hub));
}
assert.equal(land.plots.J3.zone, "business");
assert.equal(gates.J3[0], 1175);
assert.equal(gates.J3[1], 175);
assert(plan.regionAt([1100, 148]) >= 0);
assert.equal(plan.hubFor([1100, 148])[0] > 900, true);
assert.equal(plan.path(gates.J3, plan.hub), null,
  "an island must never get a direct road through the sea");
assert(plan.viaHub(gates.J1, gates.J3), "island employees need a local hub route");
checkPath("island hub", plan.viaHub(gates.J1, gates.J3));

const campGate = plan.gate(camp);
assert(plan.isFree(campGate[0], campGate[1]), "island temporary camp gate");
checkPath("island temporary camp", plan.path(campGate, plan.hubFor([camp.x, camp.y])));

for (const [dx, dy] of [[-25, 0], [25, 0], [-25, 12], [25, 12]]) {
  const point = plan.centralPoint(gates.J3[0] + dx, gates.J3[1] + dy);
  checkPath("J3 worker " + dx + "," + dy, plan.path(point, plan.hubFor(point)));
}

// A later snapshot may add a territory. A fresh planner must make its plots
// usable without disturbing the existing routes.
const partialLand = JSON.parse(JSON.stringify(base));
const partialRegions = [];
const partial = {x: 1100, y: 148, kind: "island", name: "J", plots: {
  J1: {x: 1025, y: 143, width: 72, zone: "public"},
  J2: {x: 1100, y: 157, width: 72, zone: "public"},
  J3: {x: 1175, y: 143, width: 72, zone: "business"},
}};
Object.assign(partialLand.plots, partial.plots);
partialRegions.push(partial);
const oldPlan = R.create(partialLand, [], partialRegions);
checkPath("before growth", oldPlan.path(oldPlan.gate(partialLand.plots.J3),
  oldPlan.hubFor([1175, 143])));
const grown = R.create(land, [], regions);
checkPath("after growth", grown.path(grown.gate(land.plots.K3),
  grown.hubFor([1175, 377])));

const wall = [];
for (let y = 80; y <= 760; y += 25) wall.push({x: 400, y, width: 60});
const blocked = R.create(base, wall);
assert.equal(blocked.path([300, 400], [550, 400]), null,
  "a blocked route must not fall back to a straight sea line");
"""
        done = subprocess.run(
            ["node", "-e", script, str(roads), str(island)],
            text=True, capture_output=True, timeout=120,
        )
        self.assertEqual(done.returncode, 0, done.stderr or done.stdout)


if __name__ == "__main__":
    unittest.main()
