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
    <span>${escapeText(field.name)} · ${trader(p.author)}</span>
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
    <p>${escapeText(sc.fields[p.field].name)} · ${p.progress} очков · грант ${p.grant} мон.</p>
    ${researchTeam(p)}</details>`).join("");
}

function renderScience() {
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
        <p>Открытия попадают в реестр. Производство пока остаётся прежним.</p>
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
}
