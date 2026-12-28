/*
 * CityRoads — street and walking-path planner for the island map.
 *
 * Pure presentation geometry: it never reads or changes the city snapshot.
 * Building plots are obstacles inflated by the road clearance; roads and
 * residents use the same hub paths, so nobody cuts through a house.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.CityRoads = factory();
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";
  const CLEARANCE = 12; // half of the widest road stroke + a small safety gap
  const CELL = 8;
  const MIN_X = 100, MAX_X = 900, MIN_Y = 130, MAX_Y = 650;
  // A generous land polygon, outside the shoreline drawn by map.js.
  const LAND = [[108, 340], [130, 280], [200, 240], [340, 175], [480, 145],
    [620, 150], [720, 210], [800, 235], [885, 305], [900, 360], [865, 420],
    [890, 455], [860, 485], [760, 540], [680, 565], [570, 620], [490, 620],
    [400, 600], [320, 585], [210, 525], [120, 450], [110, 380]];
  const DIRS = [[1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1],
    [1, 1, Math.SQRT2], [1, -1, Math.SQRT2], [-1, 1, Math.SQRT2], [-1, -1, Math.SQRT2]];
  const round = n => Math.round(n * 100) / 100;
  const finiteShape = p => p && [p.x, p.y, p.width].every(Number.isFinite) && p.width > 0;

  function inPolygon(x, y, polygon = LAND) {
    let inside = false;
    for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
      const [xi, yi] = polygon[i], [xj, yj] = polygon[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  }

  class Heap {
    constructor() { this.items = []; }
    push(item) {
      const a = this.items; a.push(item);
      let i = a.length - 1;
      while (i > 0) {
        const p = (i - 1) >> 1;
        if (a[p][0] <= a[i][0]) break;
        [a[p], a[i]] = [a[i], a[p]]; i = p;
      }
    }
    pop() {
      const a = this.items, top = a[0], last = a.pop();
      if (a.length) {
        a[0] = last;
        let i = 0;
        for (;;) {
          let l = i * 2 + 1, r = l + 1, m = i;
          if (l < a.length && a[l][0] < a[m][0]) m = l;
          if (r < a.length && a[r][0] < a[m][0]) m = r;
          if (m === i) break;
          [a[m], a[i]] = [a[i], a[m]]; i = m;
        }
      }
      return top;
    }
    get size() { return this.items.length; }
  }

  function create(land, extras = []) {
    const plots = land && land.plots ? land.plots : {};
    const obstacles = Object.values(plots).filter(finiteShape).map(p => ({ x: p.x, y: p.y, width: p.width }));
    for (const p of extras) if (finiteShape(p)) obstacles.push({ x: p.x, y: p.y, width: p.width });
    const shapes = obstacles.map(p => {
      const a = p.width / 2, b = p.width / 4;
      return { x: p.x, y: p.y, a, b,
        vertices: [[p.x, p.y - b], [p.x + a, p.y], [p.x, p.y + b], [p.x - a, p.y]] };
    });
    const cols = Math.floor((MAX_X - MIN_X) / CELL) + 1;
    const rows = Math.floor((MAX_Y - MIN_Y) / CELL) + 1;
    const blockedCache = new Int8Array(cols * rows); // 0 unknown, 1 free, 2 blocked
    const pathCache = new Map();
    const gateCache = new WeakMap();
    let reachable = null;

    function blockedAt(x, y) {
      if (!inPolygon(x, y)) return true;
      for (const p of shapes) {
        const dx = x - p.x, dy = y - p.y;
        if (Math.abs(dx) / p.a + Math.abs(dy) / p.b <= 1) return true;
        // Exact Euclidean clearance from the diamond boundary, so the full
        // 24-unit road stroke stays outside a plot even at diagonal corners.
        for (let i = 0; i < 4; i++) {
          const [ax, ay] = p.vertices[i], [bx, by] = p.vertices[(i + 1) % 4];
          const vx = bx - ax, vy = by - ay;
          const t = Math.max(0, Math.min(1, ((x - ax) * vx + (y - ay) * vy) / (vx * vx + vy * vy)));
          const qx = ax + vx * t, qy = ay + vy * t;
          if ((x - qx) * (x - qx) + (y - qy) * (y - qy) <= CLEARANCE * CLEARANCE) return true;
        }
      }
      return false;
    }
    function cellBlocked(ix, iy) {
      if (ix < 0 || iy < 0 || ix >= cols || iy >= rows) return true;
      const at = iy * cols + ix;
      if (!blockedCache[at]) blockedCache[at] = blockedAt(MIN_X + ix * CELL, MIN_Y + iy * CELL) ? 2 : 1;
      return blockedCache[at] === 2;
    }
    function cellOf(x, y) {
      return [Math.max(0, Math.min(cols - 1, Math.round((x - MIN_X) / CELL))),
        Math.max(0, Math.min(rows - 1, Math.round((y - MIN_Y) / CELL)))];
    }
    const cellXY = (ix, iy) => [MIN_X + ix * CELL, MIN_Y + iy * CELL];
    function nearestFreeCell(ix, iy, radius = 7) {
      let best = null, bestD = Infinity;
      for (let r = 0; r <= radius; r++) {
        for (let dy = -r; dy <= r; dy++) {
          for (let dx = -r; dx <= r; dx++) {
            if (Math.max(Math.abs(dx), Math.abs(dy)) !== r) continue;
            const x = ix + dx, y = iy + dy;
            if (cellBlocked(x, y)) continue;
            const d = dx * dx + dy * dy;
            if (d < bestD) { bestD = d; best = [x, y]; }
          }
        }
        if (best) break;
      }
      return best;
    }
    function nearestFreePoint(shape) {
      const [x, y] = cellOf(shape[0], shape[1]);
      const cell = nearestFreeCell(x, y);
      return cell ? cellXY(cell[0], cell[1]) : [shape[0], shape[1]];
    }
    function gate(shape) {
      if (!finiteShape(shape)) return [0, 0];
      if (gateCache.has(shape)) return gateCache.get(shape).slice();
      const { x, y, width: w } = shape;
      const c = CLEARANCE;
      const candidates = [
        [x, y + w / 4 + c + 2],
        [x - w * .26, y + w * .19 + c + 2],
        [x + w * .26, y + w * .19 + c + 2],
        [x - w / 2 - c - 4, y],
        [x + w / 2 + c + 4, y],
      ];
      const usable = (px, py) => {
        if (blockedAt(px, py)) return false;
        if (!reachable) return true;
        const [cx, cy] = cellOf(px, py), cell = nearestFreeCell(cx, cy);
        return !!cell && reachable[cell[1] * cols + cell[0]] === 1;
      };
      let result = candidates.find(([px, py]) => usable(px, py));
      if (!result) {
        for (let i = 0; i < 24 && !result; i++) {
          const a = i * Math.PI / 12;
          const px = x + Math.cos(a) * (w / 2 + c + 5), py = y + Math.sin(a) * (w / 4 + c + 5);
          if (usable(px, py)) result = [px, py];
        }
      }
      result = result || nearestFreePoint(candidates[0]);
      gateCache.set(shape, result.slice());
      return result;
    }
    function clearLine(a, b) {
      const dx = b[0] - a[0], dy = b[1] - a[1], length = Math.hypot(dx, dy);
      const steps = Math.max(1, Math.ceil(length / 4));
      for (let i = 0; i <= steps; i++) {
        const t = i / steps;
        if (blockedAt(a[0] + dx * t, a[1] + dy * t)) return false;
      }
      return true;
    }
    function key(points) { return points.map(p => p[0].toFixed(2) + "," + p[1].toFixed(2)).join("|"); }
    function simplify(points) {
      if (points.length < 3) return points;
      const out = [points[0]];
      let i = 0;
      while (i < points.length - 1) {
        let far = i + 1;
        for (let j = points.length - 1; j > i + 1; j--) {
          if (clearLine(points[i], points[j])) { far = j; break; }
        }
        out.push(points[far]); i = far;
      }
      return out;
    }
    function astar(from, to) {
      const [sx, sy] = cellOf(from[0], from[1]), [tx, ty] = cellOf(to[0], to[1]);
      const start = nearestFreeCell(sx, sy), goal = nearestFreeCell(tx, ty);
      if (!start || !goal) return null;
      const startId = start[1] * cols + start[0], goalId = goal[1] * cols + goal[0];
      if (startId === goalId) return [cellXY(goal[0], goal[1])];
      const g = new Float64Array(cols * rows); g.fill(Infinity);
      const came = new Int32Array(cols * rows); came.fill(-1);
      const heap = new Heap();
      const heuristic = (ix, iy) => {
        const dx = Math.abs(ix - goal[0]), dy = Math.abs(iy - goal[1]);
        return (Math.max(dx, dy) + (Math.SQRT2 - 1) * Math.min(dx, dy));
      };
      g[startId] = 0; heap.push([heuristic(start[0], start[1]), startId]);
      while (heap.size) {
        const [f, id] = heap.pop();
        if (id === goalId) break;
        const ix = id % cols, iy = Math.floor(id / cols);
        if (f > g[id] + heuristic(ix, iy) + 1e-9) continue;
        for (const [dx, dy, cost] of DIRS) {
          const nx = ix + dx, ny = iy + dy;
          if (cellBlocked(nx, ny)) continue;
          if (dx && dy && (cellBlocked(ix + dx, iy) || cellBlocked(ix, iy + dy))) continue;
          const next = ny * cols + nx, ng = g[id] + cost;
          if (ng >= g[next]) continue;
          g[next] = ng; came[next] = id;
          heap.push([ng + heuristic(nx, ny), next]);
        }
      }
      if (came[goalId] < 0 && goalId !== startId) return null;
      const cells = [];
      for (let id = goalId; id !== -1; id = came[id]) {
        cells.push(cellXY(id % cols, Math.floor(id / cols)));
        if (id === startId) break;
      }
      cells.reverse();
      return cells;
    }
    function path(from, to) {
      const a = [round(from[0]), round(from[1])], b = [round(to[0]), round(to[1])];
      const cacheKey = key([a, b]);
      if (pathCache.has(cacheKey)) return pathCache.get(cacheKey).map(p => p.slice());
      const grid = astar(a, b);
      if (!grid) { pathCache.set(cacheKey, [a, b]); return [a, b]; }
      const raw = [a, ...grid.filter(p => Math.hypot(p[0] - a[0], p[1] - a[1]) > 4 &&
        Math.hypot(p[0] - b[0], p[1] - b[1]) > 4), b];
      const clean = simplify(raw).map(p => [round(p[0]), round(p[1])]);
      pathCache.set(cacheKey, clean);
      return clean.map(p => p.slice());
    }
    function floodFrom(point) {
      const [sx, sy] = cellOf(point[0], point[1]), start = nearestFreeCell(sx, sy);
      const seen = new Int8Array(cols * rows);
      if (!start) return seen;
      const queue = [[start[0], start[1]]]; seen[start[1] * cols + start[0]] = 1;
      for (let head = 0; head < queue.length; head++) {
        const [ix, iy] = queue[head];
        for (const [dx, dy] of DIRS) {
          const nx = ix + dx, ny = iy + dy;
          if (cellBlocked(nx, ny)) continue;
          if (dx && dy && (cellBlocked(ix + dx, iy) || cellBlocked(ix, iy + dy))) continue;
          const id = ny * cols + nx;
          if (seen[id]) continue;
          seen[id] = 1; queue.push([nx, ny]);
        }
      }
      return seen;
    }
    const squarePlot = land && land.buildings && land.buildings.square && plots[land.buildings.square.plot];
    const hub = gate(squarePlot || plots.C3 || { x: 486, y: 378, width: 176 });
    // Gate candidates must open into the same street network as the square.
    // This avoids choosing a point in a narrow pocket between two buildings.
    reachable = floodFrom(hub);
    function viaHub(from, to) {
      const a = path(from, hub), b = path(to, hub);
      return a.concat(b.slice(0, -1).reverse());
    }
    function centralPoint(x, y) {
      const bounds = [[0, 0], [-22, 0], [22, 0], [0, 10], [-22, 14], [22, 14], [0, 24], [-30, 24], [30, 24]];
      for (const [dx, dy] of bounds) {
        const p = [x + dx, y + dy];
        if (!blockedAt(p[0], p[1])) return p;
      }
      return nearestFreePoint([x, y]);
    }
    return { hub, gate, path, viaHub, centralPoint, isFree: (x, y) => !blockedAt(x, y),
      blockedAt, nearestFreePoint };
  }

  return Object.freeze({ CLEARANCE, CELL, LAND, inPolygon, create });
});
