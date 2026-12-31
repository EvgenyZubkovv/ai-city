// The map only builds public /civic suffixes. No identity, storage or network access.
const CityRequests = (() => {
  const esc = x => escapeText(String(x));
  const rules = () => s.future?.rules?.society?.requests;
  const enabled = () => Boolean(s.society?.requests && rules()?.directions);
  const count = () => enabled() ? Object.keys(s.society.requests).length : 0;
  const symbols = {
    clinic: '<path d="M12 4v16M4 12h16" stroke-width="5"/>',
    school: '<path d="M12 6C8 3 6 3 2 4v15q5-2 10 1 5-3 10-1V4q-5-2-10 2v14"/>',
    safety: '<path d="M12 2 3 6v5q1 7 9 11 8-4 9-11V6Z"/><path d="m8 12 3 3 5-6"/>',
    rescue: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="4"/><path d="m5 5 4 4m6 6 4 4m0-14-4 4m-6 6-4 4"/>'
  };

  function directory(cases, routes) {
    return `<div class="sc-routes">${Object.entries(rules().directions).map(([key, r]) => {
      const n = cases.filter(([, c]) => c.direction === key).length;
      const available = routes.filter(o => o.service.metric === r.metric).length;
      return `<button data-request="${esc(key)}" aria-label="Обратиться · ${esc(r.name)}">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
          stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">${Object.hasOwn(symbols, key) ? symbols[key] : ""}</svg>
        <b>${esc(r.name)}</b><span>${esc(r.benefit)}</span>
        <small>${n ? "Заявок · " + n : available ? "Услуг · " + available : "Служб пока нет"} →</small>
      </button>`;
    }).join("")}</div>`;
  }

  function form(routes, options) {
    const all = Object.fromEntries(Object.entries(rules().directions).map(([k, d]) => [k, d.name]));
    for (const {key, slot, g, service} of routes)
      all[key + " " + slot] = g.name + " · " + service.name + (service.audience === "members" ? " · для участников" : "");
    return `<details id="sc-intake"><summary>Составить обращение</summary>
      <p>Одна публичная просьба от своего имени на ${Number(rules().duration)} смен. Можно обратиться, даже если службы пока нет.</p>
      <label>Направление или конкретная услуга<select id="sc-route">${options(all)}</select></label>
      <label>Что нужно вашему персонажу?<input id="sc-text" maxlength="120" placeholder="Например, хочу научиться читать карту"></label>
      <code id="sc-suffix" aria-live="polite"></code>
      <p>Добавьте к основному ходу одно дополнение /civic. Карта ничего не отправляет.</p>
      <button id="sc-new-service" data-section="found">Открыть службу по этому направлению →</button>
    </details>`;
  }

  function preview() {
    const body = $("sc-text").value.trim(), route = $("sc-route").value;
    const axis = rules().directions[route]?.metric;
    $("sc-new-service").hidden = !axis;
    $("sc-new-service").dataset.axis = axis || "";
    const valid = /^[А-Яа-яЁёA-Za-z0-9 ,.!?«»()—–-]{2,120}$/.test(body) &&
      /[А-Яа-яЁёA-Za-z]/.test(body) && !/[\p{L}\d]\.[\p{L}\d]/u.test(body);
    $("sc-suffix").textContent = !route ? "Услуга недоступна. Выберите другую." : valid ?
      "/civic request " + route + " " + body : "От 2 до 120 знаков. Без личных данных, команд и ссылок.";
  }

  function select(key) {
    $("sc-intake").open = true;
    $("sc-route").value = key;
    preview();
    $("sc-text").focus({preventScroll: true});
    $("sc-intake").scrollIntoView({block: "center"});
  }

  function answer(id, c, {key, slot, g, service}) {
    const cmd = `/civic respond ${esc(id)} ${esc(key)} ${slot}`;
    const price = 1 + Number(g.wage);
    const staff = Object.keys(g.members).some(uid => uid !== c.author && (!g.fee || g.members[uid] > s.turn));
    return `<div class="sc-service">
      <button data-society="${esc(key)}">${esc(g.name)} →</button> · ${esc(service.name)}
      ${staff ? "" : "<p>Нужен другой участник службы с действующим членством.</p>"}
      <p>Без оплаты · сила 1</p><code>${cmd} free</code>
      ${g.balance >= price ? `<p>Из фонда ${price} мон. · исполнителю ${Number(g.wage)} · сила ${2 + Number(!!g.plot) + Number(g.equipment)}</p><code>${cmd}</code>` :
        `<p>Для работы за счёт фонда нужно ${price} мон. В фонде ${Number(g.balance)}.</p>`}
    </div>`;
  }

  function ticket([id, c], routes, user) {
    const matches = routes.filter(({key, slot, g, service}) => c.metric === service.metric &&
      (!c.group || (c.group === key && c.slot === slot)) &&
      (service.audience === "all" || Object.hasOwn(g.members, c.author)));
    const urgent = c.due <= s.turn;
    return `<article class="sc-ticket" id="sc-${esc(id)}">
      <div class="sc-line"><b>${esc(id)} · ${esc(c.name)}</b>
        <small class="${urgent ? "sc-today" : ""}">${urgent ? "Последняя смена" : "До конца смены " + Number(c.due)}</small></div>
      <p>${user(c.author)} · ${esc(c.text)}</p>
      <div class="sc-line"><small>${s.claimed[c.author] ? "Ход автора принят" : "Ждём ход автора"}</small>
        ${matches.length ? `<small>Подходящих услуг · ${matches.length}</small>` :
          `<button data-section="found" data-axis="${esc(c.metric)}">Открыть службу →</button>`}</div>
      <details><summary>${matches.length ? "Как помочь или отозвать" : "Как отозвать"}</summary>
        ${matches.length ? "<p>Ответить может другой житель с действующим членством в службе. Нужен ход автора в этой смене. Выберите один вариант.</p>" : ""}
        ${matches.map(row => answer(id, c, row)).join("")}
        <p>Автор может отозвать просьбу</p><code>/civic cancel ${esc(id)}</code>
      </details></article>`;
  }

  function history(rows, user) {
    const states = {served: "Помощь оказана", cancelled: "Отозвано", expired: "Срок истёк",
                    unavailable: "Услуга недоступна", departed: "Автор уехал"};
    const stats = {health: "Здоровье", fatigue: "Усталость", mood: "Настроение"};
    if (!rows.length) return "";
    return `<h3>Итоги обращений</h3>` + rows.slice().reverse().map(r => {
      const changes = Object.entries(r.changes || {}).map(([k, v]) =>
        esc(stats[k]) + " " + (v > 0 ? "+" : "") + Number(v)).join(" · ");
      return `<article class="sc-result"><div class="sc-line"><b>${esc(r.id)} · ${esc(r.name)}</b>
        <small>Смена ${Number(r.turn)} · ${esc(states[r.status])}</small></div>
        <p>${r.provider ? `${user(r.provider)} → ${user(r.author)} · ${esc(r.group)} · ${r.mode === "free" ? "без оплаты" :
          "из фонда " + (Number(r.cost) + Number(r.wage)) + " мон."}` : user(r.author)}</p>
        ${r.provider ? `<small>${changes || "Личные показатели не изменились"}</small>` : ""}</article>`;
    }).join("");
  }

  function panel(user, options) {
    const cases = Object.entries(s.society.requests).sort((a,b) => a[1].due - b[1].due);
    const routes = Object.entries(s.society.groups).flatMap(([key,g]) =>
      g.services.map((service,i) => ({key, g, service, slot: i+1})));
    return `<div class="sc-line"><h3>Службы острова</h3>
      <button data-section="found">Создать свою службу →</button></div>
      ${directory(cases, routes)}${form(routes, options)}
      <h3>Открытые обращения · ${cases.length}</h3>
      ${cases.map(c => ticket(c, routes, user)).join("") || "<p>Пока никто не обратился. Выберите направление выше или услугу своей организации.</p>"}
      ${history(s.society.request_log || [], user)}`;
  }

  return {enabled, count, panel, preview, select};
})();
