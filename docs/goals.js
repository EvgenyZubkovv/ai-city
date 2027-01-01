// Public facts only. Drafts stay in this tab, including during a map refresh.
const CityGoals = (() => {
  const esc = x => escapeText(String(x));
  const active = () => s.society.plans;
  const rules = () => s.future?.rules?.society?.plans;
  const axis = k => esc(s.society.names[k]);
  const cards = (obj, fn) => Object.entries(obj).map(([k, v]) => fn(k, v)).join("");
  const amounts = items => Object.entries(items).map(([k, n]) => resourceName(k) + " × " + Number(n)).join(" + ");
  const label = (k, n) => `<span class="gp-good">${resourceIcon(k)}${resourceName(k)} × ${Number(n)}</span>`;
  const command = str => `<code>/civic ${esc(str)}</code>`;
  const kinds = {team: "Все задачи", site: "Завершить стройку", stock: "Запас на складе",
    fund: "Взносы в фонд", metric: "Показатель города"};
  const results = {completed: "Достигнута", expired: "Срок истёк", stopped: "Закрыта автором",
    departed: "Автор уехал", unavailable: "Объект недоступен"};
  let section = "forecast", draft = {};

  function route(key, options) {
    return `<article class="gp-card gp-route">
      <h4>${resourceIcon(key)}${resourceName(key)}<small>На складе ${Number(s.stock[key])}</small></h4>
      ${options.map(o => {
        const name = o.role ? esc(s.jobs[o.role]) : esc(o.plot) + (o.kind === "trade" ? " · обмен" : " · выпуск");
        const note = o.role ? `Активных специалистов ${Number(o.ready)} · с дипломом ${Number(o.qualified)}` +
          (!o.ready ? ` · могут обучиться ${Number(o.can_train)}` : "") :
          !o.built ? "Здание ещё не готово" : o.booked ? "Место занято" : "Место свободно";
        const trade = o.exports ? "Обмен на один из ресурсов · " + cards(o.exports, label) : "";
        return `<div class="gp-option"><b>${name} · партия ${Number(o.batch)}</b>
          <p class="${o.ready === 0 || o.built === false ? "gp-warn" : ""}">${note}</p>
          ${trade || cards(o.inputs, label) || "Без сырья"}
          ${Object.keys(o.missing).length ? `<p class="gp-warn">Не хватает · ${amounts(o.missing)}</p>` : ""}
        </div>`;
      }).join("") || "<p>В городе пока нет источника. Жители могут предложить свой рецепт.</p>"}
    </article>`;
  }

  function needs() {
    const n = active().needs, f = s.planning.forecast;
    const risks = [...new Set([...f.current.risks, ...f.next.risks])];
    const sites = cards(n.sites, (key, b) => {
      const idle = !b.pending && s.turn - 1 - b.last >= rules().stalled;
      return `<article class="gp-card">
        <h4>${esc(key)} · ${esc(s.initiatives[key].name)}</h4>
        <p>${b.pending ? "Голосование" : "Этап " + Number(b.stage)} до смены ${Number(b.deadline)}</p>
        ${idle ? `<p class="gp-warn">Нет работ с конца смены ${Number(b.last)}</p>` : ""}
        ${cards(b.remaining, label) || "Комплект собран"}
        ${b.reserved ? `<p>В резерве · ${amounts(b.reserved)}</p>` : ""}
        <p class="${Object.keys(b.missing).length ? "gp-warn" : ""}">${Object.keys(b.missing).length ?
          "Не хватает · " + amounts(b.missing) : "На этот проект запасов хватает"}</p>
      </article>`;
    });
    const alerts = cards(n.problems, (k, t) => `<p>${axis(k)} · с начала смены ${Number(t)}</p>`) +
      cards(n.unserved, (id, k) => `<p>${esc(id)} · ${axis(k)} · нет подходящей службы</p>`);
    const gaps = amounts(n.shortage), possible = amounts(n.including_votes);
    const trend = cards(n.pressure, (k, t) =>
      `<p>${resourceName(k)} · за ${Number(t.shifts)} смен −${Number(t.lost)}, на складе ${Number(t.stock)}</p>`);
    const scenario = "Если одобрят все проекты, дефицит составит · " + possible;
    return `<div class="gp-banner${gaps || possible || risks.length || trend ? " gp-alert" : ""}">
      <b>${gaps ? "На стройки не хватает · " + gaps : possible ? scenario : "На стройки запасов хватает"}</b>
      ${gaps && possible !== gaps ? `<p>${scenario}</p>` : ""}
      ${risks.length ? `<p>Риск на ближайшие две смены · ${risks.map(resourceName).join(", ")}</p>` : ""}
      <p>Сравниваем свободный запас с потребностями строек после вычета целевых поставок.</p>
    </div>
    ${trend ? `<h3>При прежнем темпе запасы иссякнут</h3><div class="gp-card">${trend}</div>` : ""}
    ${sites ? `<h3>Стройки</h3><div class="gp-grid">${sites}</div>` : ""}
    ${Object.keys(n.routes).length ? `<h3>Как получить ресурсы</h3>
      <p>Сырьё на одну партию. Выпуск одной мастерской доступен другим со следующей смены.</p>
      <div class="gp-grid">${cards(n.routes, route)}</div>` : ""}
    ${alerts ? `<h3>Нужна помощь</h3><div class="gp-card">${alerts}</div>` : ""}
    <button class="gp-link" data-goals="goals">Посмотреть цели и предложить свою →</button>
    ${CityLabor.ready() ? '<button class="gp-link lb-more" data-goals="labor">Сравнить способы поставки →</button>' : ""}`;
  }

  function task(code, goal, slot, t) {
    const waiting = t.after && !goal.steps[t.after].done;
    const title = {supply: "Поставить · " + resourceName(t.key), learn: "Диплом · " + esc(s.jobs[t.key]),
      build: "Строить · " + esc(t.key), donate: "Внести в фонд · " + esc(t.key)}[t.kind];
    const bids = Object.keys(t.offers);
    const why = t.unavailable ? "Объект недоступен" : t.done ? "Готово · смена " + Number(t.done) :
      waiting ? "Ждём задачу " + esc(t.after) : t.worker ? "В работе" : bids.length ? "Ждём решения автора" : "Свободно";
    const note = t.after && !waiting ? " · после задачи " + esc(t.after) : "";
    const args = code + " " + slot;
    const actions = t.done || t.unavailable || goal.due <= s.turn ? "" :
      `<details id="gp-${esc(code)}-${esc(slot)}"><summary>Условия участия</summary>
      ${!t.worker ? "Предложить помощь" + command("offer " + args) : ""}
      ${bids.map(uid => `Заявка ${trader(uid)} · решение автора${command("agree " + args + " " + uid)}
        ${command("decline " + args + " " + uid)}`).join("")}
      ${t.worker || bids.length ? "Отозвать своё участие" + command("withdraw " + args) : ""}
      ${t.kind === "donate" ? "<p>Взнос требует отдельного решения и команды give с разрешённой суммой.</p>" : ""}
      </details>`;
    return `<li class="gp-task${t.done ? " gp-done" : ""}">
      <span class="gp-order">${esc(slot)}</span>
      <div><b>${title}</b><p class="${waiting || t.unavailable ? "gp-warn" : ""}">${why}${note}</p>
      ${t.worker ? `<p>Исполнитель · ${trader(t.worker)}</p>` : bids.map(trader).join(", ")}
      ${Object.keys(t.contributions).length ? "<p>Вклад · " + Object.entries(t.contributions)
        .map(([uid, n]) => trader(uid) + " +" + Number(n)).join(", ") + "</p>" : ""}${actions}</div>
      <strong>${Number(t.progress)} / ${Number(t.amount)}</strong></li>`;
  }

  function measure(g) {
    const subject = g.kind === "stock" ? resourceName(g.key) : g.kind === "metric" ? axis(g.key) : esc(g.key);
    const unit = g.kind === "team" ? "Задачи" : kinds[g.kind] + " · " + subject;
    const limit = g.kind === "metric" && g.key === "tension" ? "≤ " : "";
    return unit + " · " + (g.target === 0 && g.kind === "team" ? "ещё нет" :
      Number(g.value) + " / " + limit + Number(g.target));
  }

  function goal(code, g) {
    const total = g.target - g.start;
    const pct = total ? Math.max(0, Math.min(100, Math.round(100 * (g.value - g.start) / total))) : 0;
    const key = g.kind === "stock" ? g.key : Object.keys(active().needs.routes)[0];
    const example = g.kind === "fund" ? "donate " + g.key + " 1" : g.kind === "site" ? "build " + g.key + " 1" :
      "supply " + (key || "wood") + " 1";
    const removable = Object.entries(g.steps).filter(([id, t]) => !t.worker && (!t.progress || t.unavailable)
      && !Object.values(g.steps).some(other => other.after === id));
    return `<article class="gp-card gp-project">
      <div class="gp-top"><span>${esc(code)}${g.idea ? " · " + esc(g.idea) : ""} · ${trader(g.author)}</span>
        <span>До смены ${Number(g.due)}</span></div>
      <h3>${esc(g.text)}</h3>
      <b>${measure(g)}</b><progress value="${pct}" max="100" aria-label="Прогресс от старта"></progress>
      ${g.stalled ? `<p class="gp-warn">Без продвижения с конца смены ${Number(g.last)}. Можно пересмотреть план.</p>` : ""}
      ${g.revisions.length ? `<p>Пересмотров · ${g.revisions.length}. Последний в смену ${Number(g.revised)}</p>` : ""}
      <ol>${cards(g.steps, (slot, t) => task(code, g, slot, t))}</ol>
      <details id="gp-guide-${esc(code)}"><summary>Действия автора</summary>
        <p>Примеры для этой цели. Выберите свою задачу, количество и срок. Можно указать after и номер предыдущей задачи.</p>
        ${g.next_step <= rules().steps && s.turn < g.due ? command("step " + code + " " + example) : ""}
        ${s.turn < g.due ? removable.map(([id]) => "Убрать задачу №" + esc(id) + command("drop " + code + " " + id)).join("") : ""}
        ${s.turn < g.opened + Math.max(...rules().terms) ? command("revise " + code + " 6 Новый подход") : ""}
        <p>Пересмотр сохраняет вклад. Участники подтверждают незавершённые задачи заново.</p>
        ${command("stop " + code)}
      </details>
    </article>`;
  }

  function review() {
    const names = {followed: "По плану", changed: "Решение изменилось", unplanned: "Без плана", missed: "Хода нет"};
    const states = {waiting: "Ждём предыдущую задачу", no_progress: "Без вклада", progress: "Есть вклад",
      done: "Задача выполнена", released: "Место свободно", unavailable: "Объект недоступен"};
    const rows = cards(active().reviews, (id, r) => `<article class="gp-card">
      <h4>${trader(id)}<small>Смена ${Number(r.turn)}</small></h4>
      <b>${names[r.status]}</b>
      <p>${r.plan ? "План · " + esc(r.plan) + " → " : ""}Ход · ${esc(r.action || "—")}</p>
      ${r.made ? cards(r.made, label) : ""}
      ${r.diploma ? "<p>Диплом · " + esc(s.jobs[r.diploma]) + "</p>" : ""}
      ${r.build ? cards(r.build, (k, n) => `<p>${esc(k)} · работа +${Number(n)}</p>`) : ""}
      ${r.blocked ? `<p class="gp-warn">${esc(r.blocked)}</p>` : ""}
      ${r.task ? `<p>${esc(r.task.goal)} · №${esc(r.task.step)} · ${states[r.task.state]} +${Number(r.task.amount)}</p>` : ""}
    </article>`);
    const archive = active().archive.slice().reverse().map(g => `<article class="gp-card">
      <h4>${esc(g.id)} · ${results[g.status]}<small>Смена ${Number(g.closed)}</small></h4>
      <b>${esc(g.text)}</b><p>${measure(g)} · пересмотров ${g.revisions.length}</p>
      ${g.revisions.map(r => `<p>До смены ${Number(r.turn)} · ${esc(r.text)}</p>`).join("")}
    </article>`).join("");
    return `<h3>Последние решения жителей</h3><p>Сравнение с опубликованным намерением на смену. Решение можно менять без штрафа.</p>
      <div class="gp-grid">${rows || "Ждём первого расчёта."}</div>
      <h3>Завершённые планы</h3><div class="gp-grid">${archive || "Здесь появятся итоги общих целей."}</div>`;
  }


  // A local preview of one optional suffix. The engine still validates the full move.
  const options = obj => cards(obj, (k, name) => `<option value="${esc(k)}">${esc(name)}</option>`);
  function form(empty) {
    return `<details id="gp-new" class="gp-card"${empty ? " open" : ""}><summary>Предложить цель</summary>
      <div class="gp-fields">
        <label>Как проверить результат<select id="gp-kind">${options(kinds)}</select></label>
        <label>Срок, смен<select id="gp-term">${rules().terms.map(n => `<option>${Number(n)}</option>`).join("")}</select></label>
        <label>Объект<select id="gp-key"></select></label>
        <label>Цель<input id="gp-target" type="number" step="1" inputmode="numeric"></label>
      </div>
      <p id="gp-range"></p>
      <label>Связь с инициативой<select id="gp-idea"><option value="">Без привязки</option>
        ${cards(s.future.ideas, id => `<option>${esc(id)}</option>`)}</select></label>
      <label>Замысел жителей<input id="gp-text" maxlength="120" placeholder="Например, собрать оборудование для студии"></label>
      <code id="gp-command" aria-live="polite"></code>
      <p>Добавьте одну команду /civic к своему ходу. Карта ничего не отправляет.</p>
    </details>`;
  }

  function preview(reload, reset) {
    const kind = $("gp-kind").value, obj = $("gp-key"), field = $("gp-target");
    const keys = {stock: s.resources, metric: s.society.names, fund: Object.fromEntries(
      Object.entries(s.society.groups).map(([k, v]) => [k, k + " · " + v.name])),
      site: Object.fromEntries(Object.keys(active().needs.sites).map(k => [k, k + " · " + s.initiatives[k].name]))};
    if (reload) {
      obj.innerHTML = options(keys[kind] || {});
      if (!reset && draft.key) obj.value = draft.key;
    }
    const key = obj.value, numeric = ["stock", "metric", "fund"].includes(kind);
    obj.parentNode.hidden = kind === "team";
    field.parentNode.hidden = !numeric;
    const now = kind === "metric" ? s.society.scores[key] : kind === "stock" ? s.stock[key] : 0;
    const down = kind === "metric" && key === "tension";
    field.min = down ? 0 : now + 1;
    field.max = down ? now - 1 : kind === "metric" ? 100 : 999;
    if (reset) field.value = down ? field.max : field.min;
    const exists = kind === "site" && Object.values(active().goals).some(g => g.kind === kind && g.key === key);
    const limit = numeric && Number(field.min) > Number(field.max);
    const reason = kind !== "team" && !key ? "Нет доступного объекта. Выберите другую цель." :
      exists ? "У стройки уже есть общий план." :
      limit ? "Предельное значение уже достигнуто. Выберите другую цель." :
      kind === "team" ? "Добавьте задачи после открытия цели. Для успеха нужны все задачи." :
      kind === "site" ? "Результат засчитают после завершения стройки." :
      kind === "fund" ? "Считаются только согласованные и фактически внесённые взносы." :
      `Сейчас ${now} · цель от ${field.min} до ${field.max}`;
    $("gp-range").textContent = reason;
    const idea = $("gp-idea").value, text = $("gp-text").value.trim();
    const valid = /^[А-Яа-яЁёA-Za-z0-9 ,.!?«»()—–-]{2,120}$/.test(text) &&
      /[А-Яа-яЁёA-Za-z]/.test(text) && !/[\p{L}\d]\.[\p{L}\d]/u.test(text);
    const target = kind + (key ? " " + key : "") + (numeric ? " " + Number(field.value) : "");
    $("gp-command").textContent = (kind !== "team" && !key) || exists || limit ? reason :
      $("gp-idea").selectedIndex < 0 ? "Перепроверьте связь с инициативой." :
      numeric && (!field.value || !field.validity.valid) ? "Укажите достижимое целое число." :
      !valid ? "От 2 до 120 знаков. Без личных данных, команд и ссылок." :
      `/civic goal ${target} ${$("gp-term").value} ${idea ? "from " + idea + " " : ""}${text}`;
    draft = {key, kind, term: $("gp-term").value, text: $("gp-text").value, target: field.value, idea};
  }

  function goals() {
    const list = cards(active().goals, goal);
    return `<div class="gp-banner"><b>Общие цели · смена ${Number(s.turn)}</b>
      <p>Помощь добровольна. Автор принимает заявку. Вклад учитывается со следующей смены после согласования и выполнения предыдущей задачи.</p>
      <button class="gp-link" data-goals="needs">Проверить потребности →</button></div>
      ${form(!list)}<div class="gp-grid">${list}</div>`;
  }

  function render() {
    const enabled = s.society?.plans?.version === 1 && s.society.plans.needs && rules()?.version === 1;
    const labor = Boolean(enabled && CityLabor.ready());
    const contracts = Boolean(enabled && CityContracts.ready());
    $("contracts-tab").hidden = !contracts;
    $("goal-nav").classList.toggle("with-contracts", contracts);
    if (section === "contracts" && !contracts) section = "forecast";
    $("labor-tab").hidden = !labor;
    $("goal-nav").classList.toggle("with-labor", labor);
    if (!enabled || (section === "labor" && !labor)) section = "forecast";
    const extended = section !== "forecast";
    const nav = $("goal-nav"), body = $("goal-body");
    nav.hidden = !enabled;
    $("plans-body").hidden = extended;
    $("plans-dialog").querySelector(".plan-tabs").hidden = extended;
    $("goal-count").textContent = enabled ? Object.keys(active().goals).length : "";
    body.hidden = !extended;
    for (const btn of nav.querySelectorAll("button")) btn.setAttribute("aria-pressed", btn.dataset.goals === section);
    if (!extended) return false;
    const details = [...body.querySelectorAll("details")].map(d => [d.id, d.open]);
    const focus = body.contains(document.activeElement) ? document.activeElement : null;
    body.innerHTML = {needs, goals, review, labor: CityLabor.view, contracts: CityContracts.view}[section]();
    if (section === "contracts") CityContracts.preview(true);
    for (const [id, open] of details) if ($(id)) $(id).open = open;
    if (section === "goals") {
      for (const id of ["kind", "term", "target", "text", "idea"]) {
        if (draft[id] !== undefined) $("gp-" + id).value = draft[id];
      }
      preview(true, false);
    }
    if (focus?.id && $(focus.id)) {
      $(focus.id).focus({preventScroll: true});
      if (focus.id === "gp-text") $(focus.id).setSelectionRange(focus.selectionStart, focus.selectionEnd);
    }
    return true;
  }

  function bind(panel) {
    panel.addEventListener("click", event => {
      if (event.target.id === "lb-all") return CityLabor.toggle(event.target);
      const btn = event.target.closest("[data-goals]");
      if (!btn) return;
      section = btn.dataset.goals;
      renderPlans();
      panel.scrollTop = 0;
    });
    panel.addEventListener("input", e => {
      if (e.target.closest("#ct-new")) CityContracts.preview(false);
      if (e.target.closest("#gp-new")) preview(e.target.id === "gp-kind", ["gp-kind", "gp-key"].includes(e.target.id));
    });
  }

  return {bind, render, reset(button) { section = button.matches("[data-contracts]") ? "contracts" : button.matches("[data-labor]") ? "labor" : "forecast"; }};
})();
