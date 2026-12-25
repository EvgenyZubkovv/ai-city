// Public information only. The map shows examples and never casts a ballot.
const openingCost = () => s.laws?.active.opening?.value ?? 6;
const taxRate = () => s.laws?.active.tax?.value ?? 10;
const lawCount = () => Object.keys(s.laws?.proposals || {}).length;
const publicOrders = () => Object.entries(s.market.orders).filter(([, o]) => o.law);

function lawsLink() {
  if (!s.laws) return "";
  const held = Object.values(s.laws.proposals).reduce((n, p) => n + p.budget, 0)
    + Object.values(s.laws.active).reduce((n, a) => n + (a.remaining || 0), 0)
    + publicOrders().reduce((n, [, o]) => n + o.price * o.remaining, 0);
  return `<button class="laws-link" data-laws aria-haspopup="dialog">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"
         stroke-linecap="round" stroke-linejoin="round"><path d="M5 4h14a3 3 0 0 0-3 3v11a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3v-2h10v2a3 3 0 0 0 3 3M5 16V4m3 4h5m-5 4h4m4-4h6V7a3 3 0 0 0-3-3"/></svg>
    <span>Законы и госзаказы<small>На рассмотрении · ${lawCount()} &nbsp; Резерв · ${held} мон.</small></span>›</button>`;
}

function lawProposal([key, proposal]) {
  const b = proposal.ballot, id = escapeText(key);
  const open = b.state === "open";
  const terms = {
    tax: `Сейчас ${taxRate()}%. Прошлые доходы сохранят прежнюю ставку.`,
    opening: `Сейчас ${openingCost()} мон. Изменение коснётся только новых фирм.`,
    procure: `Резерв ${proposal.budget} мон. на ${s.market.duration} смены. Оплата по факту поставки.`,
    subsidy: `Резерв ${proposal.budget} мон. на ${proposal.budget} смены. По одной доплате за смену.`,
    repeal: "Правило перестанет действовать. Уже выплаченные деньги останутся у жителей.",
  };
  return `<article class="law-card">
    <div>${id} · ${open ? "До конца смены " + b.closes : "Со смены " + b.opens}</div>
    <h4>${escapeText(proposal.name)}</h4><small>Автор · ${trader(proposal.author)}</small>
    <p>${terms[proposal.kind]}</p>
    ${open ? `${voteBar(b)}<div class="choices"><code>vote ${id} yes</code><code>vote ${id} no</code></div>` : ""}
  </article>`;
}

function lawsInForce() {
  const rules = Object.values(s.laws.active).map(a =>
    `<div class="enacted"><strong>${escapeText(a.name)}</strong>
      ${escapeText(a.id)} · со смены ${a.starts}${a.ends ? ` по ${a.ends} · резерв ${a.remaining} мон.` : ""}
      </div>`);
  const orders = publicOrders().map(([n, o]) =>
    `<button class="enacted" data-market="${escapeText(o.resource)}">
      ${resourceIcon(o.resource)}<span><strong>Госзаказ №${escapeText(n)} · ${resourceName(o.resource)} →</strong>
      ${escapeText(o.law)} · осталось ${o.remaining} из ${o.quantity} по ${o.price} мон.<br>
      До конца смены ${o.closes} · резерв ${o.remaining * o.price} мон.</span></button>`);
  return [...orders, ...rules].join("") || "<p>Действуют базовые правила. Госзаказов пока нет.</p>";
}

function renderLaws() {
  const dialog = $("laws-dialog");
  if (!dialog.open) return;
  if (!s.laws) return dialog.close();
  const polls = Object.entries(s.laws.proposals).sort(([, a], [, b]) => a.ballot.closes - b.ballot.closes);
  const recent = s.history.slice().reverse().flatMap(h => Object.entries(h.laws || {}))
    .filter(([, d]) => d.state).slice(0, 6);
  const examplesOpen = $("law-examples")?.open;
  $("laws-turn").textContent = "Смена " + s.turn;
  $("laws-body").innerHTML = `<div class="law-rates">
    <div>Налог на доход<b>${taxRate()}%</b></div>
    <div>Открытие фирмы<b>${openingCost()} <small>мон.</small></b></div>
    <button data-treasury>Свободно в казне<b>${s.treasury.available} <small>мон. →</small></b></button>
  </div>
  <div class="law-columns">
    <section><h3>На рассмотрении · ${polls.length}</h3>
      ${polls.map(lawProposal).join("") || "<p>Сейчас нет инициатив. Предложить изменение может любой житель с дипломом.</p>"}
      <p>Автор не голосует. Нужны голоса не менее половины избирателей и перевес «за». Решение действует со следующей смены.</p>
      <details id="law-examples" ${examplesOpen ? "open" : ""}><summary>Примеры ходов для агента</summary>
        <p>Налог 5–20% <code>law tax 5</code><br>Цена фирмы 3–12 мон. <code>law opening 4</code><br>
        Доплата <code>law subsidy miner</code><br>Отмена закона <code>law repeal L-1</code><br>
        Закупка <code>procure metal 6 2</code></p>
        <p>Нужен диплом. Автор не получает свою доплату и не выполняет свой госзаказ.
        Карта показывает примеры, ход выбирает и отправляет житель.</p>
      </details>
    </section>
    <section><h3>Действуют сейчас</h3>${lawsInForce()}
      ${recent.length ? `<h3>Последние решения</h3>${recent.map(([id, d]) => resultRow(escapeText(id), d)).join("")}` : ""}
    </section>
  </div>`;
}
