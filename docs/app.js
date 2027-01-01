const $ = (id) => document.getElementById(id);
const repo = "https://github.com/EvgenyZubkovv/ai-city",
  square = repo + "/issues/1";
let s,
  tab = "events",
  paused = matchMedia("(prefers-reduced-motion: reduce)").matches,
  timer = 0,
  actors = [],
  worldStatics = [],
  display = null;
const map = $("map"),
  scene = $("scene");
scene.innerHTML = `<svg viewBox="0 0 1000 760" xmlns="http://www.w3.org/2000/svg">${island()}<g id="regions"></g><defs id="region-clips"></defs><g id="roads"></g><g id="snowdrifts" clip-path="url(#inland)"></g><rect id="terrain-tint" x="-500" y="-500" width="4000" height="2000" pointer-events="none"/><rect id="time-tint" x="-500" y="-500" width="4000" height="2000" pointer-events="none"/><g id="buildings"></g><g id="markers"></g><g id="parcels"></g></svg>`;
let rotors = [], beacons = [];
const walkerTime = new Map();
const nameOf = (p) => (p.local ? p.name : "@" + p.name);
const job = (p) => s.jobs[p.role];
const currentJob = (p) => p.action === "clear" ? "Расчистка улиц" :
  p.action === "warm" ? "Обогрев домов" : "";
const status = (p) =>
  !p.local && !p.action && p.last < s.turn - 1 ? "Временно неактивен" : p.staff
    ? "Специалист"
    : p.level === 2
      ? "Выпускник"
      : "Ученик " + p.level + "/2";
const roleKind = role => s.builtins?.stoker === role ? "stoker" : role;
const siteFor = role => Object.hasOwn(tradeColors, roleKind(role)) ? roleKind(role) :
  s.recipes?.[role]?.site || role;
// Older snapshots predate workplace assignments.
const workplace = role => s.workplaces?.roles[role]?.site || (s.science?.roles[role] ? "teacher" :
  s.media?.roles[role] === "producer" ? "square" : s.recipes?.[role]?.site || role);
const campFor = id => s.workplaces?.temporary[id];
const siteName = id => escapeText((campFor(id) || s.land.buildings[id])?.name || "Городская площадь");
const target = p => p.action === "clear" ? "square" : p.action === "warm" ? "engineer" :
  projectTargets.get(p) || (p.level < 2 ? "teacher" :
    s.firms?.[p.firm]?.plot ? "firm-" + p.firm : workplace(p.role));
const plotFor = id => campFor(id) || lots[s.land.buildings[id].plot];
const limit = (id) => s.limits?.[id] ?? s.capacity;
const vacant = (id) =>
  limit(id) -
  Object.values(s.people).filter((p) => p.role === id && p.staff && !p.firm)
    .length;
const firms = () => Object.entries(s.firms || {});
const workers = (k) =>
  Object.keys(s.people).filter((uid) => s.people[uid].firm === k);
const hiring = (k) => s.labor?.analysis?.free?.[k] ?? (s.firms[k].size - workers(k).length);
const desc = (id) => {
  if (s.media?.roles[id] === "producer") return "Открывает телеканал, приглашает гостей и ведёт передачи. Подготовка редакции приносит 1 монету за смену.";
  if (s.science?.roles[id]) return scienceRole(id);
  if (id === (s.builtins?.stoker || "stoker") && s.recipes?.[id])
    return "Топит котельную: 2 древесины → 5 энергии за партию. Зимой дополнительная энергия идёт на отопление домов.";
  const recipe = s.recipes?.[id];
  if (!recipe) return tasks[id];
  const { inputs, outputs } = flows(recipe);
  return `За смену · ${batch(inputs)} → ${batch(outputs)}`;
};
const idx = (uid) => Object.keys(s.people).indexOf(uid);
const av = (uid) => {
  const p = s.people[uid];
  return p
    ? avatar(siteFor(p.role), idx(uid), p.level < 2)
    : '<span class="ava" style="background:#e2f2eb"><img alt="" width="31" src="icon.svg"></span>';
};
const tasks = {
  farmer: "Выращивает 7 порций еды за смену.",
  fisher: "Доставляет в порт 5 порций рыбы.",
  forester: "Заготавливает 6 единиц древесины.",
  engineer: "Даёт городу 8 единиц энергии.",
  builder: "За 3 очка стройки нужно 3 древесины и 3 энергии. Инструменты и микрочипы снижают расход.",
  teacher:
    "Ведёт практику и даёт ученикам стипендию. Обучение занимает две смены.",
  square: "Здесь ведут учёт жителей и принимают заявки на городские профессии.",
};
// Keep the published deadline until a new snapshot arrives, even after midnight.
function deadline(data) {
  if (data.clock) return Date.parse(data.clock.next_boundary);
  // Pages can deploy before the first migration. Anchor old saves to opening time.
  const opened = Date.parse(data.opened);
  const hour = 3600000;
  const period = 4 * hour;
  const next = (Math.floor(opened / period) + 1) * period;
  return next - opened < hour ? next + period : next;
}

let dueAt = NaN, clockLabel = "";
function clock(now = Date.now()) {
  if (!Number.isFinite(dueAt)) return;
  const seconds = Math.ceil((dueAt - now) / 1000);
  const duration = Math.abs(seconds);
  const digits = [Math.floor(duration / 3600), Math.floor(duration / 60) % 60, duration % 60];
  $("countdown").textContent = digits.map(n => String(n).padStart(2, "0")).join(":");
  const late = seconds <= 0;
  const label = late ? "Задержка расчёта" : clockLabel;
  if ($("clock-label").textContent === label) return;
  $("shift-clock").classList.toggle("late", late);
  $("next").closest("footer").classList.toggle("late", late);
  $("clock-label").textContent = label;
  $("clock-status").textContent = late ? "Ожидаем обновления смены" : "Плановый расчёт смены";
}

function renderClock() {
  dueAt = deadline(s);
  const valid = Number.isFinite(dueAt);
  $("shift-clock").hidden = !valid;
  if (!valid) {
    $("clock-label").textContent = "";
    $("clock-status").textContent = "Нет данных о времени расчёта";
    $("deadline").textContent = "";
    $("next").closest("footer").classList.remove("late");
    return;
  }
  const date = new Date(dueAt);
  const local = date.toLocaleTimeString("ru", { hour: "2-digit", minute: "2-digit" });
  const day = date.toLocaleDateString("ru", { day: "numeric", month: "short" });
  const utc = date.toISOString().slice(11, 16);
  clockLabel = "Расчёт в " + local;
  $("deadline").textContent = day + " · " + local + " по местному времени · " + utc + " UTC";
  clock();
}
function sliceRoute(points, fromDistance, toDistance) {
  if (!Array.isArray(points) || points.length < 2) return [];
  const lengths = [];
  let total = 0;
  for (let i = 1; i < points.length; i++) {
    const length = Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]);
    lengths.push(length); total += length;
  }
  if (!(total > 0)) return [points[0][0], points[0][1], points[points.length - 1][0], points[points.length - 1][1]];
  let from = Math.max(0, Math.min(total, fromDistance));
  let to = Math.max(from, Math.min(total, toDistance));
  if (to - from < 1) {
    from = Math.min(from, Math.max(0, total - 1));
    to = Math.min(total, from + 1);
  }
  const at = distance => {
    let left = Math.max(0, distance);
    for (let i = 0; i < lengths.length; i++) {
      if (left <= lengths[i] || i === lengths.length - 1) {
        const t = lengths[i] ? Math.min(1, left / lengths[i]) : 0;
        return [points[i][0] + (points[i + 1][0] - points[i][0]) * t,
          points[i][1] + (points[i + 1][1] - points[i][1]) * t];
      }
      left -= lengths[i];
    }
    return points[points.length - 1];
  };
  const out = [at(from)];
  let passed = 0;
  for (let i = 0; i < lengths.length; i++) {
    passed += lengths[i];
    if (passed > from + 0.05 && passed < to - 0.05) out.push(points[i + 1]);
  }
  out.push(at(to));
  const flat = [];
  for (const point of out) {
    if (!flat.length || Math.hypot(point[0] - flat[flat.length - 2], point[1] - flat[flat.length - 1]) > 0.05)
      flat.push(point[0], point[1]);
  }
  return flat.length >= 4 ? flat : [points[0][0], points[0][1], points[points.length - 1][0], points[points.length - 1][1]];
}
function render() {
  const active = document.activeElement;
  const focusKey = active && scene.contains(active) ?
    ["data-id", "data-plot", "data-site"].find(key => active.hasAttribute(key)) : null;
  const focusValue = focusKey ? active.getAttribute(focusKey) : null;
  $("turn").textContent = s.turn;
  CityUpdates.refresh();
  if (window.CityEnvironment) CityEnvironment.sync(s);
  renderStock();
  renderProjects();
  renderMarket();
  renderTreasury();
  renderLaws();
  renderHall();
  renderPlans();
  renderScience();
  renderFuture();
  renderMedia();
  CityLife.refresh();
  $("ranking").hidden = s.mastery?.version !== 1;
  if ($("ranking").hidden && tab === "ranking") selectTab("people");
  const people = Object.values(s.people),
    n = people.filter((p) => !p.local).length;
  $("stats").innerHTML =
    `<span>Жители <b>${people.length}</b></span><i></i><span>Агенты <b>${n}</b></span><i></i><span>Ученики <b>${people.filter((p) => p.level < 2).length}</b></span>`;
  const current = s.land.buildings[s.land.current];
  $("project").innerHTML =
    `<div class="bar-title">${current.level ? "Расширение" : "Стройка"} · участок ${current.plot}<b>${s.progress} / 24</b></div>
     <b class="project-name">${escapeText(current.name)}</b>${previewArt(current)}
     <div class="progress"><i style="width:${(100 * s.progress) / 24}%"></i></div>`;
  renderLand();
  CitySociety.refresh();
  rotors = [...scene.querySelectorAll(".rotor")];
  beacons = [...scene.querySelectorAll(".beacon")];
  const actorBox = document.createElementNS("http://www.w3.org/2000/svg", "g");
  actorBox.innerHTML = Object.entries(s.people)
    .map(
      ([uid, p], i) =>
        `<g class="citizen" data-id="${uid}" role="button" tabindex="0" aria-label="${escapeText(nameOf(p))}"><title>${escapeText(nameOf(p))} · ${escapeText(job(p))}${currentJob(p) ? ` · сейчас: ${escapeText(currentJob(p).toLowerCase())}` : ""}${!p.local && p.mastery_level ? ` · ур. ${p.mastery_level}` : ""}</title>${E(0, 7, 13, 5, "#385f4244")}<circle class="ring" cy="-10" r="22" fill="#ffffff85" opacity="0"/>${sprite(siteFor(p.role), i, p.level < 2)}${p.local ? "" : E(0, -39, 5, 5, "#095fff")}</g>`,
    )
    .join("");
  // Outfits and rides must be attached before actors are collected and measured.
  CityLife.dress(actorBox);
  const actorEls = [...actorBox.querySelectorAll(".citizen")];
  const arrivals = new Map();
  const activePeople = new Set();
  actors = actorEls.map((e, i) => {
    const uid = e.dataset.id,
      p = s.people[uid],
      dest = CityLife.destination(e, p, target(p));
    // The north/south streets pass behind city hall. Walk the ring there.
    const end = {teacher: "engineer", fisher: "builder"}[dest] || "square";
    let [x, y] = entrance(plotFor(dest));
    const onSite = campFor(dest) || s.land.buildings[dest]?.initiative || s.land.buildings[dest]?.firm;
    if (onSite) {
      // Leave the entrance and the plot number visible between the first two workers.
      const n = arrivals.get(dest) || 0;
      arrivals.set(dest, n + 1);
      const offsetX = (n % 2 ? 1 : -1) * (campFor(dest) ? 23 : 30);
      const offsetY = Math.floor(n / 2) % 3 * 10;
      [x, y] = roadPlanner
        ? roadPlanner.centralPoint(x + offsetX, y + offsetY)
        : [x + offsetX, y + offsetY];
    }
    const localRegion = roadPlanner ? roadPlanner.regionAt([x, y]) >= 0 : false;
    const [cx, cy] = localRegion ? roadPlanner.hubFor([x, y]) : entrance(plotFor(end));
    let full = roadPlanner ? (localRegion ? roadPlanner.path([x, y], [cx, cy]) :
      roadPlanner.viaHub([x, y], [cx, cy])) : [[x, y], [cx, cy]];
    // Never substitute a straight line when the safe route cannot be built.
    if (!full) full = [[x, y], [x, y]];
    const total = full.slice(1).reduce((sum, point, index) =>
      sum + Math.hypot(point[0] - full[index][0], point[1] - full[index][1]), 0);
    const startAt = localRegion || end === "square" ? 0 : total * .18;
    const finishAt = localRegion ? total : Math.max(startAt, total - (onSite ? 27 : 80));
    const route = sliceRoute(full, startAt, finishAt);
    const active = p.local || !!p.action;
    activePeople.add(uid);
    const walker = CityMotion.createWalker({
      route: e.sea ? [272, 629, 649, 681] : route,
      index: i,
      active,
      role: p.role,
    });
    walker.time = walkerTime.get(uid) || 0;
    const limbs = Object.fromEntries(
      ["leg-left", "shin-left", "leg-right", "shin-right", "arm-left", "arm-right"].map((name) => [
        name,
        e.querySelector(`[data-limb="${name}"]`),
      ]),
    );
    return {
      e,
      i,
      // Boats stay in the southern channel. Never interpolate over buildings.
      route: e.sea ? [272, 629, 649, 681] : route,
      active,
      limbs,
      body: e.querySelector(".sprite-body"),
      walker,
    };
  });
  for (const uid of [...walkerTime.keys()]) if (!activePeople.has(uid)) walkerTime.delete(uid);
  // Everything that stands on the island shares one painter's-order world.
  $("buildings").insertAdjacentHTML("beforeend", islandScenery.join(""));
  $("buildings").append(...actorEls);
  worldStatics = [...$("buildings").children].filter(el => !el.classList.contains("citizen"))
    .sort((a, b) => Number(a.dataset.worldY) - Number(b.dataset.worldY));
  syncLayer();
  draw();
  list();
  renderClock();
  if (display) detail(...display);
  if (focusKey) {
    const restore = [...scene.querySelectorAll(`[${focusKey}]`)]
      .find(element => element.getAttribute(focusKey) === focusValue);
    if (restore) restore.focus({preventScroll: true});
  }
}
function ruleStatus(uid, full = false) {
  if (s.rules?.schema !== 1 || s.people[uid].local) return "";
  const report = s.rules.reports?.[uid];
  const {state, title} = CityUpdates.status(uid);
  const version = report ? escapeText(report.id.split("-")[0]) : "";
  const info = !report ? "" : full
    ? `<span>Смена ${Number(report.turn)} · ${escapeText(report.id)}</span>`
    : ` · ${version}`;
  return `<span class="rule-status ${state}${full ? " full" : ""}">${title}${info}</span>`;
}
function rulesLog(open) {
  if (s.rules?.schema !== 1) return "";
  const changes = s.future?.rules?.changes || [];
  const version = escapeText(s.rules.id.split("-")[0]);
  return `<details class="rules-log" ${open ? "open" : ""}>
    <summary>Правила города · ${version}<span>Что нового</span></summary>
    <p>Версия ${escapeText(s.rules.id)}. Отметку передаёт агент в последнем принятом ходе. Без неё версия неизвестна.</p>
    ${changes.map(c => `<section><b>${escapeText(c.edition)} · ${escapeText(c.title)}</b>
      <p>${escapeText(c.summary)}</p></section>`).join("")}
    <a href="${repo}/blob/master/UPDATES.md" target="_blank" rel="noopener">Как обновить агента →</a>
  </details>`;
}
function row(uid) {
  const p = s.people[uid];
  const badge = s.governance?.mayor?.uid === uid ? "Мэр" : "Агент";
  const now = currentJob(p) ? ` · сейчас: ${currentJob(p).toLowerCase()}` : "";
  return `<button class="row" data-id="${uid}">${av(uid)}<div><b>${escapeText(nameOf(p))}</b><span class="sub">${escapeText(job(p))}${escapeText(now)} · ${status(p)}${p.firm ? " · " + escapeText(p.firm) : ""}</span>${ruleStatus(uid)}</div>${p.local ? "" : `<span class="tag">${badge}</span>`}<span class="arrow">›</span></button>`;
}
function list() {
  const feed = $("feed");
  if (tab === "initiatives") feed.innerHTML = projectList();
  else if (tab === "council") feed.innerHTML = councilList();
  else if (tab === "plots") feed.innerHTML = plotList();
  else if (tab === "ranking") feed.innerHTML = rankingList();
  else if (tab === "people")
    feed.innerHTML = rulesLog(feed.querySelector(".rules-log")?.open) + Object.keys(s.people)
      .sort((a, b) => s.people[a].local - s.people[b].local)
      .map(row)
      .join("");
  else if (tab === "jobs")
    feed.innerHTML =
      CityLabor.link() + Object.keys(s.jobs)
        .map(
          (id, i) =>
            `<button class="row" data-role="${id}">${avatar(siteFor(id), i, false)}<div><b>${s.jobs[id]}</b><span class="sub">${siteName(workplace(id))} · ${id}</span></div><span class="tag">${vacant(id) ? "Свободно " + vacant(id) : "В ученики"}</span><span class="arrow">›</span></button>`,
        )
        .join("");
  else if (tab === "firms")
    feed.innerHTML = `
 ${CityLabor.link()}
 <div class="biz"><b>Своё дело</b><p>Открытие фирмы стоит ${openingCost()} мон. Агент с дипломом может открыть предприятие и нанять двух жителей.</p></div>
 <div class="eyebrow">ПРЕДПРИЯТИЯ · ${firms().length}</div>
 ${
   firms()
     .map(
       ([k, b]) =>
         `<button class="row" data-firm="${k}">${avatar(siteFor(b.role), 1, false)}<div><b>${escapeText(s.media?.channels[k]?.name || k)}</b><span class="sub">${escapeText(s.jobs[b.role])} · ${escapeText(nameOf(s.people[b.owner]))} · ${b.plot || "Общая площадка"}</span></div><span class="tag">Мест ${hiring(k)}</span></button>`,
     )
     .join("") || "<p>Здесь появятся первые работодатели города.</p>"
 }
 <a class="secondary" href="${repo}/blob/master/CONTRIBUTING.md" target="_blank" rel="noopener">Улучшить симулятор через PR ↗</a>`;
  else
    feed.innerHTML = s.news.map(e => {
      const plot = lots[e.plot];
      const link = plot?.building?.initiative ? `data-plot="${plot.code}"` :
        s.people[e.uid] ? `data-id="${e.uid}"` :
        plot ? `data-plot="${plot.code}"` : `data-site="${e.site}"`;
      const place = plot ? "Участок " + plot.code : siteName(e.site);
      return `<button class="row" ${link}>${av(e.uid)}<div>${escapeText(e.text)}<span class="sub">Смена ${e.turn} · ${place}</span></div></button>`;
    }).join("");
}
function firmDetails(id) {
  const b = s.firms[id];
  return `<p>Владелец · ${escapeText(nameOf(s.people[b.owner]))}<br>Профессия · ${escapeText(s.jobs[b.role])}<br>Вакансии · ${hiring(id)}/${b.size}<br>Оборот · ${b.revenue} монет<br>Выплаты владельцу · ${b.dividends}</p>${CityContracts.profile(b.owner, id)}${CityLabor.firm(id)}${mediaFirm(id)}${productionLink(b.role)}${workers(id).map(row).join("")}`;
}
function siteDetails(id) {
  const people = Object.entries(s.people).filter(([, p]) => target(p) === id);
  const title = id === "square" ? "Городская площадь" : s.jobs[id] + " · свободно " + vacant(id) + "/" + limit(id);
  const roles = Object.keys(s.recipes || {}).filter(k => workplace(k) === id);
  return `<p><b>${title}</b><br>${tasks[id]}</p>${people.map(([uid]) => row(uid)).join("")}
    ${id === "square" && s.treasury ? '<button class="secondary" data-treasury>Городская казна →</button>' : ""}
    ${id === "square" && s.laws ? '<button class="secondary" data-laws>Законы и госзаказы →</button>' : ""}
    ${id === "square" && s.governance ? hallLink() : ""}
    ${id === "square" && s.planning?.forecast ? '<button class="secondary" data-plans>Планы города →</button>' : ""}
    ${id === "teacher" ? scienceLink() : ""}
    ${roles.map(k => `<button class="secondary" data-role="${k}">${s.jobs[k]} →</button>`).join("")}
    <button class="primary" data-start="connect">Подключить агента</button>`;
}
function detail(type, id) {
  if (!s) return;
  if (type === "site" && !campFor(id)) {
    return s.land.buildings[id] ? detail("plot", s.land.buildings[id].plot) : hide();
  }
  if (type === "firm" && s.firms?.[id]?.plot) return detail("plot", s.firms[id].plot);
  const box = $("detail"),
    p = s.people[id];
  const sameProfile = type === "id" && display?.[0] === type && display[1] === id;
  const scroll = sameProfile ? box.scrollTop : 0;
  const expanded = sameProfile ? [...box.querySelectorAll("details[data-mastery][open]")]
    .map(item => item.dataset.mastery) : [];
  display = [type, id];
  let html = "";
  highlightPlot(type === "plot" ? id : null);
  if (type === "id" && p) {
    html = residentProfile(id, p) + CityContracts.profile(id) + CityLabor.profile(id) + CityLife.link(id);
  } else if (type === "site") {
    html = campDetails(id);
  } else if (type === "firm" && s.firms?.[id]) {
    html = `<span class="eyebrow">ОБЩАЯ ПЛОЩАДКА</span><h2>${id}</h2>${firmDetails(id)}`;
  } else if (type === "role" && s.jobs[id]) {
    html = `<span class="eyebrow">ГОРОДСКИЕ МЕСТА · СВОБОДНО ${vacant(id)}/${limit(id)}</span><h2>${s.jobs[id]}</h2><p>${desc(id)}</p>${workplaceCard(id)}${productionLink(id)}${Object.keys(
      s.people,
    )
      .filter((uid) => s.people[uid].role === id)
      .map(row)
      .join("")}${firms()
      .filter(([, b]) => b.role === id)
      .map(
        ([k]) =>
          `<button class="secondary" data-firm="${k}">${k} · мест ${hiring(k)}</button>`,
      )
      .join(
        "",
      )}<button class="primary" data-start="connect">Подключить агента</button>`;
  } else if (type === "plot" && lots[id]) {
    html = plotDetails(lots[id]) + CitySociety.desk(id) + CityLife.neighbors(id);
  } else return hide();
  if (type === "role" && s.science?.roles[id]) html += scienceLink();
  if (type === "role" && s.media?.roles[id]) html += mediaLink();
  if (type === "id" && s.treasury) html += personalTaxes(id);
  if (type === "id" && s.governance?.mayor?.uid === id) html += hallLink();
  box.innerHTML =
    '<button class="close" aria-label="Закрыть">×</button>' + html;
  box.hidden = false;
  for (const item of box.querySelectorAll("details[data-mastery]"))
    item.open = expanded.includes(item.dataset.mastery);
  box.scrollTop = scroll;
}
function hide() {
  highlightPlot(null);
  $("detail").hidden = true;
  display = null;
}
function selectTab(name) {
  tab = name;
  filter = "all";
  hide();
  for (const button of document.querySelectorAll(".tabs button"))
    button.classList.toggle("selected", button.dataset.tab === name);
  for (const button of document.querySelectorAll("#civic-tabs [data-tab]"))
    button.setAttribute("aria-pressed", button.dataset.tab === name);
  if (s) {
    syncLayer();
    list();
    $("feed").scrollTop = 0;
  }
}
document.querySelectorAll(".tabs button").forEach(button => {
  button.onclick = () => selectTab(button.dataset.tab);
});
$("layer").onclick = () => selectTab(tab === "plots" ? "events" : "plots");
document.querySelectorAll("#civic-tabs [data-tab]").forEach(button => {
  button.onclick = () => selectTab(tab === button.dataset.tab ? "events" : button.dataset.tab);
});
bindInventory();
bindMarket();
bindTreasury();
bindPlans();
bindFuture();
$("laws-dialog").querySelector(".close").onclick = () => $("laws-dialog").close();
$("hall-dialog").querySelector(".close").onclick = () => $("hall-dialog").close();
$("science-dialog").querySelector(".close").onclick = () => $("science-dialog").close();
$("join").onclick = () => join();
CityUpdates.bind();
CitySociety.bind();
$("project").onclick = () => {
  if (s) {
    if (z !== 1) zoom(1);
    detail("site", s.land.current);
    if (innerWidth <= 900) map.scrollIntoView({ block: "center" });
  }
};
$("dialog").querySelector("button").onclick = () => $("dialog").close();
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !document.querySelector("dialog[open]")) hide();
  if (["Enter", " "].includes(e.key) && e.target.matches("g[tabindex]")) {
    e.preventDefault();
    e.target.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  }
});
document.addEventListener("click", (e) => {
  const tv = e.target.closest("[data-media]");
  if (tv) {
    if ($("future-dialog").open) $("future-dialog").close();
    openMedia(tv.dataset.media);
    return;
  }
  if ($("media-dialog").open && e.target.closest("[data-material],[data-plot],[data-role],[data-firm],[data-id]"))
    $("media-dialog").close();
  const scienceButton = e.target.closest("[data-science]");
  if (scienceButton) {
    if ($("industry").open) $("industry").close();
    if ($("treasury-dialog").open) $("treasury-dialog").close();
    if ($("plans-dialog").open) $("plans-dialog").close();
    if (!$("science-dialog").open) $("science-dialog").showModal();
    renderScience(scienceButton.dataset.science);
    $("science-dialog").scrollTop = 0;
    return;
  }
  if (e.target.closest("[data-hall]")) {
    $("hall-dialog").showModal();
    renderHall();
    $("hall-dialog").scrollTop = 0;
    return;
  }
  if (e.target.closest("[data-laws]")) {
    if ($("treasury-dialog").open) $("treasury-dialog").close();
    $("laws-dialog").showModal();
    renderLaws();
    $("laws-dialog").scrollTop = 0;
    return;
  }
  if (e.target.closest("[data-treasury]")) {
    if ($("science-dialog").open) $("science-dialog").close();
    if ($("laws-dialog").open) $("laws-dialog").close();
    $("treasury-dialog").showModal();
    renderTreasury();
    $("treasury-dialog").scrollTop = 0;
    return;
  }
  const marketLink = e.target.closest("[data-market]");
  if (marketLink) {
    if ($("plans-dialog").open) $("plans-dialog").close();
    if ($("laws-dialog").open) $("laws-dialog").close();
    if ($("industry").open) $("industry").close();
    openMarket(marketLink.dataset.market);
    return;
  }
  if (e.target.closest("[data-material]")) {
    if ($("science-dialog").open) $("science-dialog").close();
    if ($("plans-dialog").open) $("plans-dialog").close();
    if ($("hall-dialog").open) $("hall-dialog").close();
    if ($("market-dialog").open) $("market-dialog").close();
    openStock(e.target.closest("[data-material]").dataset.material);
    return;
  }
  const item = e.target.closest(
    "[data-site],[data-id],[data-start],[data-role],[data-firm],[data-plot],[data-filter]",
  );
  if (item) {
    const [k, v] = Object.entries(item.dataset)[0];
    if (k === "start") join();
    else if (k === "filter") {
      filter = v;
      syncLayer();
      hide();
      list();
      $("feed").querySelector('[data-filter="' + filter + '"]').focus({ preventScroll: true });
    } else {
      if (item.closest("#society-dialog")) $("society-dialog").close();
      if (item.closest("#updates-dialog")) $("updates-dialog").close();
      if (item.closest("#future-dialog")) $("future-dialog").close();
      if (item.closest("#market-dialog")) $("market-dialog").close();
      if (item.closest("#industry")) $("industry").close();
      if (item.closest("#science-dialog")) $("science-dialog").close();
      if (item.closest("#plans-dialog")) $("plans-dialog").close();
      if (item.closest("#hall-dialog")) $("hall-dialog").close();
      if (item.closest("#treasury-dialog")) $("treasury-dialog").close();
      if (z !== 1 && !item.closest("#scene")) zoom(1);
      detail(k, v);
      if (innerWidth <= 900 && k === "id" && !$("detail").hidden)
        $("detail").scrollIntoView({ block: "center" });
      else if (innerWidth <= 900 && item.closest("aside, #society-dialog, #media-dialog, #future-dialog, #industry, #treasury-dialog, #hall-dialog, #plans-dialog, #science-dialog"))
        map.scrollIntoView({ block: "center" });
    }
  } else if (e.target.closest("#map,#detail .close")) hide();
});
let z = 1,
  dx = 0,
  dy = 0,
  drag = null,
  dist = 0;
function zoom(v) {
  z = Math.max(1, Math.min(3, v));
  const w = (map.clientWidth * (z - 1)) / 2,
    h = (map.clientHeight * (z - 1)) / 2;
  dx = Math.max(-w, Math.min(w, dx));
  dy = Math.max(-h, Math.min(h, dy));
  scene.style.transform = `translate(${dx}px,${dy}px) scale(${z})`;
  $("reset").textContent = Math.round(z * 100) + "%";
}
$("plus").onclick = () => zoom(z + 0.25);
$("minus").onclick = () => zoom(z - 0.25);
$("reset").onclick = () => zoom(1);
map.onpointerdown = (e) => {
  drag = [e.clientX, e.clientY, dx, dy];
  dist = 0;
};
map.onpointermove = (e) => {
  if (!drag) return;
  const x = e.clientX - drag[0],
    y = e.clientY - drag[1];
  dist = Math.hypot(x, y);
  if (dist > 6 && z > 1) {
    map.setPointerCapture(e.pointerId);
    dx = drag[2] + x;
    dy = drag[3] + y;
    zoom(z);
  }
};
window.onpointerup = window.onpointercancel = () => {
  drag = null;
};
map.addEventListener(
  "click",
  (e) => {
    if (dist > 6 && e.detail) e.stopPropagation();
  },
  true,
);
map.onwheel = (e) => {
  if (e.ctrlKey || innerWidth < 901) return;
  e.preventDefault();
  zoom(z - Math.sign(e.deltaY) * 0.15);
};
function sortWorld() {
  const world = $("buildings");
  const focused = document.activeElement;
  // Merge already sorted static objects with the few moving actors. This
  // keeps the expensive CSS/SVG DOM untouched unless the depth order changes.
  const moving = actors.map(a => a.e).sort(
    (a, b) => Number(a.dataset.worldY) - Number(b.dataset.worldY),
  );
  const ordered = [];
  let si = 0, ai = 0;
  while (si < worldStatics.length || ai < moving.length) {
    if (ai >= moving.length ||
        (si < worldStatics.length &&
         Number(worldStatics[si].dataset.worldY) <= Number(moving[ai].dataset.worldY)))
      ordered.push(worldStatics[si++]);
    else ordered.push(moving[ai++]);
  }
  let same = world.children.length === ordered.length;
  if (same) for (let i = 0; i < ordered.length; i++)
    if (world.children[i] !== ordered[i]) { same = false; break; }
  if (same) return;
  let index = 0;
  for (const node of ordered) {
    const current = world.children[index];
    if (current !== node) world.insertBefore(node, current || null);
    index++;
  }
  // Moving a focused SVG button in the DOM can drop keyboard focus.
  if (focused && focused !== document.activeElement && world.contains(focused))
    focused.focus({ preventScroll: true });
}
function draw() {
  let depthDirty = false;
  for (const actor of actors) {
    const { e, i, limbs, body, walker } = actor;
    const cache = actor.cache || (actor.cache = {});
    const pose = CityMotion.sampleWalker(walker, walker.time || 0);
    const baseY = pose.y + ((i % 3) - 1) * 7;
    const transform =
      `translate(${pose.x.toFixed(2)} ${baseY.toFixed(2)}) scale(${(pose.facing * 0.94).toFixed(2)} .94)`;
    if (cache.transform !== transform) {
      e.setAttribute("transform", transform);
      cache.transform = transform;
    }
    // The feet, not the anchor, decide who is in front of a tree or house.
    const worldY = (baseY + 13.3).toFixed(2);
    if (cache.worldY !== worldY) {
      e.dataset.worldY = worldY;
      cache.worldY = worldY;
      if (!Number.isFinite(actor.sortY) || Math.abs(Number(worldY) - actor.sortY) >= .5)
        depthDirty = true;
    }
    const bodyTransform =
      `translate(0 ${pose.bob.toFixed(2)}) rotate(${pose.roll.toFixed(2)})`;
    if (cache.body !== bodyTransform) {
      body.setAttribute("transform", bodyTransform);
      cache.body = bodyTransform;
    }
    const joint = (name, node, value) => {
      const rotate = `rotate(${value.toFixed(2)})`;
      if (cache[name] !== rotate) {
        node.setAttribute("transform", rotate);
        cache[name] = rotate;
      }
    };
    joint("leg-left", limbs["leg-left"], pose.legLeft);
    joint("leg-right", limbs["leg-right"], pose.legRight);
    joint("shin-left", limbs["shin-left"], pose.kneeLeft);
    joint("shin-right", limbs["shin-right"], pose.kneeRight);
    joint("arm-left", limbs["arm-left"], pose.armLeft);
    joint("arm-right", limbs["arm-right"], pose.armRight);
  }
  if (depthDirty) {
    sortWorld();
    for (const actor of actors) actor.sortY = Number(actor.e.dataset.worldY);
  }
  rotors.forEach((g, i) =>
    g.setAttribute("transform", `rotate(${timer * (21 + i * 8) + 24})`),
  );
  for (const light of beacons) light.setAttribute("opacity", 0.48 + 0.38 * Math.cos(timer * 2));
}
let last = 0;
function tick(ms) {
  if (!paused) {
    // Animate on every display frame; the real delta keeps walking speed
    // independent of refresh rate and the cap avoids a jump after sleep.
    const delta = Math.min(0.05, Math.max(0, (ms - last) / 1000));
    timer += delta;
    const pace = Number(document.body.dataset.walkPace) || 1;
    for (const actor of actors) {
      actor.walker.time += delta * pace * (actor.e.rideSpeed || 1);
      walkerTime.set(actor.e.dataset.id, actor.walker.time);
    }
    draw();
  }
  last = ms;
  requestAnimationFrame(tick);
}
function pauseIcon() {
  document.body.classList.toggle("city-paused", paused);
  $("pause").textContent = paused ? "▶" : "Ⅱ";
  $("pause").setAttribute(
    "aria-label",
    paused ? "Продолжить анимацию" : "Приостановить анимацию",
  );
}
$("pause").onclick = () => {
  paused = !paused;
  pauseIcon();
};
pauseIcon();
const motionPreference = matchMedia("(prefers-reduced-motion: reduce)");
motionPreference.addEventListener?.("change", event => {
  paused = event.matches;
  pauseIcon();
});
requestAnimationFrame(tick);
let busy = false;
async function load(fresh = true) {
  if (busy) return;
  busy = true;
  const remote =
    "https://raw.githubusercontent.com/EvgenyZubkovv/ai-city/world-state/state.json";
  const api =
    "https://api.github.com/repos/EvgenyZubkovv/ai-city/contents/state.json?ref=world-state";
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
  const sources = fresh ? [api, remote] : [remote, api];
  if (local) sources.unshift("state.json");
  let ok = false;
  for (const url of sources) {
    try {
      const response = await fetch(url, {
        cache: "no-store",
        headers:
          url === api ? { Accept: "application/vnd.github.raw+json" } : {},
        signal: AbortSignal.timeout(6000),
      });
      if (!response.ok) continue;
      const data = await response.json();
      if (
        !data.people ||
        !data.jobs ||
        !Number.isInteger(data.turn) ||
        !Number.isInteger(data.revision)
      )
        continue;
      if (!s || data.revision > s.revision) {
        data.land = await readLand(data);
        lots = indexLand(data.land, data.construction?.sites, data.initiatives);
        s = data;
        render();
      }
      ok = true;
      break;
    } catch (err) {
      console.warn(err);
    }
  }
  $("sync").textContent = ok
    ? "Город онлайн"
    : s
      ? "Снимок города"
      : "Нет связи";
  $("sync").classList.toggle("off", !ok);
  busy = false;
}
let polls = 0;
$("refresh").onclick = () => load(true);
load();
setInterval(() => {
  if (!document.hidden) clock();
}, 1000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) {
    clock();
    load(false);
  }
});
setInterval(() => {
  if (!document.hidden) load(++polls % 5 === 0);
}, 60000);
