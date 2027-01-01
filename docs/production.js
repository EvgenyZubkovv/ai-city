const titles = { food: "Еда", wood: "Древесина", energy: "Энергия" };
const symbols = {
  music: E(12,12,11,11,"#514575") + E(12,12,6,6,"#e97481") + E(12,12,2,2,"#fff1d3") + L("M5 10Q6 6 10 5","#d4cafe",1.6),
  instruments: E(7,16,6,6,"#da8544") + E(11,12,5,5,"#f4ae56") + L("M10 14L20 3","#91573d",3.4) + E(8,15,2.4,2.4,ink),
  ore: P("M1 16L5 7 12 3 19 6 23 16 15 21 5 20Z","#91553e") + P("M5 7L12 3 19 6 12 12 1 16Z","#e0925e") + P("M12 12L19 6 23 16 15 21Z","#b96942") + L("M8 16l2-1M15 10l2-2","#ffcd79",2),
  quartz: P("M1 9L6 5 10 10 14 2 19 6 18 12 22 9 21 17 12 22 5 19Z","#8173bf") + P("M14 2L15 9 12 22 8 9Z","#c0aff8") + P("M1 9L6 10 12 22 5 19Z","#ae9be3") + P("M14 2L19 6 15 9Z","#e8e1ff"),
  metal: P("M1 13L12 6 20 7 23 14 12 21 1 19Z","#536b83") + P("M1 13L12 6 20 7 10 14Z","#bdcfdd") + P("M1 13L10 14 12 21 1 19Z","#8eaabd") + L("M6 12l8-5","#f4ffff",1.5),
  silicon: E(12,13,10,9,"#335b80") + E(12,11,10,9,"#56b2ce") + P("M4 16L15 3Q24 6 21 15L13 20Z","#6b84c7") + L("M3 9h18M4 14h16M8 4v14M15 3v16","#d0f9fc",1),
  tools: L("M5 20L16 8","#ac642f",4) + L("M10 4l10 8M18 10l3-3","#456878",5) + L("M4 5l15 15","#e0982c",4) + L("M2 8l5-5","#5b7581",4),
  chips: many(4, i => `<g transform="rotate(${i * 90} 12 12)">${L("M7 2v3M12 2v3M17 2v3","#c68e2e",2)}</g>`) + R(4,4,16,16,"#127765",3) + R(8,8,8,8,"#183f4e",1) + E(6.5,6.5,1,1,"#e4f8d3"),
  food:
    P("M12 9C-1 0-2 17 7 22L12 21 17 22C26 13 23 2 12 9", "#ee5841") +
    P("M12 7Q11 0 20 1Q18 7 12 7", "#479d52") +
    L("M9 3l3 5", wood) +
    E(7, 12, 2, 3, "#ffab6d"),
  wood:
    L("M4 13L15 5M8 18L20 10", wood, 7) +
    E(4, 13, 3, 3, "#efb267") +
    E(8, 18, 3, 3, "#ffd47d"),
  energy: P(
    "M13 1L3 14H10L8 23 22 8H14L18 1Z",
    "#ffbd22",
    'stroke="#d58c1a" stroke-width="1.2"',
  ),
};
const basicSources = {food: ["farmer", "fisher"], wood: ["forester"], energy: ["engineer"]};
let selectedMaterial;

function flows(recipe) {
  return recipe.inputs ? recipe : {
    inputs: { [recipe.input]: 1 },
    outputs: { [recipe.output]: recipe.amount },
  };
}

function resourceName(key) {
  return escapeText(s.resources?.[key] || titles[key] || key);
}

function resourceIcon(key) {
  const symbol = Object.hasOwn(symbols, key) ? symbols[key] :
    P("M2 7L12 2 22 7V17L12 22 2 17Z", "#599977") + L("M2 7L12 12 22 7M12 12V22", "#def2e3", 2);
  return `<svg aria-hidden="true" viewBox="0 0 24 24">${symbol}</svg>`;
}

function batch(items) {
  return Object.entries(items).map(([k, n]) => `${resourceName(k)} × ${n}`).join(" + ");
}

function productionLink(role) {
  const recipe = s.recipes?.[role];
  if (!recipe) return "";
  const key = Object.keys(flows(recipe).outputs)[0];
  return `<button class="secondary" data-material="${escapeText(key)}">Цепочка производства →</button>`;
}

function renderStock() {
  // Keep the HUD compact even when professions add dozens of products.
  $("stock").innerHTML = Object.keys(titles).map(k =>
    `<button class="resource" data-material="${k}" aria-label="${resourceName(k)} ${s.stock[k]}" title="${resourceName(k)}">${resourceIcon(k)}${s.stock[k]}</button>`
  ).join("");
  $("warehouse").disabled = false;
  if ($("industry").open) renderInventory();
}

// Group by the first stage in which the inputs can exist. A second recipe
// returning a material to an earlier stage must never recurse forever.
function pipeline() {
  const depth = new Map(Object.keys(titles).map(k => [k, 0]));
  const recipes = Object.entries(s.recipes || {}).map(([role, r]) => ({ role, ...flows(r) }));
  let pending = recipes;
  for (let step = 1; pending.length; step++) {
    const ready = pending.filter(r => Object.keys(r.inputs).every(k => depth.has(k)));
    if (!ready.length) break;
    for (const r of ready) {
      r.step = step;
      for (const k of Object.keys(r.outputs)) if (!depth.has(k)) depth.set(k, step);
    }
    pending = pending.filter(r => !r.step);
  }
  const materials = Object.keys(s.stock).sort((a, b) => (depth.get(a) ?? Infinity) - (depth.get(b) ?? Infinity));
  return { materials, recipes };
}

function upstream(recipes, key) {
  const needed = new Set([key]);
  const stages = new Map();
  for (const product of needed) {
    for (const r of recipes) {
      if (!Object.hasOwn(r.outputs, product) || !r.step) continue;
      if (!stages.has(r.step)) stages.set(r.step, new Set());
      stages.get(r.step).add(r);
      for (const k of Object.keys(r.inputs)) if (!Object.hasOwn(titles, k)) needed.add(k);
    }
  }
  return [...stages].sort(([a], [b]) => a - b);
}

function goods(items, input, held = {}) {
  return Object.entries(items).map(([k, n]) => {
    const short = input && s.stock[k] + (held[k] || 0) < n;
    return `<button class="good${short ? " short" : ""}" data-material="${escapeText(k)}"
      title="${resourceName(k)} · в наличии ${s.stock[k]}${held[k] ? ` · в резерве ${Number(held[k])}` : ""}">${resourceIcon(k)}${resourceName(k)} ×${n}</button>`;
  }).join('<span>+</span>');
}

function recipeCard({role, inputs, outputs}, last) {
  const count = Math.min(...Object.entries(inputs).map(([k, n]) => Math.floor(s.stock[k] / n)));
  const stats = last?.production?.[role];
  const runs = stats ? `<div class="run-stats">Смена ${last.turn} · партий ${stats.completed}${stats.completed
    ? " · выпуск " + batch(stats.made) : ""}${stats.blocked
    ? ` · простоев ${stats.blocked} · не хватило ${batch(stats.missing)}` : ""}</div>` : "";
  return `<div class="recipe">
    <div class="recipe-top"><button data-role="${escapeText(role)}">${escapeText(s.jobs[role])} →</button>
      <span class="${count ? "enough" : "short"}">${count ? "Партий из запасов · " + count : "Не хватает сырья"}</span></div>
    <div class="formula">${goods(inputs, true)}<span class="to">→</span>${goods(outputs, false)}</div>${runs}</div>`;
}

function consumption(key, recipes, last) {
  const use = {
    food: "Каждому активному жителю нужна одна порция еды за смену.",
    wood: "На 3 очка строительства уходит 3 древесины или 2 с инструментами.",
    energy: "После мастерских город расходует 1 единицу энергии на четверых. На стройку нужно ещё 3 или 2 с микрочипами.",
    tools: "С комплектом инструментов штатный строитель тратит 2 единицы древесины вместо 3.",
    chips: "С микрочипом штатный строитель тратит 2 единицы энергии вместо 3. На выпуск самих чипов тоже нужна энергия.",
  }[key];
  const rows = recipes.filter(r => Object.hasOwn(r.inputs, key)).map(r =>
    `<button data-role="${escapeText(r.role)}">${escapeText(s.jobs[r.role])} · ${r.inputs[key]} за партию →</button>`);
  for (const [code, p] of Object.entries(s.initiatives || {})) {
    if (p.completed && p.service) {
      const spent = (p.service.inputs || p.service.exports)[key];
      const use = p.service.kind === "trade" ? "вывоз" : "расход";
      if (spent) rows.push(`<button data-plot="${escapeText(code)}">${escapeText(p.name)} · ${use} ${spent} →</button>`);
      const n = last?.services?.[code]?.used[key];
      if (n) rows.push(`<p>Смена ${last.turn} · ${escapeText(code)} · ${resourceName(key)} −${n}</p>`);
    }
    if (p.completed || awaitingDecision(p)) continue;
    const remaining = p.stages.slice(Math.ceil(p.progress / p.work));
    const needed = remaining.reduce((n, stage) => n + (stage.cost[key] || 0), 0);
    if (needed) rows.push(`<button data-plot="${escapeText(code)}">${escapeText(p.name)} · ещё ${needed} →</button>`);
  }
  for (const [id, idea] of Object.entries(s.future?.ideas || {})) {
    const n = idea.goal?.cost?.[key];
    if (idea.state === "active" && n && !idea.goal.progress)
      rows.push(`<p>${escapeText(id)} · ${escapeText(idea.goal.name)} · для освоения нужно ${n}</p>`);
  }
  const expansion = Object.values(last?.future?.works || {}).reduce((n, r) => n + (r.spent[key] || 0), 0);
  if (expansion) rows.push(`<p>Освоение территорий за смену ${last.turn} · ${expansion}</p>`);
  const projectUse = Object.values(last?.construction || {}).reduce((n, b) => n + (b.spent?.[key] || 0), 0);
  if (projectUse) rows.push(`<p>Расход на проекты жителей за смену ${last.turn} · ${projectUse}</p>`);
  if (!rows.length && !use) return "<p>Пока нет потребителей.</p>";
  const spent = Object.values(last?.production || {}).reduce((n, r) => n + (r.used[key] || 0), 0);
  const equipment = last?.equipment?.[key];
  return `<div class="uses">${rows.join("")}${use ? `<p>${use}</p>` : ""}
    ${spent ? `<p>Расход в мастерских за смену ${last.turn} · ${spent}</p>` : ""}
    ${equipment ? `<p>Расход на стройке за смену ${last.turn} · ${equipment}</p>` : ""}</div>`;
}

function renderInventory() {
  const {materials, recipes} = pipeline();
  const last = s.history?.at(-1);
  const key = selectedMaterial;
  const steps = upstream(recipes, key);
  const delta = k => {
    const diff = last?.change?.[k];
    return diff == null ? "—" : (diff > 0 ? "+" : "") + diff;
  };
  $("stock-turn").textContent = "Смена " + s.turn;
  $("inventory").innerHTML = `<div class="stock-head"><span>Ресурс</span><span>Запас</span><span>Δ</span></div>` +
    materials.map(k => `<button data-material="${escapeText(k)}" aria-pressed="${key === k}">
      ${resourceIcon(k)}<span>${resourceName(k)}</span><b>${s.stock[k]}</b><small>${delta(k)}</small></button>`).join("") +
    '<p>Δ — изменение за прошлую смену</p>';
  const tech = Object.entries(s.science?.tree || {}).find(([, node]) => node.resource === key);
  const sources = (basicSources[key] || []).map(role =>
    `<button data-role="${role}">${escapeText(s.jobs[role])} →</button>`).join("");
  $("chain").innerHTML = `<div class="selected-good">${resourceIcon(key)}
    <div><h3>${resourceName(key)}</h3><span>Запас · ${s.stock[key]} &nbsp; За смену · ${delta(key)}</span></div></div>
    ${stockForecast(key)}
    ${tech ? `<button class="secondary" data-science="${escapeText(tech[0])}">
      ${escapeText(s.science.fields[tech[0]].name)} · ${tech[1].level ? `до бонуса ${tech[1].threshold - tech[1].progress} очк.` : "условия бонуса"} →</button>` : ""}
    ${s.market ? `<button class="secondary" data-market="${escapeText(key)}">Заказы на поставку →</button>` : ""}
    ${sources ? `<h4>Добыча и сбор</h4><div class="uses">${sources}</div>` : ""}
    ${steps.map(([n, rows]) => `<section class="stage"><h4>Этап ${n}</h4>
        ${[...rows].map(r => recipeCard(r, last)).join("")}</section>`).join("")}
    ${facilityLinks(key, last)}
    <h4>Куда расходуется</h4>${consumption(key, recipes, last)}
    <p class="supply-note">Запас сырья общий. Число партий рассчитано для каждой мастерской отдельно. Новую продукцию другие мастерские получат со следующей смены.</p>`;
}

function openStock(key) {
  const panel = $("industry");
  selectedMaterial = key || selectedMaterial || (Object.hasOwn(s.stock, "chips") ? "chips" : "food");
  renderInventory();
  if (!panel.open) panel.showModal();
  $("chain").scrollTop = 0;
  panel.scrollTop = 0;
  const button = $("inventory").querySelector('[aria-pressed="true"]');
  button.focus({preventScroll: true});
  button.scrollIntoView({block: "nearest"});
}

function bindInventory() {
  $("warehouse").onclick = () => openStock();
  $("industry").querySelector(".close").onclick = () => $("industry").close();
}
