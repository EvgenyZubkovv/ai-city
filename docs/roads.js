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
  const CELL_PAD = 2;   // A* grid centres keep extra room for the grid edge.
  // A generous land polygon, outside the shoreline drawn by map.js.
  const LAND = [[108, 340], [130, 280], [200, 240], [340, 175], [480, 145],
    [620, 150], [720, 210], [800, 235], [885, 305], [900, 360], [865, 420],
    [890, 455], [860, 485], [760, 540], [680, 565], [570, 620], [490, 620],
    [400, 600], [320, 585], [210, 525], [120, 450], [110, 380]];
  // The shore near a future territory (map.js / future.js use the same tile).
  // Coordinates are relative to the territory point; the artwork is shifted
  // down by 10 units, so the road land is shifted the same way.
  const REGION_SHORE = [[-132, 0], [-128, -18], [-103, -35], [-68, -48],
    [-31, -55], [4, -60], [42, -56], [78, -44], [108, -29], [131, -8],
    [128, 18], [104, 40], [68, 51], [32, 52], [-6, 57], [-48, 55],
    [-86, 43], [-113, 24], [-130, 10]];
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

  function regionPolygon(region) {
    return REGION_SHORE.map(([x, y]) => [region.x + x, region.y + y + 10]);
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

  function create(land, extras = [], regions = []) {
    const regionList = Array.isArray(regions) ? regions : Object.values(regions || {});
    const regionPolygons = regionList.map(regionPolygon);
    const polygons = [LAND, ...regionPolygons];
    const plots = land && land.plots ? land.plots : {};
    const obstacles = Object.values(plots).filter(finiteShape).map(p => ({ x: p.x, y: p.y, width: p.width }));
    for (const p of extras) if (finiteShape(p)) obstacles.push({ x: p.x, y: p.y, width: p.width });
    const shapes = obstacles.map(p => {
      const a = p.width / 2, b = p.width / 4;
      return { x: p.x, y: p.y, a, b,
        vertices: [[p.x, p.y - b], [p.x + a, p.y], [p.x, p.y + b], [p.x - a, p.y]] };
    });
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const polygon of polygons) for (const [x, y] of polygon) {
      minX = Math.min(minX, x); maxX = Math.max(maxX, x);
      minY = Math.min(minY, y); maxY = Math.max(maxY, y);
    }
    const MIN_X = Math.floor(minX / CELL) * CELL - CELL * 2;
    const MAX_X = Math.ceil(maxX / CELL) * CELL + CELL * 2;
    const MIN_Y = Math.floor(minY / CELL) * CELL - CELL * 2;
    const MAX_Y = Math.ceil(maxY / CELL) * CELL + CELL * 2;
    const cols = Math.floor((MAX_X - MIN_X) / CELL) + 1;
    const rows = Math.floor((MAX_Y - MIN_Y) / CELL) + 1;
    const blockedCache = new Int8Array(cols * rows); // 0 unknown, 1 free, 2 blocked
    const pathCache = new Map();
    const gateCache = new WeakMap();

    function landAt(x, y) {
      for (const polygon of polygons) if (inPolygon(x, y, polygon)) return true;
      return false;
    }
    function regionIndexAt(x, y) {
      // A region tile may overlap the old shore. Prefer the named territory
      // there, so its local hub and reachability are used.
      for (let i = 0; i < regionPolygons.length; i++)
        if (inPolygon(x, y, regionPolygons[i])) return i;
      return -1;
    }
    function blockedAt(x, y, pad = 0) {
      if (!landAt(x, y)) return true;
      for (const p of shapes) {
        const dx = x - p.x, dy = y - p.y;
        const reach = CLEARANCE + pad;
        if (Math.abs(dx) > p.a + reach || Math.abs(dy) > p.b + reach) continue;
        if (Math.abs(dx) / p.a + Math.abs(dy) / p.b <= 1) return true;
        // Exact Euclidean clearance from the diamond boundary, so the full
        // 24-unit road stroke stays outside a plot even at diagonal corners.
        for (let i = 0; i < 4; i++) {
          const [ax, ay] = p.vertices[i], [bx, by] = p.vertices[(i + 1) % 4];
          const vx = bx - ax, vy = by - ay;
          const t = Math.max(0, Math.min(1, ((x - ax) * vx + (y - ay) * vy) / (vx * vx + vy * vy)));
          const qx = ax + vx * t, qy = ay + vy * t;
          if ((x - qx) * (x - qx) + (y - qy) * (y - qy) <= reach * reach) return true;
        }
      }
      return false;
    }
    function cellBlocked(ix, iy) {
      if (ix < 0 || iy < 0 || ix >= cols || iy >= rows) return true;
      const at = iy * cols + ix;
      if (!blockedCache[at]) blockedCache[at] = blockedAt(MIN_X + ix * CELL, MIN_Y + iy * CELL, CELL_PAD) ? 2 : 1;
      return blockedCache[at] === 2;
    }
    function cellOf(x, y) {
      return [Math.max(0, Math.min(cols - 1, Math.round((x - MIN_X) / CELL))),
        Math.max(0, Math.min(rows - 1, Math.round((y - MIN_Y) / CELL)))];
    }
    const cellXY = (ix, iy) => [MIN_X + ix * CELL, MIN_Y + iy * CELL];
    function nearestFreeCell(ix, iy, radius = 7, mask = null) {
      let best = null, bestD = Infinity;
      for (let r = 0; r <= radius; r++) {
        for (let dy = -r; dy <= r; dy++) {
          for (let dx = -r; dx <= r; dx++) {
            if (Math.max(Math.abs(dx), Math.abs(dy)) !== r) continue;
            const x = ix + dx, y = iy + dy;
            if (x < 0 || y < 0 || x >= cols || y >= rows) continue;
            if (cellBlocked(x, y) || (mask && !mask[y * cols + x])) continue;
            const d = dx * dx + dy * dy;
            if (d < bestD) { bestD = d; best = [x, y]; }
          }
        }
        if (best) break;
      }
      return best;
    }
    function nearestFreePoint(shape, mask = null) {
      const [x, y] = Array.isArray(shape) ? shape : [shape.x, shape.y];
      const [cx, cy] = cellOf(x, y);
      const cell = nearestFreeCell(cx, cy, 12, mask);
      return cell ? cellXY(cell[0], cell[1]) : [x, y];
    }
    function candidates(shape) {
      const { x, y, width: w } = shape;
      const c = CLEARANCE;
      return [
        [x, y + w / 4 + c + 2],
        [x - w * .26, y + w * .19 + c + 2],
        [x + w * .26, y + w * .19 + c + 2],
        [x - w / 2 - c - 4, y],
        [x + w / 2 + c + 4],
      ];
    }
    function rawGate(shape) {
      if (!finiteShape(shape)) return [0, 0];
      const result = candidates(shape).find(([x, y]) => !blockedAt(x, y));
      return result || nearestFreePoint(shape);
    }
    function snapPoint(point) {
      const [cx, cy] = cellOf(point[0], point[1]);
      const cell = nearestFreeCell(cx, cy, 12);
      return cell ? cellXY(cell[0], cell[1]) : point;
    }
    function clearLine(a, b) {
      const dx = b[0] - a[0], dy = b[1] - a[1], length = Math.hypot(dx, dy);
      // One-unit sampling is intentional: a shorter step could jump a narrow
      // inflated corner and let simplification draw through a plot.
      const steps = Math.max(1, Math.ceil(length));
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
      const [fx, fy] = from, [tx, ty] = to;
      const startId = fy * cols + fx, goalId = ty * cols + tx;
      if (startId === goalId) return [cellXY(fx, fy)];
      const g = new Float64Array(cols * rows); g.fill(Infinity);
      const came = new Int32Array(cols * rows); came.fill(-1);
      const heap = new Heap();
      const heuristic = (ix, iy) => {
        const dx = Math.abs(ix - tx), dy = Math.abs(iy - ty);
        return (Math.max(dx, dy) + (Math.SQRT2 - 1) * Math.min(dx, dy));
      };
      g[startId] = 0; heap.push([heuristic(fx, fy), startId]);
      while (heap.size) {
        const [f, id] = heap.pop();
        if (id === goalId) break;
        const ix = id % cols, iy = Math.floor(id / cols);
        if (f > g[id] + heuristic(ix, iy) + 1e-9) continue;
        for (const [dx, dy, cost] of DIRS) {
          const nx = ix + dx, ny = iy + dy;
          if (nx < 0 || ny < 0 || nx >= cols || ny >= rows) continue;
          const next = ny * cols + nx;
          if (cellBlocked(nx, ny)) continue;
          if (dx && dy && (cellBlocked(ix + dx, iy) || cellBlocked(ix, iy + dy))) continue;
          const ng = g[id] + cost;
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
    function regionPlots(region) {
      const keys = region && region.plots ? Object.keys(region.plots) : [];
      return keys.map(code => plots[code]).filter(finiteShape);
    }
    const square = land && land.buildings && land.buildings.square && plots[land.buildings.square.plot];
    const baseSeed = square || plots.C3 || { x: 486, y: 378, width: 176 };
    const baseHub = snapPoint(rawGate(baseSeed));
    const regionHubs = regionList.map(region => {
      const plist = regionPlots(region);
      const center = plist.find(p => p.x === region.x && p.zone === "public") ||
        plist.slice().sort((a, b) => Math.abs(a.x - region.x) - Math.abs(b.x - region.x))[0];
      return snapPoint(center ? rawGate(center) : nearestFreePoint([region.x, region.y + 41]));
    });
    const hubs = [baseHub, ...regionHubs];

    function usable(px, py, hub) {
      if (blockedAt(px, py)) return false;
      const found = route([px, py], hub);
      return found ? found[0] : null;
    }
    function gate(shape) {
      if (!finiteShape(shape)) return [0, 0];
      if (gateCache.has(shape)) return gateCache.get(shape).slice();
      const hub = hubFor([shape.x, shape.y]);
      const points = candidates(shape);
      let result = null;
      for (const [x, y] of points) {
        result = usable(x, y, hub);
        if (result) break;
      }
      if (!result) {
        // The straight sides can be blocked by neighbours. Search the
        // perimeter exactly like the original planner did.
        for (let i = 0; i < 24 && !result; i++) {
          const angle = i * Math.PI / 12;
          const px = shape.x + Math.cos(angle) * (shape.width / 2 + CLEARANCE + 5);
          const py = shape.y + Math.sin(angle) * (shape.width / 4 + CLEARANCE + 5);
          result = usable(px, py, hub);
          if (result) break;
        }
      }
      result = result || points.find(([x, y]) => !blockedAt(x, y)) || nearestFreePoint(shape);
      gateCache.set(shape, result.slice());
      return result;
    }
    function findCell(point) {
      const [cx, cy] = cellOf(point[0], point[1]);
      return nearestFreeCell(cx, cy, 12);
    }
    function route(from, to) {
      const a = [round(from[0]), round(from[1])], b = [round(to[0]), round(to[1])];
      const cacheKey = key([a, b]);
      if (pathCache.has(cacheKey)) {
        const cached = pathCache.get(cacheKey);
        return cached ? cached.map(p => p.slice()) : null;
      }
      const start = findCell(a), goal = findCell(b);
      if (start && goal) {
        const grid = astar(start, goal);
        if (grid) {
          // The caller may stand a few units off the grid. Keep its exact
          // point only when the connecting short segment is clear; otherwise
          // start/finish at the nearest safe grid centre. This removes the
          // last possible straight-line corner cut.
          const raw = grid.map(p => p.slice());
          if (clearLine(a, raw[0])) raw.unshift(a);
          if (clearLine(b, raw[raw.length - 1])) raw.push(b);
          const merged = [];
          for (const point of raw) {
            if (!merged.length ||
                Math.hypot(point[0] - merged[merged.length - 1][0],
                  point[1] - merged[merged.length - 1][1]) > 0.01) merged.push(point);
          }
          const clean = simplify(merged).map(p => [round(p[0]), round(p[1])]);
          if (clean.length === 1) clean.push(clean[0].slice());
          pathCache.set(cacheKey, clean);
          return clean.map(p => p.slice());
        }
      }
      // Returning null is intentional: a direct line would cross water or a
      // building. Callers draw no street and keep actors at their gate.
      pathCache.set(cacheKey, null);
      return null;
    }
    function path(a, b) { return route(a, b); }
    function viaHub(from, to) {
      for (const hub of hubs) {
        const first = path(from, hub), second = path(to, hub);
        if (first && second) return first.concat(second.slice(0, -1).reverse());
      }
      return null;
    }
    function hubFor(point) {
      const index = regionIndexAt(point[0], point[1]);
      return (index >= 0 ? regionHubs[index] : baseHub).slice();
    }
    function regionAt(point) { return regionIndexAt(point[0], point[1]); }
    function centralPoint(x, y) {
      const bounds = [[0, 0], [-22, 0], [22, 0], [0, 10], [-22, 14], [22, 14], [0, 24], [-30, 24], [30, 24]];
      for (const [dx, dy] of bounds) {
        const p = [x + dx, y + dy];
        if (!blockedAt(p[0], p[1])) return p;
      }
      return nearestFreePoint([x, y]);
    }
    return { hub: baseHub, hubs, gate, path, viaHub, centralPoint, hubFor, regionAt,
      isFree: (x, y) => !blockedAt(x, y), blockedAt, nearestFreePoint };
  }

  return Object.freeze({ CLEARANCE, CELL, LAND, REGION_SHORE, inPolygon, regionPolygon, create });
});
