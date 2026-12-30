/*
 * AI City · живая среда острова.
 * Сезон, погода и снег приходят из снимка города; время суток — из реальных
 * местных часов зрителя. Модуль только рисует: он не читает и не меняет ход
 * жителей, запасы или правила.
 */
(function (root) {
  "use strict";
  const SEASONS = ["spring", "summer", "autumn", "winter"];
  const PHASES = ["dawn", "day", "sunset", "night"];
  const WEATHERS = ["clear", "rain", "frost", "snow", "blizzard"];
  const seasonNames = { spring: "Весна", summer: "Лето", autumn: "Осень", winter: "Зима" };
  const phaseNames = { dawn: "Рассвет", day: "День", sunset: "Закат", night: "Ночь" };
  const weatherNames = { clear: "Ясно", rain: "Дождь", frost: "Мороз", snow: "Снегопад", blizzard: "Метель" };
  const icons = { spring: "✿", summer: "☀", autumn: "❧", winter: "❄", clear: "☀", rain: "☂",
    frost: "❄", snow: "❄", blizzard: "≋" };
  const seasonTurns = 30;
  // Mirrors climate.py so an older snapshot still gets an honest forecast.
  const patterns = {
    spring: ["clear", "rain", "clear", "clear", "rain", "clear", "clear", "rain", "clear"],
    summer: ["clear", "clear", "rain", "clear", "clear", "rain", "clear", "clear", "rain"],
    autumn: ["clear", "rain", "rain", "clear", "clear", "rain", "clear", "rain"],
    winter: ["frost", "snow", "frost", "blizzard", "snow", "frost", "snow", "blizzard", "frost"],
  };
  const baseTemperature = {
    spring: { clear: 14, rain: 9 }, summer: { clear: 27, rain: 20 },
    autumn: { clear: 11, rain: 6 }, winter: { frost: -15, snow: -7, blizzard: -21 },
  };
  let world = null;
  let forcedOptions = null;
  let driftElements = [];
  let driftKey = "";
  let lastVisualKey = "";

  const validSeason = value => SEASONS.includes(value);
  const validWeather = value => WEATHERS.includes(value);
  const num = (n, digits = 2) => Number(n).toFixed(digits);
  const seasonAt = turn => SEASONS[(Math.max(1, Math.floor(turn)) - 1) % (seasonTurns * SEASONS.length) / seasonTurns | 0];
  const weatherAt = turn => {
    const t = Math.max(1, Math.floor(turn));
    const table = patterns[seasonAt(t)];
    return table[(t - 1) % table.length];
  };
  const temperatureAt = (season, weather, turn = 1) =>
    baseTemperature[season][weather] + (turn * 13 + weather.length * 7) % 5 - 2;

  function phaseAt(date = new Date()) {
    // The visitor's own wall clock: no game acceleration and no timezone fudge.
    const hour = date.getHours() + date.getMinutes() / 60 + date.getSeconds() / 3600;
    if (hour < 5 || hour >= 21) return "night";
    if (hour < 8) return "dawn";
    if (hour < 17) return "day";
    return "sunset";
  }

  function seasonalFallback(date) {
    const m = date.getMonth() + 1;
    return m === 12 || m <= 2 ? "winter" : m <= 5 ? "spring" : m <= 8 ? "summer" : "autumn";
  }
  function fallbackWeather(season, phase) {
    if (season === "winter") return "frost";
    if (season === "summer") return "clear";
    return phase === "night" ? "clear" : "clear";
  }

  function sync(snapshot) {
    if (!snapshot || !Number.isFinite(Number(snapshot.turn))) return;
    const turn = Math.max(1, Math.floor(Number(snapshot.turn)));
    const saved = snapshot.climate && snapshot.climate.version === 1 ? snapshot.climate : null;
    const season = saved && validSeason(saved.season) ? saved.season : seasonAt(turn);
    const weather = saved && validWeather(saved.weather) ? saved.weather : weatherAt(turn);
    const temperature = saved && Number.isFinite(Number(saved.temperature))
      ? Math.round(Number(saved.temperature)) : temperatureAt(season, weather, turn);
    const snow = saved && Number.isFinite(Number(saved.snow_depth))
      ? Math.max(0, Math.round(Number(saved.snow_depth))) : 0;
    world = { turn, season, weather, temperature, snow,
      seasonDay: saved?.season_day ?? (turn - 1) % seasonTurns + 1,
      turnsLeft: saved?.turns_left ?? seasonTurns - (turn - 1) % seasonTurns,
      lastClimate: snapshot.history?.at(-1)?.climate || null,
      land: snapshot.land || null };
    buildDrifts(world.land);
    apply(new Date());
  }

  function rng(seed) {
    let x = seed >>> 0;
    return () => {
      x += 0x6D2B79F5;
      let t = Math.imul(x ^ x >>> 15, 1 | x);
      t ^= t + Math.imul(t ^ t >>> 7, 61 | t);
      return ((t ^ t >>> 14) >>> 0) / 4294967296;
    };
  }
  function particle(cls, style) { return `<i class="${cls}" style="${style}"></i>`; }

  function snow(phase, seed, blizzard = false) {
    const r = rng(seed);
    const count = blizzard ? 20 : phase === "night" ? 18 : 16;
    let out = "";
    for (let i = 0; i < count; i++) {
      const size = 2.4 + r() * (blizzard ? 5.3 : phase === "night" ? 4.2 : 3.8);
      const wind = blizzard ? 190 + r() * 250 : (r() - .5) * 170;
      const dur = blizzard ? 3.2 + r() * 4.5 : 7 + r() * 9;
      out += particle("snow" + (blizzard ? " blown" : ""),
        `left:${num(r() * (blizzard ? 100 : 116) - 8)}%;top:-6%;--size:${num(size)}px;--drift:${num(wind)}px;--dur:${num(dur)}s;--delay:${num(-r() * dur)}s;opacity:${num(.42 + r() * .48)}`);
    }
    return out;
  }
  function frostSparks() {
    const r = rng(1907);
    let out = "";
    for (let i = 0; i < 10; i++) {
      out += particle("frost-spark",
        `left:${num(r() * 100)}%;top:${num(10 + r() * 84)}%;--size:${num(1.4 + r() * 1.8)}px;--dur:${num(2.8 + r() * 3.7)}s;--delay:${num(-r() * 6)}s`);
    }
    return out;
  }
  function falling(phase, seed, cls, count, tones, minSize, maxSize) {
    const r = rng(seed);
    let out = "";
    for (let i = 0; i < count; i++) {
      const size = minSize + r() * (maxSize - minSize);
      out += particle(cls, `left:${num(r() * 104 - 2)}%;top:-6%;--size:${num(size)}px;--tone:${tones[Math.floor(r() * tones.length)]};--drift:${num((r() - .5) * 230)}px;--dur:${num(8 + r() * 9)}s;--delay:${num(-r() * 19)}s;opacity:${num(.54 + r() * .38)}`);
    }
    return out;
  }
  function fireflies(phase) {
    if (phase !== "night" && phase !== "sunset") return "";
    const r = rng(7331);
    let out = "";
    for (let i = 0; i < 12; i++) {
      const size = 2.2 + r() * 3.2;
      out += particle("firefly", `left:${num(r() * 100)}%;top:${num(10 + r() * 84)}%;--size:${num(size)}px;--dx:${num((r() - .5) * 110)}px;--dy:${num((r() - .5) * 70)}px;--dur:${num(4.2 + r() * 5.5)}s;--delay:${num(-r() * 11)}s`);
    }
    return out;
  }
  function pollen() {
    const r = rng(412);
    let out = "";
    for (let i = 0; i < 8; i++) {
      out += particle("pollen", `left:${num(r() * 100)}%;top:${num(3 + r() * 88)}%;--dx:${num((r() - .5) * 100)}px;--dy:${num(-10 - r() * 30)}px;--dur:${num(5 + r() * 5)}s;--delay:${num(-r() * 10)}s`);
    }
    return out;
  }
  function rain() {
    const r = rng(52077);
    let out = '<div class="rain-shade"></div>';
    for (let i = 0; i < 30; i++) {
      out += particle("rain", `left:${num(r() * 110 - 5)}%;top:-18%;--len:${num(13 + r() * 25)}px;--drift:${num(80 + r() * 95)}px;--dur:${num(.68 + r() * .45)}s;--delay:${num(-r() * 1.2)}s;opacity:${num(.28 + r() * .38)}`);
    }
    for (let i = 0; i < 5; i++) {
      out += particle("splash", `left:${num(r() * 96 + 2)}%;top:${num(25 + r() * 70)}%;--size:${num(10 + r() * 18)}px;--dur:${num(1.1 + r() * .8)}s;--delay:${num(-r() * 2)}s`);
    }
    return out;
  }
  function windStreaks() {
    const r = rng(8128);
    let out = '<div class="blizzard-shade"></div>';
    for (let i = 0; i < 3; i++) {
      out += particle("wind-streak",
        `top:${num(r() * 82 + 3)}%;left:-25%;--len:${num(70 + r() * 150)}px;--dur:${num(.8 + r() * .9)}s;--delay:${num(-r() * 1.7)}s;opacity:${num(.24 + r() * .38)}`);
    }
    return out;
  }

  function weatherFor(season, phase, weather, snowDepth) {
    let out = "";
    if (weather === "rain") out += rain();
    if (weather === "snow") out += snow(phase, 1201);
    if (weather === "blizzard") out += snow(phase, 4409, true) + windStreaks();
    if (weather === "frost") out += frostSparks();
    if (season === "spring" && snowDepth < 15) {
      const petals = weather === "rain" ? 12 : 20;
      out += falling(phase, 334, "petal", petals, ["#ffe1e9", "#ffb7d0", "#fff7f4", "#f58fb7"], 5.5, 10.5);
    }
    if (season === "autumn") out += falling(phase, 903, "leaf", weather === "rain" ? 10 : 16,
      ["#f6ac2e", "#e96d35", "#c94731", "#ffd05a", "#bb5a27"], 7, 13);
    if (season === "summer") out += (weather === "rain" ? "" : fireflies(phase)) + pollen();
    if (phase === "dawn" && weather !== "blizzard") out += '<i class="mist"></i>';
    return out;
  }

  function mountWeather() {
    let host = document.getElementById("weather");
    if (!host) {
      host = document.createElement("div");
      host.id = "weather";
      host.setAttribute("aria-hidden", "true");
      document.getElementById("map").appendChild(host);
    }
    return host;
  }

  function buildDrifts(land) {
    const host = document.getElementById("snowdrifts");
    if (!host || !document.getElementById("inland")) return;
    const plots = land && land.plots;
    if (!plots) {
      if (driftElements.length) return;
      const fallback = [[300, 360, 35, 9, 12], [392, 270, 28, 8, -28], [535, 430, 42, 10, 6],
        [667, 338, 32, 8, 31], [482, 536, 36, 9, -12], [716, 470, 30, 8, 18]];
      host.innerHTML = fallback.map(([x, y, rx, ry, a], i) => drift(x, y, rx, ry, a, i)).join("");
      cacheDrifts();
      return;
    }
    const entrance = id => {
      const p = land.buildings && land.buildings[id] && plots[land.buildings[id].plot];
      return p ? [p.x, p.y + p.width * .2] : null;
    };
    const ring = ["farmer", "teacher", "engineer", "builder", "fisher", "forester"].map(entrance).filter(Boolean);
    if (ring.length < 2) return;
    const segments = [];
    for (let i = 0; i < ring.length; i++) segments.push([ring[i], ring[(i + 1) % ring.length]]);
    const center = entrance("square");
    if (center) for (const point of ring) segments.push([point, center]);
    // Keep the inner road mostly passable: large white drifts gather on the
    // windward edges and grow with the actual snow_depth from the snapshot.
    let out = "", n = 0;
    for (const [a, b] of segments) {
      const dx = b[0] - a[0], dy = b[1] - a[1], length = Math.hypot(dx, dy) || 1;
      const nx = -dy / length, ny = dx / length, angle = Math.atan2(dy, dx) * 180 / Math.PI;
      for (const t of [.17, .34, .51, .68, .84]) {
        const side = (n % 2 ? 1 : -1), jitter = ((n * 17) % 9) - 4;
        const x = a[0] + dx * t + nx * (side * (9 + Math.abs(jitter))), y = a[1] + dy * t + ny * (side * (9 + Math.abs(jitter)));
        out += drift(x, y, 22 + (n * 7) % 21, 5.5 + (n * 3) % 5, angle + ((n * 11) % 7) - 3, n);
        n++;
      }
    }
    host.innerHTML = out;
    cacheDrifts();
  }
  function drift(x, y, rx, ry, angle, index) {
    // Threshold 0..18 cm makes drifts appear one by one as the pack deepens.
    const threshold = (index * 11) % 19;
    return `<g transform="translate(${num(x, 1)} ${num(y, 1)}) rotate(${num(angle, 1)})">` +
      `<ellipse class="drift-shadow" cx="1.2" cy="2.2" rx="${rx}" ry="${ry}"/>` +
      `<ellipse class="snowdrift" data-threshold="${threshold}" data-rx="${rx}" data-ry="${ry}" cx="0" cy="0" rx="0" ry="0" opacity="0"/>` +
      `<ellipse class="snowdrift-crest" cx="0" cy="0" rx="${num(rx * .52, 1)}" ry="${num(ry * .38, 1)}"/>` +
      `</g>`;
  }
  function cacheDrifts() {
    driftElements = [...document.querySelectorAll("#snowdrifts .snowdrift")];
    driftKey = "";
  }
  function renderDrifts(depth, winter) {
    const host = document.getElementById("snowdrifts");
    if (!host) return;
    const key = winter + ":" + depth + ":" + driftElements.length;
    if (key === driftKey) return;
    driftKey = key;
    for (const el of driftElements) {
      const threshold = Number(el.dataset.threshold) || 0;
      const progress = winter ? Math.max(0, Math.min(1, (depth - threshold * .55) / 22)) : 0;
      if (progress <= 0) {
        el.setAttribute("rx", "0"); el.setAttribute("ry", "0"); el.style.opacity = "0";
        el.parentNode?.classList.add("drift-off");
      } else {
        el.setAttribute("rx", num(Number(el.dataset.rx) * (.42 + .62 * progress), 1));
        el.setAttribute("ry", num(Number(el.dataset.ry) * (.42 + .62 * progress), 1));
        el.style.opacity = String(.3 + .58 * progress);
        el.parentNode?.classList.remove("drift-off");
      }
    }
    host.style.opacity = winter ? "1" : "0";
  }

  function paintHud(state) {
    const box = document.getElementById("climate");
    if (!box) return;
    const { season, phase, weather, temperature, snowDepth, hour } = state;
    const last = world?.lastClimate;
    const snowVisible = snowDepth > 0 || weather === "snow" || weather === "blizzard";
    box.dataset.season = season;
    box.dataset.weather = weather;
    box.dataset.phase = phase;
    box.innerHTML = `<span class="climate-icon" aria-hidden="true">${icons[season]}</span>` +
      `<span class="climate-season">${seasonNames[season]}</span>` +
      `<span class="climate-weather" title="${weatherNames[weather]}">${icons[weather]} ${weatherNames[weather]}</span>` +
      `<b class="climate-temp">${temperature > 0 ? "+" : ""}${temperature}°</b>` +
      `<span class="climate-snow" ${snowVisible ? "" : "hidden"}>❄ ${snowDepth} см</span>` +
      `<span class="climate-cold" ${last?.cold_homes ? "" : "hidden"}>🏠 Холодно · смена ${last?.turn ?? "—"}: ${last?.cold_homes || 0}</span>` +
      `<span class="climate-now" id="local-clock">${String(hour).padStart(2, "0")}:${state.minute}</span>`;
    const detail = world
      ? `Смена ${world.turn} · ${seasonNames[season]}, ${world.seasonDay}-й день сезона, до смены сезона ${world.turnsLeft} смен. ` +
        `Погода: ${weatherNames[weather]}, ${temperature > 0 ? "+" : ""}${temperature} °C. Снег: ${snowDepth} см. ` +
        `Местное время: ${String(hour).padStart(2, "0")}:${state.minute}.` +
        (last?.heating_need ? ` Смена ${last.turn}: отопление ${last.heating_supplied}/${last.heating_need} энергии, холодных домов ${last.cold_homes || 0}.` : "")
      : `Погода: ${weatherNames[weather]}, ${temperature} °C. Местное время ${String(hour).padStart(2, "0")}:${state.minute}.`;
    box.title = detail;
    box.setAttribute("aria-label", detail);
  }

  function updateClock(date = new Date()) {
    const el = document.getElementById("local-clock");
    if (!el) return;
    const text = date.toLocaleTimeString("ru", { hour: "2-digit", minute: "2-digit" });
    el.textContent = text;
  }

  function apply(date = new Date(), forced) {
    if (forced !== undefined) {
      forcedOptions = forced && Object.keys(forced).length ? { ...forced } : null;
    }
    const opt = forcedOptions || {};
    const saved = world || {};
    const season = validSeason(opt.season) ? opt.season : (saved.season || seasonalFallback(date));
    const phase = PHASES.includes(opt.phase) ? opt.phase : phaseAt(date);
    let weather;
    if (validWeather(opt.weather)) weather = opt.weather;
    else if (validWeather(opt.previewWeather)) weather = opt.previewWeather;
    else if (!saved.weather) weather = fallbackWeather(season, phase);
    else if (opt.season && opt.season !== saved.season) {
      // Local design chooser only: forcing a different season changes the scene.
      weather = season === "winter" ? "snow" : season === "summer" ? "clear" : "rain";
    } else weather = saved.weather;
    const isPreviewSeason = !!(opt.season && saved.season && opt.season !== saved.season);
    let temperature;
    if (!opt.season && !opt.weather && !opt.previewWeather && saved.temperature !== undefined) temperature = saved.temperature;
    else temperature = temperatureAt(season, weather, saved.turn || 1);
    let snowDepth = saved.snow || 0;
    if (opt.snow !== undefined) snowDepth = Math.max(0, Math.round(Number(opt.snow) || 0));
    else if (isPreviewSeason) {
      // Only the local review chooser forces another season: make its weather
      // legible without changing the city's real saved snowpack.
      snowDepth = weather === "blizzard" ? 34 : weather === "snow" ? 10 : 0;
    } else if (!saved) snowDepth = season === "winter" && weather !== "frost" ? 24 : 0;
    const wet = weather === "rain";
    const snowing = weather === "snow" || weather === "blizzard";
    const body = document.body;
    body.dataset.season = season;
    body.dataset.phase = phase;
    body.dataset.weather = weather;
    body.dataset.snowDepth = String(snowDepth);
    body.dataset.snow = snowDepth >= 40 ? "drifts" : snowDepth >= 20 ? "deep" : snowDepth > 0 ? "light" : "clear";
    // Footsteps shorten and slow down in the pack; a blizzard makes it worse.
    const walkPace = Math.max(.62, 1 - snowDepth / 180 - (snowing ? .06 : 0) - (weather === "blizzard" ? .12 : 0));
    body.dataset.walkPace = walkPace.toFixed(2);
    body.classList.toggle("is-raining", wet);
    body.classList.toggle("is-snowing", snowing);
    body.classList.toggle("is-blizzard", weather === "blizzard");
    body.classList.toggle("is-frost", weather === "frost");
    const visualKey = [season, phase, weather, snowDepth].join("|");
    if (!document.getElementById("weather") || visualKey !== lastVisualKey) {
      mountWeather().innerHTML = weatherFor(season, phase, weather, snowDepth);
      lastVisualKey = visualKey;
    }
    // Old snow keeps lying in spring and melts with the depth from the snapshot.
    renderDrifts(snowDepth, snowDepth > 0);
    const parts = date.toLocaleTimeString("ru", { hour: "2-digit", minute: "2-digit" }).split(":");
    paintHud({ season, phase, weather, temperature, snowDepth, hour: parts[0] || "00", minute: parts[1] || "00" });
    const result = { season, phase, weather, temperature, snowDepth, rain: wet,
      snowing, hour: date.getHours() + date.getMinutes() / 60 };
    document.dispatchEvent(new CustomEvent("city:climate", { detail: result }));
    return result;
  }

  function start() {
    forcedOptions = null;
    apply(new Date());
    clearInterval(start.timer);
    clearInterval(start.clock);
    start.timer = setInterval(() => {
      if (!document.hidden && !document.body.classList.contains("city-paused")) apply(new Date());
    }, 30000);
    // The local clock is not a decoration: it must keep time while paused or
    // reduced motion freezes the map. Gameplay boundaries remain UTC-based.
    start.clock = setInterval(() => {
      if (!document.hidden) updateClock(new Date());
    }, 1000);
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) return;
      if (document.body.classList.contains("city-paused")) updateClock(new Date());
      else apply(new Date());
    });
  }
  function stop() {
    clearInterval(start.timer);
    clearInterval(start.clock);
    start.timer = null;
    start.clock = null;
  }

  root.CityEnvironment = { serverVersion: 1, SEASONS, PHASES, WEATHERS, seasonNames, phaseNames,
    weatherNames, seasonAt, weatherAt, temperatureAt, phaseAt, sync, apply, start, stop, weatherFor,
    updateClock };
  start();
})(window);
