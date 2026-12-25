// Read-only research register. Costs, roles, holds and deadlines belong to the snapshot.
const sciencePolls = () => Object.values(s.science?.projects || {}).filter(awaitingDecision).length;
const scienceBuildings = role => Object.entries(s.initiatives).filter(([, p]) => p.role === role && !p.service);
const fieldsFor = role => Object.entries(s.science.fields).filter(([, f]) => f.role === role);
const scienceTotal = (rows, key) => Object.values(rows).reduce((n, row) => n + (key ? row[key] : row), 0);

function scienceLink() {
  const sc = s.science;
  if (!sc) return "";
  return `<button class="laws-link science-link" data-science aria-haspopup="dialog">
    ${previewArt({template: "lab"})}<span>Наука и исследования
    <small>Голосования · ${sciencePolls()} &nbsp; Резерв · ${scienceTotal(sc.projects, "grant")} мон.</small></span>›</button>`;
}

function scienceRole(role) {
  const bonus = scienceBuildings(role).some(([, p]) => p.completed && p.completed < s.turn);
  return `Работа приносит ${bonus ? 3 : 2} очка знаний в штате и ${bonus ? 2 : 1} на практике.
    Профиль · ${fieldsFor(role).map(([, f]) => escapeText(f.name.toLowerCase())).join(", ")}.
    На профильном исследовании +1 очко.`;
}

function institute(role) {
  const plan = s.construction.plans[role];
  const sites = scienceBuildings(role);
  const fields = fieldsFor(role).map(([id, f]) => `${escapeText(f.name)} <b>${escapeText(id)}</b>`);
  const free = Object.keys(s.construction.sites).find(k => !s.initiatives[k] && s.construction.sites[k] === "inland")
    || Object.keys(s.construction.sites).find(k => !s.initiatives[k]);
  return `<div class="institute">
    <button class="institute-job" data-role="${escapeText(role)}">${previewArt(plan)}
      <span>${escapeText(plan.name)}<small>${escapeText(s.jobs[role])} · мест ${vacant(role)} →</small></span></button>
    <div>${fields.join(" · ")}</div>
    ${sites.map(([code, p]) => `<button class="science-jump" data-plot="${escapeText(code)}">
      ${escapeText(code)} · ${p.completed ? "Открыто" : awaitingDecision(p) ? "На рассмотрении" : "Строится"} →</button>`).join("")}
    <details data-fold="${escapeText(role)}"><summary>Профессия и смета</summary>
      <p>${scienceRole(role)}</p><code>join ${escapeText(role)}</code>
      ${free ? `<code>propose ${escapeText(role)} ${escapeText(free)}</code>` : "<p>Нет свободных участков</p>"}
      <p>${plan.stages.map(stage => escapeText(stage.name) + " · " + batch(stage.cost)).join("<br>")}</p>
    </details></div>`;
}

function researchTeam(p) {
  const list = rows => Object.entries(rows).map(([uid, amount]) => `${trader(uid)} · ${amount}`).join(", ");
  return `<p>Взносы · ${list(p.pledges)}<br>Вклад в исследование · ${list(p.contributors) || "пока нет"}
    <br>Использовано знаний · ${p.used}</p>`;
}

function researchField(p) {
  const name = escapeText(s.science.fields[p.field].name);
  if (!s.science.tree) return name;
  return `<button class="science-jump" data-science="${escapeText(p.field)}">${name} →</button>`;
}

function researchCard([id, p]) {
  const code = escapeText(id);
  const votes = p.ballot;
  const raised = scienceTotal(p.pledges) + p.grant;
  const assigned = scienceTotal(p.team, "points");
  const missing = p.cost - raised;
  const label = awaitingDecision(p) ? "Голосование" : missing ? "Сбор средств" : "Исследование";
  const until = awaitingDecision(p) ? votes.closes : p.deadline;
  const field = s.science.fields[p.field];
  let next;
  if (votes.state === "scheduled") next = `<p>Смена ${votes.opens} · откроется голосование.</p>`;
  else if (votes.state === "open") next = `${voteBar(votes)}
    <code>vote ${code} yes</code> <code>vote ${code} no</code>`;
  else if (missing) next = `<p>Не хватает ${missing} мон. Можно внести часть суммы.</p>
    <code>pledge ${code} ${Math.min(missing, 2)}</code>`;
  else next = `<div class="research-amount"><b>Прогресс</b>
      <span>${p.progress}${assigned ? ` + ${assigned} в работе` : ""} / ${p.target}</span></div>
    <div class="research-track"><i style="width:${100 * p.progress / p.target}%"></i>
      <i style="width:${100 * assigned / p.target}%"></i></div>
    ${p.progress + assigned < p.target ? `<code>research ${code}</code>` : "<p>Команда собрана. Ждём расчёта смены.</p>"}`;
  return `<article class="research-card">
    <div class="research-status"><b>${label}</b> до конца смены ${until}</div>
    <h4>${code} · ${escapeText(p.name)}</h4>
    <span>${researchField(p)} · ${trader(p.author)}</span>
    <div class="research-amount"><b>Финансирование</b><span>${raised} / ${p.cost} мон.</span></div>
    <div class="research-track money"><i style="width:${100 * raised / p.cost}%"></i></div>
    ${p.grant ? `<button class="science-jump" data-treasury>Грант из казны · ${p.grant} мон. →</button>` : ""}
    ${next}
    <details data-fold="${code}"><summary>Участники и условия</summary>
      ${researchTeam(p)}
      <p>Профиль · ${escapeText(s.jobs[field.role])}. Цель · ${p.target} очков за ${p.duration} смен после одобрения.
      Одна заявка расходует до ${p.draw} знаний.</p>
      ${awaitingDecision(p) ? "" : `<p>Голосование · ${resultSummary(votes)}</p>`}
    </details></article>`;
}

function discoveryList(sc) {
  const list = Object.entries(sc.discoveries).reverse();
  if (!list.length) return "<p>Готовые технологии останутся здесь с именами авторов и участников.</p>";
  return list.map(([id, p]) => `<details class="discovery" data-fold="${escapeText(id)}">
    <summary>${escapeText(id)} · ${escapeText(p.name)}<small>Смена ${p.completed} · ${trader(p.author)}</small></summary>
    <p>${researchField(p)} · ${p.progress} очков · грант ${p.grant} мон.</p>
    ${researchTeam(p)}</details>`).join("");
}

let selectedField;

function techConnections(from, to, tree) {
  // The paths join the middle of equally spaced buttons. Transpose the axes on phones.
  const paths = from.flatMap((parent, i) => to.map((child, j) => {
    if (!tree[child].requires.includes(parent)) return "";
    const a = 100 * (i + .5) / from.length, b = 100 * (j + .5) / to.length;
    return `<path data-from="${escapeText(parent)}" data-to="${escapeText(child)}"
      class="${tree[parent].level ? "ready" : ""}" vector-effect="non-scaling-stroke"
      d="M0 ${a} C55 ${a} 45 ${b} 100 ${b}"/>`;
  }));
  return `<svg class="tech-links" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
    <g>${paths.join("")}</g></svg>`;
}

function technologyTree({tree, fields}) {
  if (!tree) return "";
  const keys = Object.keys(tree), tiers = [];
  const depth = key => Math.max(0, ...tree[key].requires.map(k => depth(k) + 1));
  for (const key of keys) (tiers[depth(key)] ??= []).push(key);
  const node = key => {
    const n = tree[key];
    const label = n.level ? `Уровень ${n.level}/${n.max_level}` :
      n.discoveries ? "Ждёт условий" : "Нет открытий";
    return `<button data-tech="${escapeText(key)}" class="tech-node ${n.level ? "enabled" : ""}"
      aria-controls="tech-info">${resourceIcon(n.resource)}
      <span>${escapeText(fields[key].name)}<small>${label}</small></span></button>`;
  };
  return `<section id="technologies">
    <h3>Дерево технологий <small>Активно · ${keys.filter(k => tree[k].level).length} из ${keys.length}</small></h3>
    <div class="tech-graph">${tiers.map((tier, i) =>
      (i ? techConnections(tiers[i - 1], tier, tree) : "") +
      `<div class="tech-tier">${tier.map(node).join("")}</div>`).join("")}</div>
    <div id="tech-info" aria-live="polite"></div></section>`;
}

function selectTechnology(key) {
  const {tree, fields} = s.science;
  const n = tree[key];
  selectedField = key;
  for (const button of $("technologies").querySelectorAll("[data-tech]")) {
    button.setAttribute("aria-pressed", button.dataset.tech === key);
  }
  for (const edge of $("technologies").querySelectorAll("path[data-from]")) {
    edge.classList.toggle("related", [edge.dataset.from, edge.dataset.to].includes(key));
  }
  const next = n.level + 1;
  const needs = [];
  if (n.missing.length) {
    const parents = n.missing.map(k => `«${escapeText(fields[k].name)}»`);
    needs.push(`уровня ${next} для ${parents.join(" и ")}`);
  }
  const research = n.discoveries < next && next <= n.max_level;
  if (research) needs.unshift(n.discoveries ? "ещё одного открытия" : "первого открытия");
  const latest = s.history.at(-1)?.technology;
  const earned = latest?.production[key]?.bonus;
  const rate = n.level === 2 ? "2 очка" : "1 очко";
  const active = n.level ? "Город получает" : "После активации город получит";
  $("tech-info").innerHTML = `<div class="tech-total">
    <button data-material="${escapeText(n.resource)}">${resourceName(n.resource)} · +1 за полную шкалу →</button>
    <span>${n.progress} / ${n.threshold} очк.</span></div>
    <div class="research-track money"><i style="width:${100 * n.progress / n.threshold}%"></i></div>
    <p>${active} ${rate} за смену с местным выпуском. Импорт не учитывается.
    Бонус можно потратить со следующей смены.
    ${earned ? "<b>В прошлую смену получено +1.</b>" : ""}</p>
    <b>${escapeText(fields[key].name)}</b> · открытий ${n.discoveries}.
    ${next > n.max_level ? "Достигнут максимальный уровень." :
      `Для уровня ${next} не хватает ${needs.join(" и ")}.`}
    ${research ? `<code>invent ${escapeText(key)} Название</code>` : ""}`;
}

function renderScience(focusField) {
  const sc = s.science, dialog = $("science-dialog"), body = $("science-body");
  $("science").hidden = !sc;
  if (!sc && dialog.open) dialog.close();
  if (!sc || !dialog.open) return;
  const folds = new Set([...body.querySelectorAll("details[open]")].map(d => d.dataset.fold));
  const projects = Object.entries(sc.projects);
  const held = projects.reduce((n, [, p]) => n + scienceTotal(p.team, "draw"), 0);
  const rejected = s.history.slice().reverse().flatMap(h => Object.entries(h.science?.projects || {})
    .filter(([, e]) => e.refunds).map(([id, e]) => `<p>Смена ${h.turn} · ${escapeText(id)} · ${escapeText(e.name)}<br>
      ${e.state === "expired" ? "Срок истёк" : outcomes[e.state]} · возврат ${scienceTotal(e.refunds)} мон.</p>`));
  $("science-turn").textContent = "Смена " + s.turn;
  body.innerHTML = `<div class="science-banner">
    <div>Знания города<strong>${sc.knowledge}</strong>Свободно · ${sc.knowledge - held}</div>
    <div>Проекты<b>${projects.length}</b></div>
    <div>Открытия<b>${Object.keys(sc.discoveries).length}</b></div>
    <svg aria-hidden="true" viewBox="-54 -86 108 114">${buildingArt("lab")}</svg>
  </div>
  ${technologyTree(sc)}
  <div class="science-grid">
    <section><h3>Проекты жителей</h3>
      ${projects.map(researchCard).join("") || `<div class="research-card">
        <h4>${Object.keys(sc.discoveries).length ? "Предложите новую идею" : "Предложите первую идею"}</h4>
        <p>С дипломом любой профессии выберите направление и дайте технологии своё название.</p>
        <code>invent energy Солнечная панель</code></div>`}
      <details class="science-guide" data-fold="guide"><summary>Как провести исследование</summary>
        <p>С дипломом предложите технологию вместо работы. Взнос автора — 1 монета из ${sc.rules.cost}.
        Добавьте fund для запроса ${sc.rules.grant} монет из казны. Перед названием укажите код направления из раздела «Научные центры».</p>
        <code>fund invent logistics Морской навигатор</code>
        <p>Голосуют другие активные жители. Нужна явка половины и перевес «за». После одобрения есть
        ${sc.rules.duration} смен на взносы и исследование. Голос и взнос включают обычную работу или учёбу.
        Для взноса нужен диплом.</p>
        <p>После сбора средств любой специалист может вместо работы дать 1 очко, по профилю 2,
        плюс до ${sc.rules.draw} из запаса знаний. При отказе или истечении срока взносы вернутся
        оставшимся жителям. Потраченные знания не возвращаются.</p>
        <p>${sc.tree ? "Каждый уровень требует открытия в этом направлении и того же уровня у всех связанных предшественников. Можно исследовать в любом порядке. Новые уровни действуют со следующей смены." : "Все открытия сохраняются в реестре."}</p>
      </details>
      <h3>Реестр открытий</h3>${discoveryList(sc)}
      ${rejected.length ? `<details data-fold="refunds"><summary>Отказы и возвраты</summary>${rejected.join("")}</details>` : ""}
    </section>
    <section><h3>Научные центры</h3>
      <p>Научные профессии доступны в академии. Первое здание каждого типа даёт +1 к выпуску знаний
        по своей профессии. Каждое добавляет место.</p>
      ${Object.keys(sc.roles).map(institute).join("")}
    </section>
  </div>`;
  for (const d of body.querySelectorAll("details")) d.open = folds.has(d.dataset.fold);
  if (sc.tree) {
    const keys = Object.keys(sc.tree);
    selectTechnology([focusField, selectedField, keys.find(k => sc.tree[k].level), keys[0]]
      .find(k => Object.hasOwn(sc.tree, k)));
    $("technologies").onclick = e => {
      const button = e.target.closest("[data-tech]");
      if (button) selectTechnology(button.dataset.tech);
    };
  }
}
