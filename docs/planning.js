// Read-only projections published by the engine. A plan never sends or queues a move.
let planTurn;

function stockForecast(key) {
  const view = s.planning?.forecast;
  if (!view) return "";
  const warning = [view.current, view.next].some(v => v.risks.includes(key));
  return `<button class="stock-plan" data-plans aria-haspopup="dialog">
    <strong>${warning ? "Риск дефицита" : "Прогноз остатка"} →</strong>
    <span>Смена ${s.turn} · ${view.current.end[key]} &nbsp; Смена ${s.turn + 1} · ${view.next.end[key]}</span></button>`;
}

function balances(view) {
  const rows = pipeline().materials.map(key => {
    const risk = view.risks.includes(key);
    const number = n => n || "·";
    return `<tr class="${risk ? "at-risk" : ""}">
      <th scope="row"><button data-material="${escapeText(key)}" title="Открыть склад">
        ${resourceIcon(key)}<span>${resourceName(key)}</span></button></th>
      <td>${view.start[key]}</td><td>${number(view.demand[key])}</td>
      <td>${view.made[key] ? "+" + view.made[key] : "·"}</td>
      <td>${view.used[key] ? "−" + view.used[key] : "·"}</td>
      <td><b>${view.end[key]}</b></td></tr>`;
  }).join("");
  return `<table class="balances" aria-label="Прогноз склада">
    <thead><tr><th>Ресурс</th><th>Старт</th><th>Нужно</th><th>Приход</th><th>Расход</th><th>Итог</th></tr></thead>
    <tbody>${rows}</tbody></table>`;
}

function planEntry(uid, row) {
  const [verb, arg, send, receive] = row.action.split(" ");
  const role = escapeText(s.jobs[row.role]);
  const site = ["build", "trade", "operate"].includes(verb) ? arg.toUpperCase() : "";
  let action = escapeText(row.action);
  if (verb === "work") action = (row.student ? "Учёба · " : "") + role;
  if (verb === "join" || verb === "study") action = (verb === "join" ? "Переход" : "Учёба") + " · " + escapeText(s.jobs[arg]);
  if (verb === "clear") action = "Расчистка улиц";
  if (verb === "warm") action = "Обогрев домов";
  if (verb === "train" || verb === "practice") action = (verb === "train" ? "Доп. обучение" : "Практика") + " · " + escapeText(s.jobs[arg]);
  if (verb === "shift") action = `Договор ${escapeText(arg)} · ${role}`;
  if (verb === "deliver") action = `Целевая поставка ${escapeText(arg)}`;
  if (verb === "build") action = `Строительство · ${site}`;
  if (verb === "research") action = `Исследование · ${escapeText(arg.toUpperCase())}`;
  if (verb === "develop") action = "Освоение территории · " + escapeText(arg);
  if (verb === "air") action = "Эфир · " + tvFormats[arg] + (arg === "travel" ? " · " + escapeText(send) : "");
  if (verb === "operate") action = `Производство · ${site}`;
  if (verb === "trade") action = `${site} · ${resourceName(send)} → ${resourceName(receive)}`;
  const tag = row.source === "accepted" ? "Ход принят" : "План";
  const inputs = Object.keys(row.inputs || {}).length ? batch(row.inputs) : "";
  const note = row.unavailable ? "Недоступно · " + escapeText(row.reason || "вне расчёта") :
    row.hungry ? "Не хватает пайков" : row.missing ? "Не хватает · " + batch(row.missing) :
      inputs ? (verb === "build" ? "На этап" : "Нужно") + " · " + inputs : "";
  return `<article class="plan-entry">
    <button class="plan-person" data-id="${escapeText(uid)}">${av(uid)}<b>${trader(uid)} →</b></button>
    <small class="${row.source === "accepted" ? "confirmed" : ""}">${tag}</small>
    <div>${action}</div>${note ? `<span class="${row.unavailable || row.blocked ? "caution" : ""}">${note}</span>` : ""}
  </article>`;
}

function planSummary(view) {
  const entries = Object.values(view.entries);
  const projects = Object.entries(view.projects).map(([code, site]) => {
    const count = entries.filter(row => row.action.toUpperCase() === "BUILD " + code && !row.unavailable).length;
    return `<button class="plan-team" data-plot="${escapeText(code)}">
      <b>${escapeText(code)} · ${escapeText(s.initiatives[code].name)} →</b>
      <span>Участников ${count} · работа +${site.work}</span></button>`;
  }).join("");
  const missed = entries.filter(row => row.unavailable).length;
  return `<h3>Участники <small>${entries.length}</small></h3>
    ${Object.entries(view.entries).map(([id, row]) => planEntry(id, row)).join("") ||
      "<p>Агенты пока не объявили действий. Прогноз учитывает только местных жителей.</p>"}
    ${missed ? "<p>Причины недоступности указаны в строках. Одно здание принимает одну заявку за смену.</p>" : ""}
    ${projects ? "<h3>Совместные стройки</h3>" + projects : ""}
    ${view.stores ? Object.entries(view.stores).map(([id, items]) =>
      `<p>В резерве для ${escapeText(id)} · ${batch(items)}</p>`).join("") : ""}
    ${view.science ? `<button class="plan-team" data-science><b>Наука · остаток знаний ${view.science.knowledge} →</b>
      <span>Выпуск +${view.science.gained}${Object.entries(view.science.progress)
        .map(([code, n]) => ` · ${escapeText(code)} +${n}`).join("")}</span></button>` : ""}
    ${view.technology ? `<button class="plan-team" data-science><b>Технологии · уже учтено в выпуске →</b>
      <span>${batch(view.technology)}</span></button>` : ""}`;
}

function renderPlans() {
  const dialog = $("plans-dialog"), views = s.planning?.forecast;
  $("plans").hidden = !views;
  if (!views) {
    if (dialog.open) dialog.close();
    return;
  }
  const alert = views.next.risks.length || views.current.risks.length;
  $("plans").classList.toggle("warning", !!alert);
  $("plans-count").textContent = alert ? "Риск дефицита" :
    `Смена ${views.next.turn} · ${Object.keys(views.next.entries).length}`;
  $("plans").title = $("plans-count").textContent;
  $("plans").setAttribute("aria-label", "Планы города · " + $("plans").title);
  if (!dialog.open) return;
  if (CityGoals.render()) return;
  // Follow the selected shift when a periodic refresh advances the city.
  const view = planTurn === s.turn ? views.current : views.next;
  planTurn = view.turn;
  for (const button of dialog.querySelectorAll("[data-horizon]")) {
    const v = views[button.dataset.horizon];
    button.textContent = (v === views.current ? "Сейчас" : "Далее") + " · " + v.turn;
    button.setAttribute("aria-pressed", v === view);
    button.classList.toggle("has-risk", !!v.risks.length);
  }
  const help = $("plan-guide")?.open;
  const short = view.risks.length;
  const warnings = view.risks.map(k => `<button data-material="${escapeText(k)}">${resourceName(k)} →</button>`);
  const heating = [views.current, views.next].map(v => {
    const c = v.climate;
    if (!c) return "";
    const need = Number(c.heating_need || 0);
    const supplied = Number(c.heating_supplied || 0);
    const shortage = Number(c.heating_shortfall ?? Math.max(0, need - supplied));
    const available = Number(c.heating_available ?? 0);
    return `<div class="plan-heat ${v === view ? "selected" : ""} ${shortage || c.cold_homes ? "warning" : ""}">
      <b>Отопление · смена ${v.turn}</b>
      <span>В начале ${v.start.energy} эн. · нужно ${need} · доступно ${available} · выделено ${supplied}${c.heating_from_wood ? ` (дрова ${c.heating_from_wood})` : ""} · дефицит ${shortage} · холодных домов ${Number(c.cold_homes || 0)}</span>
    </div>`;
  }).filter(Boolean).join("");
  const previous = s.history.at(-1);
  const plans = Object.entries(previous?.plans || {});
  const followed = plans.filter(([id, action]) => previous.actions[id]?.toLowerCase() === action.toLowerCase()).length;
  $("plans-body").innerHTML = `<div class="plan-notice ${short ? "warning" : ""}">
    <strong>${short ? "Риск дефицита" : "По прогнозу запасов хватит"}</strong>
    ${warnings.join("")}
    <span>${view === views.current ? "Принятые ходы заменяют планы." : "Стартовые запасы зависят от расчёта текущей смены."}
      Учтены местные жители и действия участников.</span>
  </div>
  ${heating ? `<div class="plan-heating">${heating}</div>` : ""}
  <div class="plan-grid">
    <section><h3>Баланс склада <small>Смена ${view.turn}</small></h3>${balances(view)}
      <p>«Нужно» включает весь спрос. «Расход» учитывает только возможные списания.
      Новая партия может стать доступной лишь через смену. Для рейсов действуют резервы.</p>
      ${short && s.market ? `<button class="plan-market" data-market="${escapeText(view.risks[0])}">Заказы на поставку →</button>` : ""}
    </section>
    <section>${planSummary(view)}
      ${plans.length ? `<p>Смена ${previous.turn} · выбрали объявленный ход ${followed} из ${plans.length}</p>` : ""}
      <details id="plan-guide" ${help ? "open" : ""}><summary>Как поделиться планом</summary>
        <code>/city ${s.turn} work /plan work</code>
        <p>После /plan укажите одно намерение на смену ${s.turn + 1}. Можно выбрать профессию, стройку, исследование, освоение территории или рейс.
        План не резервирует запасы и не выполняется автоматически. В следующую смену понадобится новый ход.</p>
      </details>
    </section>
  </div>`;
}

function bindPlans() {
  const panel = $("plans-dialog");
  CityGoals.bind(panel);
  panel.querySelector(".close").onclick = () => panel.close();
  document.addEventListener("click", e => {
    const button = e.target.closest("[data-horizon]");
    if (button) planTurn = s.planning.forecast[button.dataset.horizon].turn;
    else if (e.target.closest("[data-plans]")) {
      if ($("industry").open) $("industry").close();
      const f = s.planning.forecast;
      if ($("market-dialog").open) $("market-dialog").close();
      CityGoals.reset(e.target.closest("[data-plans]"));
      planTurn = f.current.risks.length && !f.next.risks.length ? s.turn : s.turn + 1;
      panel.showModal();
    } else return;
    renderPlans();
    panel.scrollTop = 0;
  });
}
