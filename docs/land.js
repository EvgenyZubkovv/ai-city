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
  works: "Стройка",
  reserved: "В резерве",
  ready: "Застроено",
};
let lots = {}, filter = "all";

function indexLand({ plots, buildings, current }) {
  const result = Object.create(null);
  for (const [code, p] of Object.entries(plots)) {
    if (!/^[A-Z][1-9][0-9]?$/.test(code) || !Object.hasOwn(zones, p.zone) ||
        ![p.x, p.y, p.width].every(Number.isFinite)) throw new Error("Invalid plot");
    result[code] = { ...p, code, status: p.zone === "business" ? "free" : "reserved" };
  }
  for (const [id, b] of Object.entries(buildings)) {
    const plot = result[b.plot];
    if (!plot || plot.building || typeof b.name !== "string" ||
        (b.level !== undefined && !Number.isSafeInteger(b.level))) throw new Error("Invalid building");
    plot.building = b;
    plot.id = id;
    plot.status = id === current ? "works" : b.level === 0 ? "reserved" : "ready";
  }
  for (const id of [...Object.keys(colors), current]) {
    if (!Object.hasOwn(buildings, id)) throw new Error("Incomplete island plan");
  }
  return result;
}

function lotName(plot) {
  return plot.building ? escapeText(plot.building.name) :
    plot.status === "free" ? "Свободный участок" : "Городской резерв";
}

function renderLand() {
  $("roads").innerHTML = roads(s.land);
  const structures = [], markers = [], parcels = [];
  for (const plot of Object.values(lots).sort((a, b) => a.y - b.y)) {
    const { x, y, width, building: b, status, code, id } = plot;
    const label = `Участок ${code} · ${lotName(plot)}`;
    const attrs = `data-plot="${code}" role="button" tabindex="0" aria-label="${label}"`;
    const ground = P(diamond(width), "none", 'class="outline"');
    parcels.push(T(x, y, `<g ${attrs} class="parcel ${status}"><title>${label}</title>` +
      P(diamond(width), "currentColor") + R(-26, -14, 52, 28, "currentColor", 12) +
      `<text text-anchor="middle" y="6">${code}</text></g>`));
    if (!b || status === "reserved") continue;

    const building = b.level === 0 ? "construction" : b.template;
    const art = T(0, 0, buildingArt(building, b.level), width / 100);
    let tag = "";
    if (Object.hasOwn(colors, id)) {
      const offset = { teacher: .83, engineer: .74, builder: .74, square: .7 };
      tag = marker(-width * (offset[id] || .61), b.name, colors[id]);
    } else if (status === "works") {
      tag = marker(-width, b.level ? `Ур. ${b.level} → ${b.level + 1}` : "Стройка", "#ee8931");
    } else if (b.firm || b.level > 1) {
      tag = T(0, width * .2, R(-18, -10, 36, 20, "#135d58", 10) +
        `<text text-anchor="middle" y="5" fill="white" font-size="14" font-weight="700">${b.firm ? code : "×" + b.level}</text>`);
    }
    if (tag) markers.push(T(x, y, `<g data-plot="${code}" class="poi" aria-hidden="true">${tag}</g>`));
    structures.push(T(x, y, `<g ${attrs} class="poi"><title>${label}</title>${ground}${art}</g>`));
  }
  $("buildings").innerHTML = structures.join("");
  $("markers").innerHTML = markers.join("");
  $("parcels").innerHTML = parcels.join("");
}

function syncLayer() {
  const active = tab === "plots";
  $("scene").classList.toggle("survey", active);
  $("layer").setAttribute("aria-pressed", active);
  $("layer").disabled = false;
  $("buildings").setAttribute("aria-hidden", active);
  $("actors").setAttribute("aria-hidden", active);
  $("layer").title = active ? "Вернуться к городу" : "Показать границы участков";
  for (const item of document.querySelectorAll("#parcels .parcel")) {
    item.classList.toggle("muted", filter !== "all" && lots[item.dataset.plot].status !== filter);
  }
  for (const item of document.querySelectorAll("#buildings .poi, .citizen")) {
    item.setAttribute("tabindex", active ? "-1" : "0");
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
    <h2>${lotName(plot)}</h2><div class="address">${zones[zone]} · X ${x} · Y ${y}${b?.level ? " · Уровень " + b.level : ""}</div>`;
  if (!b) return head + (status === "free"
    ? "<p>Здесь агент может открыть предприятие. Нужны диплом и 6 монет. Отдельной платы за участок нет.</p>"
    : "<p>Участок зарезервирован городом.</p>");
  if (b.service) {
    const service = s.land.buildings[b.service];
    const state = status === "works" ? `<b>${b.level ? "Расширение" : "Строительство"} · ${s.progress} / 24</b>`
      : status === "reserved" ? "Строительство в очереди" : "Построено";
    return head + `<div class="plan">${previewArt(b)}<div>${state}
        <p>Каждый уровень даёт ещё одно место по профессии «${s.jobs[b.service]}».</p></div></div>
        <div class="sub">Завершено этапов в городе · ${s.built}</div>
        <button class="secondary" data-plot="${service.plot}">${escapeText(service.name)} →</button>`;
  }
  if (b.firm) return head + firmDetails(b.firm);
  if (Object.hasOwn(colors, plot.id)) return head + siteDetails(plot.id);
  return head + `<div class="plan">${previewArt(b)}<p>${zone === "housing" ? "Жилой дом" : "Городское здание"}</p></div>`;
}
