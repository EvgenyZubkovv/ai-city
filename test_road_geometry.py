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


if __name__ == "__main__":
    unittest.main()
