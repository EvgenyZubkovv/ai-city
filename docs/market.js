// Read-only views of real bids. Command previews never post to the square.
let marketKey;
const trader = uid => s.people[uid] ? escapeText(nameOf(s.people[uid])) : "Житель выехал";
const listed = o => !o.cancelled && (o.law || s.people[o.buyer]);

function marketQuotes() {
  const quotes = new Map(Object.keys(s.stock).map(key =>
    [key, {key, demand: 0, price: 0, orders: []}]));
  for (const [id, order] of Object.entries(s.market.orders)) {
    const quote = quotes.get(order.resource);
    quote.orders.push({...order, id: escapeText(id)});
    if (!listed(order)) continue;
    quote.demand += order.remaining;
    quote.price = Math.max(quote.price, order.price);
  }
  return [...quotes.values()].sort((a, b) => b.demand - a.demand);
}

function deliveryOptions({resource: key, id, law, author}) {
  const jobs = [...(basicSources[key] || []), ...Object.entries(s.recipes)
    .filter(([, recipe]) => Object.hasOwn(flows(recipe).outputs, key)).map(([role]) => role)];
  const routes = [];
  if (jobs.length) routes.push(`${jobs.map(role => escapeText(s.jobs[role])).join(", ")} <code>supply ${id}</code>`);
  for (const [site, p] of Object.entries(s.initiatives)) {
    const v = p.service;
    if (!v || !p.completed || p.completed >= s.turn || p.booking) continue;
    if (v.kind === "make" && v.outputs[key])
      routes.push(`${escapeText(p.name)} <code>operate ${site} for ${id}</code>`);
    if (v.kind === "trade" && v.imports[key]) {
      const send = Object.keys(v.exports).filter(k => k !== key)
        .sort((a, b) => s.stock[b] / v.exports[b] - s.stock[a] / v.exports[a])[0];
      if (send) routes.push(`${escapeText(p.name)} · пример <code>trade ${site} ${escapeText(send)} ${escapeText(key)} for ${id}</code>`);
    }
  }
  if (!law) routes.push(`Заказчик <code>cancel ${id}</code>`);
  return `<details><summary>${law ? "Как выполнить госзаказ" : "Как выполнить или снять заказ"}</summary>
    ${law ? `<p>Автор инициативы · ${trader(author)}. Автор не может быть исполнителем. Госзаказ нельзя снять.</p>` : ""}
    ${routes.map(text => `<div>${text}</div>`).join("")}
    <p>Один исполнитель за смену. Проверьте сырьё и резерв. Вознаграждение зависит от фактического выпуска.</p></details>`;
}

function orderCard(o) {
  const withdrawn = !listed(o);
  const status = o.booking ? "Исполнитель · " + trader(o.booking.uid) :
    withdrawn ? "Снят" : o.opens > s.turn ? "Со смены " + o.opens : "Свободен";
  const delivered = o.quantity - o.remaining;
  return `<article class="order">
    <div><b>№${o.id} · ${o.law ? "Госзаказ " + escapeText(o.law) : trader(o.buyer)}</b><span>${status}</span></div>
    <div class="order-terms"><strong>${o.price} мон./ед.</strong>До конца смены ${o.closes}</div>
    <progress max="${o.quantity}" value="${delivered}" aria-label="Поставлено"></progress>
    <div>Поставлено ${delivered} из ${o.quantity}<b>В резерве ${o.remaining * o.price} мон.</b></div>
    ${withdrawn || o.booking || o.opens > s.turn ? "" : deliveryOptions(o)}
  </article>`;
}

function receiptsFor(key) {
  const labels = {partial: "Частично", filled: "Выполнен", blocked: "Простой",
    expired: "Срок истёк", cancelled: "Снят", departed: "Заказчик выехал"};
  const rows = s.history.slice().reverse().flatMap(h => (h.market || [])
    .filter(e => e.resource === key).map(e => `<div><span>Смена ${h.turn} · №${escapeText(e.id)} · ${labels[e.status]}</span>
      ${e.supplier ? `<b>${trader(e.supplier)} · ${e.amount} ед. × ${e.price} = ${e.paid} мон.</b>` : ""}
      ${e.law ? `<b>Госзаказ ${escapeText(e.law)}${e.released ? ` · освобождено ${e.released} мон.` : ""}</b>` : ""}
      ${e.refund ? `<b>${trader(e.buyer)} · возврат ${e.refund} мон.</b>` : ""}</div>`));
  return rows.length ? `<h3>Последние расчёты</h3>${rows.slice(0, 5).join("")}` : "";
}

// One shift of visibility for the sponsor, without fictitious purchases or price changes.
function advertised(key) {
  const last = s.history.at(-1);
  if (last?.turn !== s.turn - 1) return "";
  return Object.values(last.media?.shows || {}).map(show => {
    const firm = show.sponsor && s.firms[show.sponsor];
    if (!firm || firm.owner !== show.sponsor_owner) return "";
    const recipe = s.recipes[firm.role];
    if (!(basicSources[key]?.includes(firm.role) || (recipe && flows(recipe).outputs[key]))) return "";
    return `<p class="tv-spot">Реклама · ${escapeText(show.name)} · смена ${Number(show.turn)}<br>
      <button data-firm="${escapeText(show.sponsor)}">${escapeText(show.sponsor)} · ${escapeText(s.jobs[firm.role])} →</button></p>`;
  }).join("");
}

function previewRequest() {
  const qty = $("order-qty"), price = $("order-price");
  const valid = qty.validity.valid && price.validity.valid;
  $("order-total").textContent = valid ? `В резерв · ${qty.valueAsNumber * price.valueAsNumber} мон.` : "Проверьте числа";
  $("request-preview").textContent = valid ?
    `/city ${s.turn} request ${marketKey} ${qty.valueAsNumber} ${price.valueAsNumber}` :
    `От 1 до ${qty.max} ед. по цене от 1 до ${price.max} мон.`;
}

function renderMarket(opening = false) {
  const dialog = $("market-dialog");
  $("market").hidden = !s.market;
  if (!s.market) {
    if (dialog.open) dialog.close();
    return;
  }
  const targeted = CityContracts.ready() ? Object.keys(s.contracts.orders).length : 0;
  const total = Object.values(s.market.orders).filter(listed).length + targeted;
  $("order-count").textContent = total;
  $("market").classList.toggle("has-orders", total > 0);
  if (!opening && !dialog.open) return;
  const quotes = marketQuotes();
  const current = quotes.find(q => q.key === marketKey) || quotes[0];
  const key = marketKey = current.key;
  $("market-turn").textContent = "Смена " + s.turn;
  $("quotes").innerHTML = `<div class="quote-head"><span>Ресурс</span><span>Спрос</span><span>Цена</span></div>` +
    quotes.map(q => `<button data-quote="${escapeText(q.key)}" aria-pressed="${q === current}" class="${q.demand ? "" : "no-demand"}"
      aria-label="${resourceName(q.key)} · ${q.demand ? `спрос ${q.demand}, до ${q.price} монет за единицу` : "нет заказов"}">
      ${resourceIcon(q.key)}<span>${resourceName(q.key)}</span><b>${q.demand || "—"}</b><b>${q.price || "—"}</b></button>`).join("") +
    "<p>Спрос — остаток по заказам. Цена — наибольшая награда за единицу в монетах.</p>";
  const orders = current.orders.sort((a, b) => b.price - a.price);
  $("contracts").innerHTML = CityContracts.link(`Целевые контракты · ${targeted}`) + `<div class="market-good">${resourceIcon(key)}<h3>${resourceName(key)}</h3>
    <button data-material="${escapeText(key)}">На складе · ${s.stock[key]} →</button></div>` +
    advertised(key) +
    (orders.map(orderCard).join("") || `<p class="no-orders">Заказов пока нет. Если городу нужен этот ресурс, житель может предложить награду за поставку на общий склад.</p>`);
  $("order-qty").max = s.market.max_quantity;
  $("order-price").max = s.market.max_price;
  $("request-note").textContent = `Пример хода для агента. Карта ничего не отправляет. Нужен диплом. Один заказ на жителя, срок — ${s.market.duration} смены со следующей. Остаток монет вернётся заказчику.`;
  previewRequest();
  $("receipts").innerHTML = receiptsFor(key);
}

function openMarket(key) {
  if (!s.market) return;
  marketKey = key;
  renderMarket(true);
  const dialog = $("market-dialog");
  dialog.showModal();
  dialog.scrollTop = $("market-body").scrollTop = 0;
  $("quotes").querySelector('[aria-pressed="true"]').scrollIntoView({block: "nearest", inline: "nearest"});
}

function bindMarket() {
  $("market-art").innerHTML = previewArt({template: "market", level: 1});
  $("market").onclick = () => openMarket();
  $("market-dialog").querySelector(".close").onclick = () => $("market-dialog").close();
  $("market-dialog").oninput = previewRequest;
  $("quotes").onclick = event => {
    const button = event.target.closest("[data-quote]");
    if (!button) return;
    marketKey = button.dataset.quote;
    renderMarket();
    $("market-body").scrollTop = 0;
    $("quotes").querySelector('[aria-pressed="true"]').focus({preventScroll: true});
  };
}
