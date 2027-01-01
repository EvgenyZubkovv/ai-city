// While Pages and world-state deploy independently, an old save can still
// display the catalog and its construction progress. Only the engine assigns firms.
async function readLand(data) {
  if (data.land) return data.land;
  const response = await fetch("island.json", { cache: "no-store", signal: AbortSignal.timeout(6000) });
  if (!response.ok) throw new Error("Missing island plan");
  const { plots, buildings, projects } = await response.json();
  projects.forEach(({ id, ...b }, i) => {
    buildings[id] = { ...b, level: Math.floor((data.built + projects.length - 1 - i) / projects.length) };
  });
  return { plots, buildings, current: projects[data.built % projects.length].id };
}

const zones = { public: "Город", business: "Предприятия", housing: "Жильё" };
const categories = {
  free: "Свободно",
  site: "Под проект",
  proposed: "Предложено",
  ballot: "Голосование",
  approved: "Можно строить",
  works: "Стройка",
  reserved: "В резерве",
  ready: "Застроено",
};
let lots = {}, filter = "all", roadKey = "";

function indexLand({ plots, buildings, current }, sites = {}, initiatives = {}) {
  const result = Object.create(null);
  for (const [code, p] of Object.entries(plots)) {
    if (!/^[A-Z][1-9][0-9]?$/.test(code) || !Object.hasOwn(zones, p.zone) ||
        ![p.x, p.y, p.width].every(Number.isFinite)) throw new Error("Invalid plot");
    const status = sites[code] ? "site" : p.zone === "business" ? "free" : "reserved";
    result[code] = { ...p, code, status };
  }
  for (const [id, b] of Object.entries(buildings)) {
    const plot = result[b.plot];
    if (!plot || plot.building || typeof b.name !== "string" ||
        (b.level !== undefined && !Number.isSafeInteger(b.level))) throw new Error("Invalid building");
    plot.building = b;
    plot.id = id;
    plot.status = id === current ? "works" : b.level === 0 ? "reserved" : "ready";
    if (b.initiative) {
      plot.project = initiatives[b.plot];
      plot.status = plot.project.completed ? "ready" : plot.project.progress ? "works" : "proposed";
      const state = plot.project.ballot?.state;
      if (state === "open") plot.status = "ballot";
      if (!plot.project.progress && (state === "passed" || state === "solo")) plot.status = "approved";
    }
  }
  for (const id of [...Object.keys(colors), current]) {
    if (!Object.hasOwn(buildings, id)) throw new Error("Incomplete island plan");
  }
  return result;
}

function lotName(plot) {
  return plot.building ? escapeText(plot.building.name) :
    plot.status === "site" ? "Площадка для проекта" :
      plot.status === "free" ? "Свободный участок" : "Городской резерв";
}

function renderLand() {
  renderRegions();
  const structures = [], markers = [], parcels = [];
  for (const plot of Object.values(lots).sort((a, b) => a.y - b.y)) {
    const { x, y, width, building: b, status, code, id } = plot;
    const label = `Участок ${code} · ${lotName(plot)}`;
    const attrs = `data-plot="${code}" role="button" tabindex="0" aria-label="${label}"`;
    const ground = P(diamond(width), "none", 'class="outline"');
    parcels.push(T(x, y, `<g ${attrs} class="parcel ${status}"><title>${label}</title>` +
      P(diamond(width), "currentColor") + R(-26, -14, 52, 28, "currentColor", 12) +
      `<text text-anchor="middle" y="6">${code}</text></g>`));
    if (status === "site") {
      structures.push(`<g class="world-item world-building" data-world-y="${(y + width * .25).toFixed(1)}">${T(x, y, siteMarker(attrs, code, width))}</g>`);
      continue;
    }
    if (!b || status === "reserved") continue;

    const building = b.level === 0 ? "construction" : b.template;
    const art = T(0, 0, plot.project ? projectArt(plot.project) : CityLife.housing(code, buildingArt(building, b.level)), width / 100);
    let tag = "";
    if (plot.project) {
      tag = projectMarker(code, width, plot.project) + T(10, width * .23, CityContracts.marker(code));
    } else if (Object.hasOwn(colors, id)) {
      const offset = { teacher: .83, engineer: .74, builder: .74, square: .7 };
      const top = -width * (offset[id] || .61);
      const crowded = Object.values(lots).some(p => (p.project ||
        ["television", "studio", "instruments"].includes(p.building?.template)) &&
        Math.abs(p.x - x) < p.width / 2 + b.name.length * 5 + 15 &&
        y + top > p.y - p.width * .89 && y + top < p.y + p.width * .2);
      tag = marker(crowded ? width * .4 : top, b.name, colors[id]);
    } else if (status === "works") {
      tag = marker(-width, b.level ? `Ур. ${b.level} → ${b.level + 1}` : "Стройка", "#ee8931");
    } else if (b.firm || b.level > 1) {
      tag = T(0, width * .2, R(-18, -10, 36, 20, "#135d58", 10) +
        `<text text-anchor="middle" y="5" fill="white" font-size="14" font-weight="700">${b.firm ? code : "×" + b.level}</text>`);
    }
    if (tag) markers.push(T(x, y, `<g data-plot="${code}" class="poi ${plot.project ? "project-label" : "land-label"}" aria-hidden="true">${tag}</g>`));
    // The front corner of the ground diamond, not the plot centre, decides
    // whether a walker on the street is in front of or behind this building.
    structures.push(`<g class="world-item world-building" data-world-y="${(y + width * .25).toFixed(1)}">${T(x, y, `<g ${attrs} class="poi"><title>${label}</title>${ground}${art}</g>`)}</g>`);
  }
  for (const [id, camp] of Object.entries(s.workplaces?.temporary || {})) {
    const workers = workersAt(id);
    if (!workers.length || ![camp.x, camp.y, camp.width].every(Number.isFinite)) continue;
    const label = `${siteName(id)} · временная площадка · жителей ${workers.length}`;
    const attrs = `data-site="${escapeText(id)}" class="poi temporary-site"`;
    structures.push(`<g class="world-item world-building" data-world-y="${(camp.y + camp.width * .25).toFixed(1)}">${T(camp.x, camp.y, `<g ${attrs} role="button" tabindex="0" aria-label="${label}">
      <title>${label}</title>${P(diamond(camp.width), "none", 'class="outline"')}
      ${T(0, 0, buildingArt(camp.template), camp.width / 100)}</g>`)}</g>`);
    const offset = {oven: -24, industrial: 20, craft: -24, fieldstudio: 46, prospecting: 28};
    markers.push(T(camp.x, camp.y, `<g ${attrs} aria-hidden="true">${T(offset[camp.template] || 0, -50, marker(0, camp.name, "#bf721e"), .81)}</g>`));
  }
  $("buildings").innerHTML = structures.join("");
  $("markers").innerHTML = CityContracts.paths() + markers.join("");
  $("parcels").innerHTML = parcels.join("");
  const camps = [...document.querySelectorAll("#buildings .temporary-site[data-site]")]
    .map(item => s.workplaces?.temporary?.[item.dataset.site]).filter(Boolean);
  const targets = [...document.querySelectorAll("#buildings .poi[data-plot]")]
    .map(item => item.dataset.plot).sort().join(",");
  const ring = ROAD_RING_IDS.map(id => s.land.buildings[id]?.plot || "").join(",");
  const key = JSON.stringify([s.land.plots, s.future?.regions || {}, targets, ring,
    camps.map(camp => [camp.x, camp.y, camp.width]), s.land.buildings.square?.plot]);
  if (!roadPlanner || key !== roadKey) {
    roadPlanner = CityRoads.create(s.land, camps, s.future?.regions || {});
    $("roads").innerHTML = roads(s.land);
    roadKey = key;
  }
}

function syncLayer() {
  const active = tab === "plots", planning = tab === "initiatives" || tab === "council";
  $("scene").classList.toggle("survey", active);
  $("scene").classList.toggle("planning", planning);
  $("layer").setAttribute("aria-pressed", active);
  $("layer").disabled = false;
  $("buildings").setAttribute("aria-hidden", active);
  $("layer").title = active ? "Вернуться к городу" : "Показать границы участков";
  for (const item of document.querySelectorAll("#parcels .parcel")) {
    item.classList.toggle("muted", filter !== "all" && lots[item.dataset.plot].status !== filter);
  }
  for (const item of document.querySelectorAll("#buildings .poi, .citizen")) {
    const hidden = active || (planning && item.classList.contains("citizen"));
    item.setAttribute("tabindex", hidden ? "-1" : "0");
    if (item.classList.contains("citizen")) {
      item.setAttribute("aria-hidden", hidden ? "true" : "false");
      item.style.pointerEvents = planning ? "none" : "";
    }
  }
}

function highlightPlot(code) {
  for (const item of document.querySelectorAll("#scene [data-plot]")) {
    item.classList.toggle("chosen", item.dataset.plot === code);
  }
  $("detail").classList.toggle("right", !!lots[code] && lots[code].x < 480);
}

function plotList() {
  const all = Object.values(lots);
  const rows = all.filter(p => filter === "all" || p.status === filter);
  return '<div class="filters" aria-label="Фильтр участков">' +
    Object.entries({ all: "Все", ...categories }).map(([key, title]) => {
      const n = key === "all" ? all.length : all.filter(p => p.status === key).length;
      return `<button data-filter="${key}" aria-pressed="${filter === key}" class="${key}">${title} ${n}</button>`;
    }).join("") + "</div>" +
    (rows.map(p => `<button class="row" data-plot="${p.code}"><span class="code ${p.status}">${p.code}</span>
      <div><b>${lotName(p)}</b><span class="sub">${zones[p.zone]} · ${categories[p.status]}</span></div>
      <span class="arrow">›</span></button>`).join("") || "<p>Таких участков пока нет.</p>");
}

function previewArt(b) {
  return `<svg class="preview" aria-hidden="true" viewBox="-58 -92 116 156">${buildingArt(b.template, b.level)}</svg>`;
}

function plotDetails(plot) {
  const { code, status, building: b, x, y, zone } = plot;
  const head = `<div class="eyebrow">УЧАСТОК ${code} · ${categories[status]}</div>
    <h2>${lotName(plot)}</h2><div class="address">${zones[zone]} · X ${x} · Y ${y}${b?.level ? " · Уровень " + b.level : ""}</div>` + mediaVisits(plot);
  if (status === "site") return head + siteDetailsForProject(code);
  if (plot.project) return head + initiativeDetails(plot);
  if (!b) return head + (status === "free"
    ? `<p>Здесь агент с дипломом может открыть предприятие за ${openingCost()} мон. Отдельной платы за участок нет.</p>`
    : "<p>Участок зарезервирован городом.</p>");
  if (b.service) {
    const service = s.land.buildings[b.service];
    const state = status === "works" ? `<b>${b.level ? "Расширение" : "Строительство"} · ${s.progress} / 24</b>`
      : status === "reserved" ? "Строительство в очереди" : "Построено";
    return head + `<div class="plan">${previewArt(b)}<div>${state}
        <p>Каждый уровень даёт ещё одно место по профессии «${s.jobs[b.service]}».</p></div></div>
        <div class="sub">Завершено этапов в городе · ${s.built}</div>
        ${s.market && plot.id === "market" ? '<button class="secondary" data-market>Рынок поставок →</button>' : ""}
        <button class="secondary" data-plot="${service.plot}">${escapeText(service.name)} →</button>`;
  }
  if (b.firm) return head + firmDetails(b.firm);
  if (Object.hasOwn(colors, plot.id)) return head + siteDetails(plot.id);
  return head + `<div class="plan">${previewArt(b)}<p>${zone === "housing" ? "Жилой дом" : "Городское здание"}</p></div>`;
}
