// The map displays proposed terms and previews trades. It never submits an order.
function serviceSummary(p) {
  if (!p.service) return "";
  const v = p.service;
  const text = v.kind === "trade" ? "Морская торговля" : batch(v.inputs) + " → " + batch(v.outputs);
  return `<span class="service-label">${text}</span>`;
}

function designExamples(code, coast) {
  const rules = s.construction.services;
  if (!rules) return "";
  const port = rules.port;
  const example = s.resources.tools && s.resources.metal ?
    "wood:2,metal:1 tools:2 Артель" : "wood:2 food:3 Коптильня";
  return `${coast ? `<div class="plan">${previewArt(port)}<div><b>${escapeText(port.name)}</b>
    <p>Один обмен за смену · +1 место для рыбака</p></div></div>
    <code class="project-command">design ${code} port</code>` : ""}
    <div class="eyebrow">Свой проект</div>
    <p>Выберите профессию, сырьё, продукцию и название. Город проверит стоимость партии перед голосованием.</p>
    <code class="project-command">design ${code} make builder ${example}</code>
    <details class="weights"><summary>Стоимость ресурсов</summary>
      <p>Стоимость выпуска не выше затрат. До трёх видов сырья и двух видов продукции, до ${rules.max_output} единиц на выходе.</p>
      ${Object.entries(rules.values).map(([k, n]) =>
        `<div>${resourceName(k)} · ${escapeText(k)} <b>${n}</b></div>`).join("")}
    </details>`;
}

function operationPreview(inputs, outputs, command) {
  const short = Object.entries(inputs).some(([k, n]) => s.stock[k] < n);
  return `<div class="formula">${goods(inputs, true)}<span class="to">→</span>${goods(outputs, false)}</div>
    ${short ? '<small class="short">Сейчас на складе не хватает сырья</small>' : ""}
    ${command ? `<code class="project-command">${escapeText(command)}</code>` : ""}`;
}

function tradePreview(code, service, send, receive, ready) {
  const inputs = {[send]: service.exports[send]}, outputs = {[receive]: service.imports[receive]};
  const m = s.governance?.mayor;
  const warning = m?.reserve && m.resource === send ?
    `<p>После вывоза должно остаться не меньше ${m.reserve} ед. · защита мэрии</p>` : "";
  return operationPreview(inputs, outputs, ready && `trade ${code} ${send} ${receive}`) + warning;
}

function tradePicker(code, p) {
  const v = p.service;
  const send = Object.keys(v.exports)[0];
  const receive = Object.hasOwn(v.imports, "ore") && send !== "ore" ?
    "ore" : Object.keys(v.imports).find(k => k !== send);
  const menu = (title, items, current) => `<label>${title}<select>${Object.keys(items).map(k =>
    `<option value="${escapeText(k)}"${k === current ? " selected" : ""}>${resourceName(k)}</option>`
  ).join("")}</select></label>`;
  return `<div class="trade-picker" data-port="${code}">
      ${menu("Отдаём", v.exports, send)}${menu("Получаем", v.imports, receive)}</div>
    <div aria-live="polite">${tradePreview(code, v, send, receive, p.completed)}</div>`;
}

document.addEventListener("change", event => {
  const picker = event.target.closest(".trade-picker");
  if (!picker) return;
  const code = picker.dataset.port;
  const p = s.initiatives[code];
  const [send, receive] = picker.querySelectorAll("select");
  if (send.value === receive.value) {
    const other = event.target === send ? receive : send;
    other.value = [...other.options].find(o => o.value !== event.target.value).value;
  }
  picker.nextElementSibling.innerHTML = tradePreview(code, p.service, send.value, receive.value, p.completed);
});

function serviceDetails(code, p) {
  const v = p.service;
  if (!v) return "";
  const trade = v.kind === "trade";
  const booking = p.booking;
  const last = s.history.at(-1);
  const report = last?.services?.[code];
  const result = report && (report.blocked ? "Простой · " + escapeText(report.blocked) :
    batch(report.used) + " → " + batch(report.made));
  const status = !p.completed ? "После открытия" : booking ? "Занято" : "Свободно";
  const terms = booking ?
    `<p>Заявка · @${escapeText(s.people[booking.uid].name)}</p>${operationPreview(booking.inputs, booking.outputs)}` :
    trade ? tradePicker(code, p) : operationPreview(v.inputs, v.outputs, p.completed && `operate ${code}`);
  return `<section class="facility">
    <div class="service-top"><b>${trade ? "Торговый рейс" : "Рецепт здания"}</b><span>${status}</span></div>
    ${terms}
    <p>Раз за смену · ${v.pay} монеты за успех. Город проверит запас после строек и оставит резерв еды и энергии.</p>
    ${result ? `<div class="service-history"><b>Смена ${last.turn}</b> · ${result}</div>` : ""}
  </section>`;
}

function facilityLinks(key, last) {
  const rows = [];
  for (const [code, p] of Object.entries(s.initiatives || {})) {
    if (!p.completed || !p.service) continue;
    const v = p.service;
    const trade = v.kind === "trade";
    const make = (trade ? v.imports : v.outputs)[key];
    if (!make) continue;
    const note = trade ? "ввоз" : "выпуск";
    rows.push(`<button data-plot="${escapeText(code)}">${escapeText(p.name)} · ${note} ${make} →</button>`);
    const n = last?.services?.[code]?.made[key];
    if (n) rows.push(`<p>Смена ${last.turn} · ${escapeText(code)} · ${resourceName(key)} +${n}</p>`);
  }
  return rows.length ? `<h4>Поставки от жителей</h4><div class="uses">${rows.join("")}</div>` : "";
}
