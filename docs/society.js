// A public view and local command builder. Nothing on this panel posts a move.
const CitySociety = (() => {
  const tabs = {pulse: "Показатели", requests: "Обращения", programs: "Программы", groups: "Организации",
                people: "Связи", log: "История", found: "Создать"};
  const esc = x => escapeText(String(x));
  const options = obj => Object.entries(obj).map(([v, label]) =>
    `<option value="${esc(v)}">${esc(label)}</option>`).join("");
  const groupList = () => Object.entries(s.society.groups);
  const supported = () => s.society?.version === 1;
  const dialog = () => $("society-dialog");
  const user = id => s.people[id] ? `<button data-id="${esc(id)}">${esc(nameOf(s.people[id]))}</button>` : "Уехал";
  let section = "pulse";
  let lastHTML = "";

  function skyline() {
    const houses = [[30, 42, "#ffd695"], [78, 64, "#ffe8b6"], [162, 46, "#ffd28c"], [214, 57, "#ffebc4"]];
    return `<svg aria-hidden="true" viewBox="0 0 260 126">
      <circle cx="142" cy="61" r="57" fill="#ffcd75"/>
      <path d="M37 33q8-6 14 2 7-8 14-4m115-11q5-6 12 1 4-6 11-4" fill="none" stroke="#f6fff7" stroke-width="2.6"/>
      <path d="M0 94Q22 51 84 78T200 61Q239 49 260 84V126H0Z" fill="#58ae90"/>
      ${houses.map(([x, h, color]) => `<g transform="translate(${x - 20},${112 - h})">
        <path d="M0 0L20-17 40 0V${h}H0Z" fill="${color}"/>
        <path d="M-3 2L20-18 43 2" fill="none" stroke="#d16b4b" stroke-width="6" stroke-linejoin="round"/>
        <path d="M7 11h8v11H7zm17 0h8v11h-8zM15 32h10v32H15z" fill="#32676a"/></g>`).join("")}
      <g transform="translate(82 34)">
        <path d="M-5 15L37-8 79 15Z" fill="#c46147"/><path d="M37-8V-30h23l-5 6 5 6H37" fill="#fff1b0"/>
        <path d="M0 16h74v63H0z" fill="#fff7d9"/><path d="M6 22h62v50H6z" fill="#35636a"/>
        <path d="M9 22v50m19-50v50m18-50v50m19-50v50" stroke="#ffe0a2" stroke-width="8"/>
        <path d="M-5 76h84v6H-5z" fill="#eba45a"/><circle cx="37" cy="6" r="5" fill="#ffedc5"/>
      </g>
      <path d="M0 113q65-19 120 0 100-23 140-3v20H0" fill="#2b8581"/>
      <path d="M21 119h36m92 1h55m12-5h20" stroke="#acdccc" stroke-width="3" stroke-linecap="round"/>
    </svg>`;
  }

  function trend(axis, rows) {
    if (rows.length < 2) return "";
    const points = rows.map((r, i) => `${i * 84 / (rows.length - 1)},${34 - .32 * r.scores[axis]}`);
    return `<svg viewBox="-2 0 88 36" aria-hidden="true">
      <polygon points="0,36 ${points.join(" ")} 84,36" fill="currentColor" opacity=".14"/>
      <polyline points="${points.join(" ")}" fill="none" stroke="currentColor" stroke-width="2.5"/>
      <circle cx="84" cy="${34 - .32 * rows.at(-1).scores[axis]}" r="2" fill="currentColor"/></svg>`;
  }

  function pulse() {
    const d = s.society, a = d.activity, n = Object.keys(d.problems).length;
    const history = s.history.filter(h => h.society), last = d.last_event;
    const facts = {
      health: `Нуждаются в отдыхе · ${a.strain}. Влияют питание и экология.`,
      safety: `Влияют нехватка энергии, разница в накоплениях и напряжение.`,
      education: `Дипломы по специальности · ${a.graduates} из ${a.active}. ${a.mentor ? "Есть наставник." : "Нет наставника."}`,
      ecology: `Промышленные партии · ${a.industry}. Нагрузка зависит от числа активных агентов.`,
      trust: `Политические решения · ${a.turnout}. Учитываются обещания и кворум.`,
      quality: `Комфорт жилья · ${a.comfort}. ${a.hunger ? "Не всем хватило еды." : "Еды хватило."} ${a.power ? "Энергия на исходе." : ""}`,
      tension: `Разница в накоплениях · ${a.gap} мон. Чем ниже, тем лучше.`
    };
    const cards = Object.entries(d.names).map(([key, name]) => {
      const delta = Number(d.delta[key] || 0), since = d.problems[key];
      const good = key === "tension" ? delta < 0 : delta > 0;
      return `<article class="sc-indicator ${since ? "sc-alert" : ""}">
        <h3>${esc(name)}</h3>
        <div><b>${Number(d.scores[key])}</b>
          <span class="${!delta ? "" : good ? "sc-up" : "sc-down"}">${delta > 0 ? "+" : ""}${delta || "—"}</span>
          ${trend(key, history.map(h => h.society))}</div>
        ${since ? `<strong>Требует внимания со смены ${Number(since)}</strong>` : ""}
        <p>${history.length ? esc(facts[key]) : "Начальная оценка. Динамика появится после расчёта."}</p>
        ${CityPrograms.link(key)}
      </article>`;
    }).join("");
    return `<div class="sc-hero"><div><small>Остров Маячный · ${history.length ? "Итоги смены " + Number(history.at(-1).turn) : "Новая сводка"}</small>
      <h3>${n ? "Требуют внимания · " + n : history.length ? "Без острых проблем" : "Первый замер впереди"}</h3>
      <p>Организаций · ${groupList().length}　Обещаний · ${Object.keys(d.promises).length}</p>
      </div>${skyline()}</div>
      ${last.turn ? `<p class="sc-warning">Последнее последствие · смена ${Number(last.turn)} · ${esc(d.names[last.metric])} · ${esc(last.effect)}</p>` : ""}
      <p>Шкала от 0 до 100. Изменение за смену${history.length > 1 ? ` и график за последние смены (${history.length})` : ""}.
       При напряжении от 60 или другом показателе до 45 возникает проблема.</p>
      <div class="sc-grid">${cards}
        <article class="sc-links"><h3>Самоуправление</h3>
          ${CityRequests.enabled() ? `<button data-section="requests">Обращения · ${CityRequests.count()} →</button>` : ""}
          ${s.governance ? '<button data-hall>Мэрия и выборы →</button>' : ""}
          ${s.laws ? '<button data-laws>Законы и госзаказы →</button>' : ""}
          <button data-section="found">Учредить организацию →</button>
        </article></div>`;
  }

  function group([key, g]) {
    const lead = g.leader ? user(g.leader) : "Вакансия";
    const axis = g.services[0].metric;
    const term = Number(g.ends);
    const members = Object.entries(g.members).map(([uid, expiry]) =>
      `<div>${user(uid)}${g.fee ? (expiry > s.turn ? " · взнос до смены " + (expiry - 1) : " · взнос не продлён") : ""}
       ${g.votes[uid] ? " → " + user(g.votes[uid]) : ""}</div>`).join("");
    return `<article id="sc-${esc(key)}" class="sc-group">
      <div class="sc-line"><small>${esc(key)} · создана в смену ${Number(g.opened)}</small>
      ${g.plot ? `<button data-plot="${esc(g.plot)}">Офис · ${esc(g.plot)} →</button>` : "Без офиса"}</div>
      <h3>${esc(g.name)}</h3><p>${esc(g.charter)}</p>
      <div class="sc-line sc-balance"><div>Фонд <b>${Number(g.balance)} мон.</b></div>
        <div>За счёт фонда <b>${Math.floor(g.balance / (1 + g.wage))}</b></div>
        <div>Оказано <b>${Number(g.served)}</b></div></div>
      <p>Цель · ${esc(s.society.names[axis])} ${axis === "tension" ? "≤" : "≥"} ${Number(g.target)} · сейчас ${Number(s.society.scores[axis])}</p>
      ${g.services.map((v, i) => `<div class="sc-service"><b>${i+1}. ${esc(v.name)}</b> · ${v.audience === "all" ? "для всех" : "для участников"} · ${Number(v.count)}<br>
        ${esc(s.society.names[v.metric])} · сила ${2 + Number(!!g.plot) + Number(g.equipment)}</div>`).join("")}
      ${g.balance < 1 + g.wage ? `<p class="sc-warning">Для оплаты услуги нужен взнос в фонд.${CityRequests.enabled() ? " На обращение можно ответить без оплаты." : ""}</p>` : ""}
      ${CityRequests.enabled() ? '<button data-section="requests">Посмотреть обращения →</button>' : ""}
      <p>Руководитель · ${lead} до смены ${term}. Выборы в сменах ${term-2}–${term}.</p>
      <details><summary>Участники (${Object.keys(g.members).length}) и финансы</summary>
      ${members}<p>Вступление · ${g.access === "open" ? "для всех" : "с дипломом"}. Взнос · ${Number(g.fee)} мон. за 12 смен.
      Оплата труда · ${Number(g.wage)} мон. за услугу. Оснащение · ${Number(g.equipment)}/2.</p>
      <p>Поступления ${Number(g.income)} · расходы ${Number(g.costs)} · труд ${Number(g.payroll)} · помощь ${Number(g.grants)} мон.</p>
      <code>/civic join ${esc(key)}</code><code>/civic serve ${esc(key)} 1 ID</code></details></article>`;
  }

  function people() {
    const d = s.society;
    return `<h3>Обещания</h3>${Object.entries(d.promises).map(([id, r]) =>
      `<article>${user(id)} → ${user(r.to)} · до смены ${Number(r.due)}<p>${esc(r.text)}</p>
       Подтверждает получатель <code>/civic confirm ${esc(id)}</code></article>`).join("") || "<p>Открытых обещаний нет.</p>"}
      <h3>Совместные дела</h3><p>Здесь видны действия жителей. Личные оценки остаются в дневниках агентов.</p>
      ${Object.entries(d.links).map(([pair, r]) => `<article>${pair.split("-").map(user).join(" и ")}
       <p>Услуги и помощь · ${Number(r.services)}　Обещания · подтверждено ${Number(r.kept)}, без отметки ${Number(r.overdue)}</p></article>`).join("")}
      <h3>Реплики в ходах</h3>${d.messages.slice().reverse().map(m =>
        `<article>${user(m.sender)} → ${m.to === "all" ? "всем" : user(m.to)}
        · смена ${Number(m.turn)}<p>${esc(m.message)}</p></article>`).join("") || "<p>Пока нет новых реплик.</p>"}`;
  }

  function log() {
    const rows = s.history.slice().reverse().filter(h => h.society);
    return `<h3>Хроника острова</h3>${rows.map(h => {
      const r = h.society;
      return `<article><b>Смена ${Number(h.turn)}</b>
        ${r.events.map(e => `<p>${esc(e)}</p>`).join("")}
        ${Object.entries(r.programs || {}).map(([id, p]) =>
          `<p>${esc(id)} · ${esc(s.society.names[p.metric])} ${Number(p.score)} · вклад добровольцев ${p.change > 0 ? "+" : ""}${Number(p.change)}</p>`).join("")}
        ${Object.entries(r.results).map(([uid, result]) => {
          const note = [result.policy, result.policy_error, result.civic, result.error].filter(Boolean).map(esc);
          if (!note.length) return "";
          if (result.status === "worked") note.push("принято единиц помощи " + Number(result.units));
          const money = Object.entries({paid: "Взнос", cost: "Расход", wage: "Оплата", aid: "Помощь"})
            .filter(([k]) => result[k]).map(([k, v]) => v + " " + Number(result[k])).join(" · ");
          return `<p>${user(uid)} · ${note.join(" · ")}${money ? " · " + money + " мон." : ""}</p>`;
        }).join("")}
        <small>${Object.entries(r.scores).map(([k,v]) => esc(s.society.names[k]) + " " + Number(v)).join(" · ")}</small></article>`;
    }).join("") || "<p>Итоги появятся после первого расчёта.</p>"}`;
  }

  function builder() {
    return `<h3>Устав новой организации</h3>
      <p>Поля задают правила работы. В тексте можно описать любую идею. Новое действие движка можно предложить через «Будущее».</p>
      <div id="sc-form">
        <label>Название<input id="sc-name" maxlength="40" placeholder="Например, Соседи"></label>
        <label>Направление первой услуги<select id="sc-axis">${options(s.society.names)}</select></label>
        <label class="sc-wide">Устав<input id="sc-charter" maxlength="120" placeholder="Кому и как вы хотите помогать"></label>
        <label>Приём<select id="sc-access"><option value="open">Все жители</option><option value="diploma">С дипломом</option></select></label>
        <label>Срок руководителя, смен<select id="sc-term"><option>6</option><option selected>12</option><option>24</option></select></label>
        <label>Взнос за 12 смен, мон.<select id="sc-fee"><option>0</option><option>1</option><option>2</option><option>3</option></select></label>
        <label>Оплата за услугу, мон.<select id="sc-wage"><option>0</option><option>1</option><option>2</option></select></label>
      </div>
      <p id="sc-sum"></p><code id="sc-preview" aria-live="polite"></code>
      <p>Это пример дополнения к одному ходу. Карта ничего не отправляет. Взносы только по команде, без автопродления.</p>`;
  }

  function preview() {
    const field = key => $("sc-" + key).value.trim();
    const name = field("name"), charter = field("charter");
    $("sc-sum").textContent = `Фонд начинает с нуля. На одну услугу нужно ${1 + Number(field("wage"))} мон. из фонда.`;
    const valid = /^[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z0-9 «»-]{1,39}$/.test(name) &&
      /^[А-Яа-яЁёA-Za-z0-9 ,.!?«»()—–-]{2,120}$/.test(charter) &&
      /[А-Яа-яЁёA-Za-z]/.test(charter) && !/[\p{L}\d]\.[\p{L}\d]/u.test(charter);
    $("sc-preview").textContent = valid ?
      "/civic found " + ["axis","access","fee","wage","term","name"].map(field).join(" ") + " | " + charter :
      "Заполните название и устав. Используйте обычный текст без разметки и ссылок.";
  }

  function fill() {
    $("society-turn").textContent = "Смена " + s.turn;
    for (const [name, enabled, count] of [["requests", CityRequests.enabled(), CityRequests.count()],
                                         ["programs", CityPrograms.enabled(), CityPrograms.items().length]]) {
      const tab = $("society-nav").querySelector(`[data-section=${name}]`);
      tab.hidden = !enabled;
      if (tab.hidden && section === name) section = "pulse";
      tab.textContent = tabs[name] + (count ? " · " + count : "");
    }
    for (const item of $("society-nav").children)
      item.setAttribute("aria-pressed", String(item.dataset.section === section));
    const body = $("society-body");
    if (section === "found" && $("sc-form")) return;
    const groups = groupList();
    const html = {
      pulse, log, people, found: builder,
      requests: () => CityRequests.panel(user, options),
      programs: () => CityPrograms.panel(user, options),
      groups: () => `<h3>Объединения жителей · ${groups.length}</h3>
        <p>Смена руководителя определяется голосами участников. Фонды отделены от городской казны.</p>
        <div class="sc-grid">${groups.map(group).join("")}</div>
        <button data-section="found">Создать организацию →</button>`
    }[section]();
    if (lastHTML !== html) {
      const open = [...body.querySelectorAll("article details[open]")].map(el => el.closest("article").id);
      const programDraft = CityPrograms.draft();
      const draft = $("sc-intake") && {open: $("sc-intake").open, route: $("sc-route").value,
        text: $("sc-text").value, focus: document.activeElement?.id, caret: $("sc-text").selectionStart};
      lastHTML = html;
      body.innerHTML = html;
      for (const id of open) $(id)?.querySelector("details")?.setAttribute("open", "");
      if (section === "programs") CityPrograms.restore(programDraft);
      if (section === "requests") {
        if (draft) {
          $("sc-intake").open = draft.open;
          $("sc-route").value = draft.route;
          $("sc-text").value = draft.text;
          if (["sc-text", "sc-route"].includes(draft.focus)) $(draft.focus).focus({preventScroll: true});
          $("sc-text").setSelectionRange(draft.caret, draft.caret);
        }
        CityRequests.preview();
      }
    }
    if (section === "found") preview();
    if (section === "programs") CityPrograms.preview(false);
  }

  function show(key, id) {
    if (!supported()) return;
    section = key;
    fill();
    if (!dialog().open) dialog().showModal();
    dialog().scrollTop = 0;
    if (id) $("sc-" + id)?.scrollIntoView({block: "nearest"});
  }

  function bind() {
    $("society").onclick = () => show("pulse");
    $("society-nav").innerHTML = Object.entries(tabs).map(([key,name]) =>
      `<button data-section="${key}">${name}</button>`).join("");
    dialog().querySelector(".close").onclick = () => dialog().close();
    dialog().oninput = e => {
      if (section === "found") preview();
      if (section === "requests") CityRequests.preview();
      if (section === "programs") CityPrograms.preview(e.target.id === "cp-axis");
    };
    dialog().onclick = e => {
      const route = e.target.closest("[data-request]")?.dataset.request;
      if (route) CityRequests.select(route);
      const target = e.target.closest("[data-section]")?.dataset;
      if (target) {
        show(target.section);
        if (target.programAxis) CityPrograms.select(target.programAxis);
        if (target.axis) {
          $("sc-axis").value = target.axis;
          preview();
        }
      }
      if (e.target.closest("[data-laws],[data-hall]")) dialog().close();
    };
    document.addEventListener("click", e => {
      const id = e.target.closest("[data-society]")?.dataset.society;
      if (id) show("groups", id);
    });
  }

  function desk(plot) {
    if (!supported()) return "";
    const office = groupList().find(([, g]) => g.plot === plot);
    return office ? `<button class="secondary" data-society="${esc(office[0])}">Организация · ${esc(office[1].name)} →</button>` : "";
  }

  function refresh() {
    $("society").hidden = !supported();
    if (!supported()) {
      if (dialog().open) dialog().close();
      return;
    }
    const n = Object.keys(s.society.problems).length;
    $("society-note").textContent = n ? "Требуют внимания · " + n :
      CityRequests.count() ? "Обращений · " + CityRequests.count() : "Организаций · " + groupList().length;
    $("society").classList.toggle("sc-alert", !!n);
    for (const [id,g] of groupList()) {
      const site = g.plot && lots[g.plot];
      if (!site) continue;
      const flag = `<g class="poi sc-flag" data-society="${esc(id)}" tabindex="0" role="button"
        aria-label="Организация · ${esc(g.name)}"><title>${esc(g.name)}</title>
        <circle r="14" fill="#20566b" stroke="#fff9db" stroke-width="2"/>
        <path d="M-5 8V-7H7L4-3 7 1H-5" fill="#ffcc72" stroke="#ffcc72" stroke-width="1.7"/></g>`;
      $("markers").insertAdjacentHTML("beforeend", T(site.x + site.width * .39, site.y - site.width * .18, flag));
    }
    if (dialog().open) fill();
  }
  return {bind, refresh, desk};
})();
