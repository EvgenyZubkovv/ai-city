/*
 * CityMotion — presentation-only procedural motion for the island map.
 *
 * This module never reads or mutates the city snapshot. It turns a walking
 * route into a deterministic pose for a sprite: the same snapshot and clock
 * always produce the same frame. Gameplay stays in Python; this is the small
 * extension point for professions that will get their own gait or tools:
 * call CityMotion.registerGait("role-code", { legSwing: 24, ... }) before the
 * next render. Unknown roles use the neutral walker profile.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.CityMotion = factory();
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";
  const TAU = Math.PI * 2;
  const BASE = Object.freeze({
    stride: 13,       // map units covered by a full left-right step cycle
    legSwing: 25,     // thigh angle at full stride, degrees
    kneeBend: 32,     // extra shin bend while a foot passes the body
    armSwing: 18,     // counter-swing of the arms, degrees
    bounce: 1.4,      // vertical give of the body at full stride, map units
    roll: 1.15,       // gentle side-to-side weight shift, degrees
    cadence: 1,
  });
  // A long route must not turn into sprinting: at the fastest point of the
  // eased path the walker covers at most this many map units per second.
  // Short routes keep their former 3-6 second timing, so their gait is unchanged.
  const MAX_WALK_SPEED = 20;
  const FIELDS = new Set(Object.keys(BASE));
  const gaits = Object.create(null);

  function gaitFor(role) {
    return gaits[role] || BASE;
  }

  function registerGait(role, overrides = {}) {
    if (typeof role !== "string" || !role.trim()) throw new TypeError("role code is required");
    for (const [key, value] of Object.entries(overrides)) {
      if (!FIELDS.has(key)) throw new TypeError("unknown gait field: " + key);
      if (!Number.isFinite(value)) throw new TypeError("gait field must be finite: " + key);
      if (key !== "roll" && value < 0) throw new RangeError("gait field must be non-negative: " + key);
      if (key === "stride" && value === 0) throw new RangeError("stride must be positive");
    }
    gaits[role] = Object.freeze(Object.assign({}, BASE, gaits[role], overrides));
    return gaitFor(role);
  }

  function createWalker({ route, index = 0, active = false, role = "" }) {
    if (!Array.isArray(route) || route.length < 4 || route.length % 2 ||
        !route.every(Number.isFinite))
      throw new TypeError("route must contain x,y pairs: start, target and optional waypoints");
    return { route: route.slice(), index, active: Boolean(active), role };
  }

  /*
   * The old map let people glide back and forth on a sine wave. We keep that
   * smooth deceleration at the turn, but derive the gait phase from distance
   * actually travelled. At an endpoint feet slow down instead of running in
   * place; on the way back the cycle naturally runs in reverse. The body has
   * a small vertical give, arms oppose the legs, and the passing leg bends at
   * the knee. No state from the simulation is used or changed.
   */
  function sampleWalker(walker, seconds) {
    const gait = gaitFor(walker.role);
    if (walker.route.length > 4) return samplePath(walker, seconds, gait);
    const [x, y, tx, ty] = walker.route;
    if (!walker.active) {
      const breath = Math.sin(seconds * 1.45 + walker.index * 1.7) * 0.22;
      return { x, y, facing: 1, phase: 0, legLeft: 0, legRight: 0, kneeLeft: 0,
        kneeRight: 0, armLeft: 0, armRight: 0, bob: breath, roll: 0 };
    }
    const dx = tx - x, dy = ty - y;
    const distance = Math.hypot(dx, dy);
    const duration = Math.max(3 + (walker.index % 4), 0.48 * distance / MAX_WALK_SPEED);
    const t = seconds / duration + walker.index * 2.35;
    const progress = 0.5 + 0.48 * Math.sin(t);
    const phase = progress * Math.hypot(dx, dy) / gait.stride * TAU * gait.cadence;
    // Fade the stride near a turnaround, where the trajectory changes sign.
    const amplitude = Math.min(1, Math.abs(Math.cos(t)) * 2.4);
    const sin = Math.sin(phase), cos = Math.cos(phase);
    const leg = -sin * gait.legSwing * amplitude;
    const arm = -leg / gait.legSwing * gait.armSwing;
    const velocityX = dx * Math.cos(t);
    return {
      x: x + dx * progress,
      y: y + dy * progress,
      facing: Math.abs(dx) > 0.01 && velocityX < 0 ? -1 : 1,
      phase,
      legLeft: leg,
      legRight: -leg,
      // Knees only fold backwards (positive SVG rotation) during the forward swing.
      kneeLeft: Math.max(0, cos) * gait.kneeBend * amplitude,
      kneeRight: Math.max(0, -cos) * gait.kneeBend * amplitude,
      armLeft: arm,
      armRight: -arm,
      bob: gait.bounce * (Math.abs(cos) - 1) * amplitude,
      roll: -sin * gait.roll * amplitude,
    };
  }

  function samplePath(walker, seconds, gait) {
    const points = [];
    for (let i = 0; i < walker.route.length; i += 2) points.push([walker.route[i], walker.route[i + 1]]);
    const [x, y] = points[0];
    if (!walker.active) {
      const breath = Math.sin(seconds * 1.45 + walker.index * 1.7) * 0.22;
      return { x, y, facing: 1, phase: 0, legLeft: 0, legRight: 0, kneeLeft: 0,
        kneeRight: 0, armLeft: 0, armRight: 0, bob: breath, roll: 0 };
    }
    const lengths = [];
    let total = 0, direction = 1, horizontalSeen = false;
    for (let i = 1; i < points.length; i++) {
      const dx = points[i][0] - points[i - 1][0];
      const length = Math.hypot(dx, points[i][1] - points[i - 1][1]);
      lengths.push(length); total += length;
      if (!horizontalSeen && Math.abs(dx) > 0.01) {
        direction = dx < 0 ? -1 : 1; horizontalSeen = true;
      }
    }
    if (!(total > 0)) return { x, y, facing: 1, phase: 0, legLeft: 0, legRight: 0,
      kneeLeft: 0, kneeRight: 0, armLeft: 0, armRight: 0, bob: 0, roll: 0 };
    const duration = Math.max(3 + (walker.index % 4), 0.48 * total / MAX_WALK_SPEED);
    const t = seconds / duration + walker.index * 2.35;
    const progress = 0.5 + 0.48 * Math.sin(t);
    let remaining = progress * total, segment = 0;
    while (segment < lengths.length - 1 && remaining > lengths[segment]) {
      remaining -= lengths[segment]; segment++;
    }
    const local = lengths[segment] ? Math.min(1, Math.max(0, remaining / lengths[segment])) : 0;
    const from = points[segment], to = points[segment + 1];
    const px = from[0] + (to[0] - from[0]) * local, py = from[1] + (to[1] - from[1]) * local;
    const phase = progress * total / gait.stride * TAU * gait.cadence;
    const amplitude = Math.min(1, Math.abs(Math.cos(t)) * 2.4);
    const sin = Math.sin(phase), cos = Math.cos(phase);
    const leg = -sin * gait.legSwing * amplitude;
    const arm = -leg / gait.legSwing * gait.armSwing;
    return {
      x: px,
      y: py,
      facing: direction * (Math.cos(t) < 0 ? -1 : 1),
      phase,
      legLeft: leg,
      legRight: -leg,
      kneeLeft: Math.max(0, cos) * gait.kneeBend * amplitude,
      kneeRight: Math.max(0, -cos) * gait.kneeBend * amplitude,
      armLeft: arm,
      armRight: -arm,
      bob: gait.bounce * (Math.abs(cos) - 1) * amplitude,
      roll: -sin * gait.roll * amplitude,
    };
  }

  // A little role character without touching gameplay: feet, weight and poise
  // differ slightly per craft. The values stay subtle at the map's scale.
  registerGait("producer", { stride: 13.5, legSwing: 27, armSwing: 21, bounce: 1.3, roll: 1.25 });
  registerGait("builder", { stride: 12.4, legSwing: 23, kneeBend: 29, armSwing: 15, bounce: 1.55, roll: 0.95 });
  registerGait("forester", { stride: 14, legSwing: 27, armSwing: 21, bounce: 1.25 });
  registerGait("fisher", { stride: 12.4, legSwing: 23, armSwing: 18, bounce: 1.45, roll: 1.45 });
  registerGait("farmer", { stride: 12.7, legSwing: 24, armSwing: 17, bounce: 1.4, roll: 1.1 });
  registerGait("engineer", { stride: 13.3, legSwing: 25, armSwing: 17, bounce: 1.3 });

  return Object.freeze({ version: "1.0", createWalker, sampleWalker, gaitFor, registerGait });
});
