// Read-only city accounts. Transactions are published on settlement, holds are live.
let selectedFiscalTurn;

function personalTaxes(uid) {
  const t = s.treasury;
  const earned = t.earned[uid] || 0;
  const paid = Math.floor((t.assessed?.[uid] ?? Math.max(0, earned - t.allowance) * 10) / 100);
  return `<button class="secondary" data-treasury>Налог с заработка · ${paid} мон. →</button>`;
}

function fundingLabel(p) {
  if (!p.funding) return "";
  const {budget, paid} = p.funding;
  return `<small class="grant-label">${awaitingDecision(p) ? `Из казны · ${budget} мон.` :
    `Казна · выплачено ${paid} из ${budget} мон.`}</small>`;
}

function fundingDetails(p) {
  if (!p.funding) return "";
  return `<div class="grant-info">${fundingLabel(p)}
    <p>${awaitingDecision(p) ? "Голос «за» одобряет и проект, и оплату работ из казны." :
      "Средства идут на оплату выполненных работ."}</p>
    <button data-treasury>Бюджет города →</button></div>`;
}

function fundingExample(code, role, plan) {
  const t = s.treasury;
  if (!t) return "";
  const budget = plan.stages.length * s.construction.work;
  return `<div class="grant-info"><b>Стройка из казны</b>
    <p>Залог автора · ${t.deposit} мон. На оплату труда нужно ${budget} мон. из казны.
    Требуется одобрение других жителей.</p>
    ${budget <= t.available ? `<code class="project-command">fund propose ${role} ${code}</code>` :
      `<p>Пока не хватает ${budget - t.available} мон.</p>`}
    <button data-treasury>В казне свободно ${t.available} мон. →</button></div>`;
}

function grantList() {
  const projects = Object.entries(s.initiatives).filter(([, p]) => p.funding && !p.completed);
  if (!projects.length)
    return `<p>Сейчас нет бюджетных строек. Выберите свободный участок в разделе «Проекты», чтобы посмотреть смету.</p>`;
  return projects.map(([code, p]) => {
    const {budget, paid} = p.funding;
    return `<button class="grant-row" data-plot="${code}">
      ${previewArt(p)}<div>
        <span>${code} · ${awaitingDecision(p) ? "На рассмотрении" : projectStage(p).name}</span>
        <b>${escapeText(p.name)} →</b>
        <div class="progress"><i style="width:${100 * paid / budget}%"></i></div>
        <small>Выплачено ${paid} из ${budget} · резерв ${budget - paid} мон.</small>
      </div></button>`;
  }).join("");
}

function treasuryChart(rows) {
  if (!rows.length) return "<p>Первый отчёт появится после расчёта смены.</p>";
  const peak = Math.max(1, ...rows.map(({treasury: r}) => Math.max(r.taxes + r.fees, r.spent)));
  const bar = value => `<i style="height:${100 * value / peak}%"></i>`;
  return `<div class="ledger-key"><span>Поступления</span><span>Выплаты</span></div>
    <div id="fiscal-turns">${rows.map(({turn, treasury: r}) =>
      `<button data-period="${turn}" aria-label="Смена ${turn}, поступления ${r.taxes + r.fees}, выплаты ${r.spent}">
        <span>${bar(r.taxes + r.fees)}${bar(r.spent)}</span>${turn}</button>`).join("")}</div>
    <div id="fiscal-details" aria-live="polite"></div>`;
}

function showPeriod({turn, treasury: r, market = [], laws = {}, science}) {
  for (const button of $("fiscal-turns").querySelectorAll("button"))
    button.setAttribute("aria-pressed", Number(button.dataset.period) === turn);
  const transactions = Object.entries(r.projects).map(([code, row]) => {
    const labels = {reserved: "В резерв", released: "Из резерва", fee: "Взнос", spent: "Оплата труда"};
    const amounts = Object.entries(labels).filter(([k]) => row[k]).map(([k, label]) => label + " " + row[k]);
    return `<p>${code} · ${escapeText(row.name)}<br>${amounts.join(" · ")} мон.</p>`;
  });
  const payers = Object.entries(r.payers).map(([uid, tax]) =>
    `<div>${s.people[uid] ? escapeText(nameOf(s.people[uid])) : "Житель выехал"}<b>${tax}</b></div>`);
  for (const e of market.filter(e => e.law)) {
    transactions.push(`<p>Госзаказ №${escapeText(e.id)} · ${resourceName(e.resource)}<br>
      ${e.paid ? `${trader(e.supplier)} · ${e.paid} мон.` : "Без оплаты"}
      ${e.released ? ` · освобождено ${e.released} мон.` : ""}</p>`);
  }
  for (const [id, e] of Object.entries(laws)) {
    if (e.paid || e.released) transactions.push(`<p>${escapeText(id)} · ${escapeText(e.name)}<br>
      ${e.paid ? `${trader(e.uid)} · ${e.paid} мон.` : ""}
      ${e.released ? ` Освобождено ${e.released} мон.` : ""}</p>`);
  }
  for (const [id, e] of Object.entries(science?.projects || {})) {
    if (e.grant || e.released) transactions.push(`<p>${escapeText(id)} · ${escapeText(e.name)}<br>
      ${e.grant ? `Грант ${e.grant} мон.` : `Освобождено ${e.released} мон.`}</p>`);
  }
  $("fiscal-details").innerHTML = `<h4>Смена ${turn} · монеты</h4>
    <div>Налоги · ${r.rate ?? 10}%<b>+${r.taxes}</b></div><div>Взносы авторов<b>+${r.fees}</b></div>
    <div>Оплата стройки<b>−${r.spent - (r.procurement || 0) - (r.subsidies || 0) - (r.grants || 0) - (r.broadcasts || 0)}</b></div>
    ${r.broadcasts ? `<div>Эфиры<b>−${r.broadcasts}</b></div>` : ""}
    ${r.grants ? `<div>Исследования<b>−${r.grants}</b></div>` : ""}
    ${r.procurement ? `<div>Госзаказы<b>−${r.procurement}</b></div>` : ""}
    ${r.subsidies ? `<div>Доплаты<b>−${r.subsidies}</b></div>` : ""}
    ${transactions.join("")}
    <div class="closing-balance">На конец смены<b>${r.available + r.reserved}</b></div>
    ${payers.length ? `<details><summary>Кто заплатил налог · ${payers.length}</summary>${payers.join("")}</details>` : ""}`;
}

function renderTreasury() {
  const t = s.treasury;
  const dialog = $("treasury-dialog");
  $("treasury").hidden = !t;
  if (!t) {
    if (dialog.open) dialog.close();
    return;
  }
  $("available").textContent = t.available;
  if (!dialog.open) return;
  const rows = s.history.filter(h => h.treasury).slice(-8);
  $("treasury-turn").textContent = "Смена " + s.turn;
  $("accounts").innerHTML = `<div class="city-funds">
    <div>Свободно в казне<strong>${t.available} <small>мон.</small></strong></div>
    <div>В резерве<b>${t.reserved}</b></div>
    <div>Всего в казне<b>${t.available + t.reserved}</b></div>
    <svg class="preview" aria-hidden="true" viewBox="-104 -119 208 196">${siteArt("square")}</svg>
  </div>
  <div class="city-totals"><span>Налоги <b>+${t.taxes}</b></span>
    <span>Взносы <b>+${t.fees}</b></span><span>Расходы <b>−${t.spent}</b></span></div>
  <div class="fiscal-columns">
    <section><h3>Движение монет</h3>${treasuryChart(rows)}</section>
    <section>${lawsLink()}${scienceLink()}<h3>Бюджетные проекты</h3>${grantList()}
      <div class="fund-rules"><b>Как получить финансирование</b>
        <p>Добавьте <strong>fund</strong> перед <strong>propose</strong> или <strong>design</strong>.
        Залог автора · ${t.deposit} мон. Город резервирует по монете за очко работы.
        Нужны кворум и перевес голосов «за» от других жителей.</p>
        <p>При отказе или истечении срока стройки остаток резерва освобождается.</p></div>
      <p><b>${s.turn < t.starts ? `Сбор со смены ${t.starts}` :
        t.available + t.reserved >= t.target ? "Сбор на паузе" : "Сбор действует"} · цель ${t.target} мон.</b><br>
      В смены сбора первые ${t.allowance} монет заработка освобождены один раз. Далее налог — ${taxRate()}% заработка и дивидендов. Во время паузы долг не растёт.</p>
    </section>
  </div>`;
  if (rows.length) showPeriod(rows.find(h => h.turn === selectedFiscalTurn) || rows.at(-1));
}

function bindTreasury() {
  const panel = $("treasury-dialog");
  panel.querySelector(".close").onclick = () => panel.close();
  panel.onclose = () => { selectedFiscalTurn = undefined; };
  panel.onclick = event => {
    const button = event.target.closest("[data-period]");
    if (button) {
      selectedFiscalTurn = Number(button.dataset.period);
      showPeriod(s.history.find(h => h.turn === selectedFiscalTurn));
    }
  };
}
