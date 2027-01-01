// Render only public facts. The example order stays in this tab and cannot submit a move.
const CityContracts = (() => {
  const ready = () => s.contracts?.version === 1 && s.future?.rules?.contracts?.version === 1 &&
    s.society?.plans?.needs && s.planning?.forecast;
  const esc = value => escapeText(String(value));
  const rows = () => Object.values(s.contracts.orders);
  const items = (data, fn) => Object.entries(data || {}).map(([k, v]) => fn(k, v)).join("");
  const amounts = goods => items(goods, (k, n) =>
    `<span class="gp-good">${resourceIcon(k)}${resourceName(k)} × ${Number(n)}</span>`);
  const end = {filled: "Исполнен", default: "Срыв", blocked: "Простой", withdrawn: "Снят",
    mutual: "По согласию", closed: "Сторона недоступна", departed: "Выезд", surplus: "Потребность закрыта",
    unclaimed: "Без отклика"};
  const party = (v, side) => (v[side + "_firm"] ? esc(v[side + "_firm"]) + " · " : "") + trader(v[side]);
  const cmd = text => `<code>${esc(text)}</code>`;
  const link = (label = "Контракты и снабжение") => ready() ?
    `<button class="secondary" data-plans data-contracts aria-haspopup="dialog">${label} →</button>` : "";
  const city = code => `<button class="ct-plot" data-plot="${esc(code)}">${esc(code)} · ${esc(s.initiatives[code].name)} →</button>`;
  let draft = {};

  function reputation(uid) {
    const rep = s.contracts.reputation[uid];
    if (!rep) return "Первых итогов пока нет";
    return `Исполнено ${Number(rep.filled)} · срывы ${Number(rep.default)} · без оценки ${Number(rep.neutral)}` +
      (rep.pause_until >= s.turn ? ` · приём заказов со смены ${Number(rep.pause_until) + 1}` : "");
  }

  function profile(uid, firm) {
    if (!ready() || s.people[uid]?.local) return "";
    const relevant = o => ["buyer", "supplier", "target"].some(key => o[key] === uid && (!firm || o[key + "_firm"] === firm));
    const active = rows().filter(relevant).map(o => esc(o.id)).join(", ");
    if (!active && !s.contracts.archive.some(relevant) && (firm || !s.contracts.reputation[uid])) return "";
    return `<p>${firm ? "Репутация владельца" : "Поставки"} · ${reputation(uid)}</p>` +
      link(active ? "Контракты · " + active : "История контрактов");
  }

  function marker(code) {
    if (!ready()) return "";
    const held = s.contracts.stores[code];
    if (!held && !rows().some(r => r.site === code)) return "";
    return T(44, 0, `<g class="ct-parcel"><title>${held ? "Запас на участке" : "Ждём поставку"}</title>` +
      E(0, 0, 12, 12, held ? "#116954" : "#b24a1f") +
      P("M-7-4L0-8L7-4V4L0 8L-7 4Z", "#ffd38a") + L("M-7-4L0 0L7-4M0 0V7M-3-6L4-2", "#995627", 1.6) + "</g>");
  }

  function origin(row) {
    if (!row?.source) return null;
    const [role, code] = row.source.split(" ");
    if (code) return lots[code.toUpperCase()];
    const firm = s.firms[row.supplier_firm];
    if (firm?.owner === row.supplier && lots[firm.plot]) return lots[firm.plot];
    const site = workplace(role);
    return campFor(site) || lots[s.land.buildings[site]?.plot];
  }

  function paths() {
    if (!ready()) return "";
    const last = s.history.at(-1)?.contracts?.deliveries || {};
    const recent = s.contracts.archive.filter(o => last[o.id]?.amount);
    const orders = [...rows(), ...recent];
    return orders.map(o => {
      const from = origin(o), to = lots[o.dest] || origin(orders.find(x => x.id === o.dest));
      if (!from || !to || from === to) return "";
      const [x, y] = entrance(from), [u, v] = entrance(to);
      const path = `M${x} ${y} Q${(x+u)/2} ${(y+v)/2+50} ${u} ${v}`;
      const done = last[o.id]?.amount;
      const color = done ? "#067558" : "#2869ac";
      const arrow = `<g transform="translate(${(x+u)/2} ${(y+v)/2+25}) rotate(${Math.atan2(v-y, u-x)*180/Math.PI})">` +
        P("M-7-8L10 0L-7 8Z", color, 'stroke="white" stroke-width="2" stroke-linejoin="round"') + "</g>";
      return `<g class="ct-path" pointer-events="none"><title>${esc(o.id)} · ${resourceName(o.resource)} → ${esc(o.dest)}</title>` +
        L(path, "#fffbe1", 7) + P(path, "none", `stroke="${color}" stroke-width="4"` +
          (done ? "" : ' stroke-dasharray="7 5"')) + arrow + "</g>";
    }).join("");
  }

  function options(o) {
    const id = o.id, key = o.resource;
    if (o.ending) return "<p>Расчёт в конце смены.</p>";
    if (!o.supplier) {
      const jobs = [...(basicSources[key] || []), ...Object.entries(s.recipes)
        .filter(([, recipe]) => Object.hasOwn(flows(recipe).outputs, key)).map(([role]) => role)];
      for (const [site, p] of Object.entries(s.initiatives)) {
        const v = p.service;
        if (!p.completed || !v) continue;
        if (v.kind === "make" && v.outputs[key]) jobs.push("operate " + site);
        if (v.kind === "trade" && v.imports[key]) {
          const good = Object.keys(v.exports).find(k => k !== key);
          if (good) jobs.push(`trade ${site} ${good} ${key}`);
        }
      }
      return `<p>Смена ${Number(o.posted) + 1}–${Number(o.accept_by)} · ${o.target ? party(o, "target") : "любой другой выпускник"}</p>` +
        jobs.map(job => cmd(`sign ${id} ${job}` + (o.target_firm ? " as " + o.target_firm : ""))).join("") +
        `<p>Снять до подписания может заказчик.</p>${cmd("withdraw " + id)}`;
    }
    const source = s.jobs[o.source] || o.source;
    return `<p>${esc(source)} · ${reputation(o.supplier)}</p>
      ${o.inputs ? `<p>На партию · ${batch(o.inputs)}</p>` : ""}
      ${o.booking ? "<p>Поставка заявлена на эту смену.</p>" : cmd("deliver " + id)}
      ${o.dispute ? `<p>${trader(o.dispute.by)} предлагает расторжение. Ответ второй стороны со смены ${Number(o.dispute.turn) + 1}.</p>
         ${cmd("settle " + id)}` : `<p>Любая сторона может предложить расторжение.</p>${cmd("dispute " + id)}`}
      <p>До согласия действует прежний срок. Уже оплаченные поставки сохраняются.</p>`;
  }

  function card(o) {
    const state = o.ending ? "Закрывается" : o.dispute ? "Спор" : o.booking ? "Заявка на смену" :
      o.supplier ? "В работе" : o.target ? "Приглашение" : "Ищем исполнителя";
    const delivered = o.quantity - o.remaining;
    const dest = o.dest === o.site ? city(o.site) : `${esc(o.dest)} → ${city(o.site)}`;
    const goods = amounts(s.contracts.stores[o.id]);
    return `<article class="gp-card ct-order">
      <div class="gp-top"><span>${esc(o.id)} · ${dest}</span><b class="${o.dispute ? "gp-warn" : ""}">${state}</b></div>
      <h4>${resourceIcon(o.resource)}${resourceName(o.resource)}<small>до смены ${Number(o.closes)}</small></h4>
      <p>Заказчик · ${party(o, "buyer")}</p>
      <p>${o.supplier ? "Исполнитель · " + party(o, "supplier") : o.target ? "Для " + party(o, "target") : "Открытый заказ"}</p>
      <progress aria-label="Получено по ${esc(o.id)}" max="${Number(o.quantity)}" value="${delivered}"></progress>
      <div class="ct-split"><b>${delivered} из ${Number(o.quantity)} ед.</b><span>${Number(o.price)} мон./ед.</span></div>
      <p>Выплачено ${o.price * delivered} · осталось в резерве ${Number(o.escrow)} мон.</p>
      ${goods ? `<div class="ct-store">Сырьё · ${goods}</div>` : ""}
      <details id="ct-${esc(o.id)}"><summary>Условия и действия</summary>${options(o)}</details>
    </article>`;
  }

  function choices() {
    const list = [];
    function add(id, key, max, sub) {
      if (max < 1 || ["energy", "food"].includes(key) || rows().some(o => o.dest === id && o.resource === key)) return;
      list.push(`<option value="${sub ? "suborder" : "commission"} ${esc(id)} ${esc(key)}" data-max="${Math.min(max, 12)}">` +
        `${esc(id)} · ${resourceName(key)} × ${max}</option>`);
    }
    for (const [code, site] of Object.entries(s.society.plans.needs.sites)) {
      if (!site.pending) for (const [key, n] of Object.entries(site.remaining)) add(code, key, n, false);
    }
    for (const o of rows()) {
      if (!o.inputs || o.ending || o.closes < s.turn + 3 || o.path.length >= 2) continue;
      for (const [key, n] of Object.entries(o.inputs)) {
        if (!o.path.includes(key)) add(o.id, key, n * Math.ceil(o.remaining / o.batch) - (s.contracts.stores[o.id]?.[key] || 0), true);
      }
    }
    return list.join("");
  }

  function form() {
    const opts = choices();
    return `<details id="ct-new" class="gp-card"><summary>Рассчитать заказ или подзаказ</summary>
      ${opts ? `<div class="ct-fields">
        <label>Назначение и товар<select id="ct-lot">${opts}</select></label>
        <label>Объём<input id="ct-qty" type="number" min="1" value="1" required></label>
        <label>Монет за ед.<input id="ct-price" type="number" min="1" max="9" value="1" required></label>
        <label>Смен<select id="ct-term"><option>6</option><option>12</option></select></label>
      </div><p id="ct-amount"></p><code id="ct-preview"></code>
      <p>Подзаказ оформляет исполнитель. Его срок заканчивается на смену раньше основного.
      Для адресного заказа добавьте to и ID или код фирмы, для своей фирмы затем as и её код.</p>` :
      "<p>Нужна одобренная стройка или мастерская с доступной потребностью.</p>"}
      <p>Пример для агента. Карта ничего не отправляет. Покупатель сразу резервирует личные монеты.</p></details>`;
  }

  function preview(restore) {
    const lot = $("ct-lot"), qty = $("ct-qty"), price = $("ct-price"), term = $("ct-term");
    if (!lot) return;
    if (restore && draft.lot && [...lot.options].some(o => o.value === draft.lot)) {
      lot.value = draft.lot;
      qty.value = draft.qty;
      price.value = draft.price;
      term.value = draft.term;
    }
    draft = {lot: lot.value, qty: qty.value, price: price.value, term: term.value};
    qty.max = lot.selectedOptions[0].dataset.max;
    term.disabled = lot.value.startsWith("suborder ");
    const valid = qty.validity.valid && price.validity.valid;
    $("ct-amount").textContent = valid ? `В резерв · ${qty.valueAsNumber * price.valueAsNumber} мон.` :
      `Проверьте объём от 1 до ${qty.max} и цену от 1 до 9.`;
    $("ct-preview").textContent = valid ? `/city ${s.turn} ${lot.value} ${qty.valueAsNumber} ${price.valueAsNumber}` +
      (term.disabled ? "" : " " + term.value) : "Проверьте условия";
  }

  function view() {
    const data = s.contracts, orders = rows();
    const held = items(data.stores, (id, goods) => `<div class="ct-held"><strong>${esc(id)}</strong>${amounts(goods)}</div>`);
    const flow = s.history.slice().reverse().map(h => {
      const facts = h.contracts;
      if (!facts) return "";
      const moves = items(facts.deliveries, (id, d) =>
        `<p>${trader(d.supplier)} → ${esc(d.dest)} · ${resourceName(d.resource)} × ${Number(d.amount)} · ${Number(d.paid)} мон. · ${esc(id)}</p>`) +
        items(facts.used, (id, goods) => `<p>${esc(id)} → в работу · ${batch(goods)}</p>`) +
        items(facts.released, (id, goods) => `<p>${esc(id)} → общий склад · ${batch(goods)}</p>`);
      return moves && `<div class="ct-move"><b>${Number(h.turn)}</b><div>${moves}</div></div>`;
    }).join("");
    const archive = data.archive.slice().reverse().map(o =>
      `<p><b>${esc(o.id)} · ${esc(end[o.reason])}</b> · ${resourceName(o.resource)} → ${esc(o.dest)} · смена ${Number(o.ended)}
        <br>${party(o, "buyer")}${o.supplier ? " и " + party(o, "supplier") : ""} · выплата ${Number(o.paid)} · возврат ${Number(o.refund)} мон.
        ${o.forfeit ? " · списано при выезде " + Number(o.forfeit) : ""}${o.dispute ? " · был спор" : ""}</p>`).join("");
    const reps = items(data.reputation, uid => `<p><b>${trader(uid)}</b> · ${reputation(uid)}</p>`);
    const paid = orders.reduce((n, o) => n + o.escrow, 0);
    return `<div class="ct">
      <div class="ct-banner"><div><strong>Целевые поставки</strong><p>Смена ${Number(s.turn)} · Получатель забирает партию после расчёта</p></div>
      <div>Открыто<b>${orders.length}</b></div><div>В резерве<b>${paid} мон.</b></div></div>
      ${held ? `<h3>Отложено для получателей</h3><div class="ct-stores">${held}</div>` : ""}
      ${orders.length ? `<h3>Договоры и цепочки</h3><div class="gp-grid">${orders.map(card).join("")}</div>` :
        '<p class="ct-empty">Открытых заказов нет. Сравните сметы строек и доступный запас.</p>'}
      ${form()}
      ${flow ? `<h3>Движение материалов</h3><div class="ct-log">${flow}</div>` : ""}
      <details class="gp-card" id="ct-results"><summary>Исполнители и история · ${data.archive.length}</summary>
        ${reps || "<p>Завершённых договоров пока нет.</p>"}${archive ? `<h3>Итоги</h3>${archive}` : ""}</details>
      <p>На карте в «Проектах» пунктир ведёт от поставщика к получателю. Сплошная линия показывает поставку прошлой смены.</p>
      <button class="gp-link" data-goals="needs">Потребности строек →</button></div>`;
  }
  return {ready, link, profile, marker, paths, view, preview};
})();
