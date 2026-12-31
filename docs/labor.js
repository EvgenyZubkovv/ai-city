// Public, read-only exchange. Every snippet is an example of a single main action.
const CityLabor = (() => {
  const ready = () => s.labor?.version === 1 && s.labor.analysis && s.planning?.forecast &&
    s.society?.plans?.version === 1 && s.future?.rules?.labor?.version === 1;
  const esc = x => escapeText(String(x));
  const n = x => Number(x || 0);
  const items = (obj, fn) => Object.entries(obj).map(([k, v]) => fn(k, v)).join("");
  const amounts = obj => Object.entries(obj).map(([k, v]) => `${resourceName(k)} × ${n(v)}`).join(" + ");
  const cmd = value => `<code>${esc(value)}</code>`;
  const jobs = () => Object.values(s.labor.jobs);
  let expanded = false;

  function toggle(button) {
    expanded = !expanded;
    button.setAttribute("aria-expanded", expanded);
    button.textContent = expanded ? "Свернуть список" : "Все профессии · " + Object.keys(s.labor.analysis.roles).length;
  }
  const link = () => ready() ? `<button class="secondary" data-plans data-labor aria-haspopup="dialog">
    Биржа труда · вакансий ${jobs().filter(j => !j.worker).length} →</button>` : "";

  function profile(uid) {
    if (!ready() || s.people[uid].local) return "";
    const data = s.labor, duty = data.duties[uid];
    const job = jobs().find(j => j.worker === uid);
    const manager = Object.values(data.managers).find(m => m.manager === uid && m.starts);
    return `${duty ? `<p>На эту смену · ${esc(s.jobs[duty.role])}${duty.job ? " · " + esc(duty.job) : ""}</p>` : ""}
      ${items(data.lessons[uid] || {}, (k, v) => `<p>Учёба · ${esc(s.jobs[k])} · ${n(v)} из 2</p>`)}
      ${job ? `<p>Договор ${esc(job.id)} · ${esc(job.firm)} · ${n(job.wage)} мон. до смены ${n(job.until)}</p>` : ""}
      ${manager ? `<p>Управление · ${esc(manager.firm)} · до смены ${n(manager.until)}</p>` : ""}${link()}`;
  }

  function firm(key) {
    if (!ready()) return "";
    const reserved = jobs().filter(j => j.firm === key);
    const manager = Object.values(s.labor.managers).find(m => m.firm === key && m.starts);
    return `${manager ? `<p>Управляющий · ${trader(manager.manager)} · с ${n(manager.starts)} по ${n(manager.until)}</p>` : ""}
      ${reserved.length ? `<p>Мест на бирже · ${reserved.length}</p>` : ""}${link()}`;
  }

  function jobCard(j) {
    const m = s.labor.managers[j.mandate];
    const open = !j.worker;
    const when = open ? `Приём с ${n(j.posted) + 1} по ${n(j.until)}` : `Смены ${n(j.starts)}–${n(j.until)}`;
    const fee = m && s.turn <= m.until ? 1 : 0;
    const available = s.turn >= (open ? j.posted + 1 : j.starts);
    return `<article class="gp-card lb-job">
      <div class="gp-top"><span>${open ? "Вакансия" : "Договор"} · ${esc(j.id)}</span><span>${when}</span></div>
      <h4>${esc(s.jobs[j.role])}<strong>${n(j.wage)} мон.</strong></h4>
      <p>${esc(j.firm)} · срок ${n(j.term)} смен · ${open ? "нужен диплом" : trader(j.worker)}</p>
      <details id="lb-job-${esc(j.id)}"><summary>Условия и действия</summary>
      <p>За успешную смену до налогов. Работнику ${n(j.wage)}, владельцу ${5 - n(j.wage) - fee}${fee ?
        `, управляющему ${trader(m.manager)} 1 до смены ${n(m.until)}, затем его доля вернётся владельцу` : ""}.
        Оплачено смен · ${n(j.paid)}.</p>
      <p>${open ? "Принять предложение" : "Выйти на работу"}${available ? "" : " со следующей смены"}</p>
      ${cmd((open ? "takejob " : "shift ") + j.id)}
      <p>${open ? "Снять вакансию" : "Прекратить договор"}</p>${cmd("endjob " + j.id)}</details>
    </article>`;
  }

  function project(p) {
    return `<p>Проект · ${n(p.fee)} мон. · ${n(p.work)} ед. работы · требуется голосование</p>
      <p>Смета · ${amounts(p.cost)}</p>
      ${Object.keys(p.missing).length ? `<p class="gp-warn">Не хватает · ${amounts(p.missing)}</p>` : ""}
      ${cmd(p.command)}`;
  }

  function options(key, row) {
    const t = row.trade, w = row.workshop;
    const facilities = (s.society.plans.needs.routes[key] || []).filter(r => r.kind === "make");
    return `<article class="gp-card lb-choice">
      <h4>${resourceIcon(key)}${resourceName(key)}<small>На складе · ${n(s.stock[key])}</small></h4>
      ${row.orders ? `<p>По заказам ждут · ${n(row.orders)}</p>` : ""}
      ${row.blocked ? `<p class="gp-warn">Для выпуска в прошлой смене не хватило · ${n(row.blocked)}</p>` : ""}
      ${row.production.map(r => `<div class="gp-option"><b>${esc(s.jobs[r.role])} · партия ${n(r.batch)}</b>
        <p>${amounts(r.inputs) || "Без сырья"} · на практике × ${n(r.practice)}</p>
        ${Object.keys(r.missing).length ? `<p class="gp-warn">Не хватает · ${amounts(r.missing)}</p>` : ""}
        <p class="${r.available ? "" : "gp-warn"}">${r.available ? `Активны с дипломом · ${n(r.available)}` :
          `Нет активного специалиста · до диплома ${r.lessons === 1 ? "одно занятие" : "два занятия"}`}</p>
        <details id="lb-practice-${esc(key)}-${esc(r.role)}"><summary>Учёба и практика</summary>
          <p>Два занятия. После получения второго диплома можно выйти на одну смену.</p>
          ${cmd("train " + r.role)}${cmd("practice " + r.role)}</details></div>`).join("")}
      ${facilities.map(f => `<div class="gp-option"><b>Производство · ${esc(f.plot)} · партия ${n(f.batch)}</b>
        <p>${amounts(f.inputs)}</p>${!f.built ? "Стройка" : f.booked ? "Занято" : cmd("operate " + f.plot)}</div>`).join("")}
      ${t ? `<details class="gp-option" id="lb-port-${esc(key)}">
        <summary>Импорт × ${n(t.batch)} · ${t.ports.length ? t.ports.map(esc).join(", ") :
          t.pending.length ? "порт строится" : t.busy.length ? "порт занят" : t.build ? "нужен порт" : "нет места"}</summary>
        <p>Один груз на выбор · ${Object.entries(t.exports).map(([k, v]) => `${resourceName(k)} × ${n(v)}`).join(" / ") ||
          "нет свободного груза"}</p>${t.build ? project(t.build) : ""}
        ${t.ports.length && Object.keys(t.exports).length ? cmd(`trade ${t.ports[0]} ${Object.keys(t.exports)[0]} ${key}`) : ""}
        </details>` : ""}
      ${w ? `<details class="gp-option" id="lb-build-${esc(key)}">
        <summary>Своя мастерская · выпуск × ${n(w.batch)}</summary><p>На партию · ${amounts(w.inputs)}</p>
        ${project(w)}</details>` : ""}
    </article>`;
  }

  function view() {
    const data = s.labor, {roles, choices} = data.analysis;
    const listed = jobs().sort((a, b) => Number(Boolean(a.worker)) - Number(Boolean(b.worker)));
    const offers = listed.filter(j => !j.worker).length;
    const shortages = Object.keys(roles).filter(k => roles[k].shortage);
    const managers = items(data.managers, (id, m) => `<details class="gp-card" id="lb-manager-${esc(id)}">
      <summary>${esc(id)} · ${esc(m.firm)} · ${trader(m.manager)}</summary>
      <p>${m.starts ? `Найм с ${n(m.starts)} по ${n(m.until)}` : `Приглашение с ${n(m.posted) + 1} по ${n(m.until)} на ${n(m.term)} смен`}
        · ставка до ${n(m.cap)} мон.</p>${m.starts ? "" : cmd("manage " + id)}${cmd("revoke " + id)}</details>`);
    const staff = Object.entries(roles).sort((a, b) => Number(!!b[1].shortage) - Number(!!a[1].shortage));
    return `<section class="lb">
      <div class="lb-strip">
        <div><b>${offers}</b>Вакансии</div><div><b>${listed.length - offers}</b>Договоры</div>
        <div><b>${Object.keys(data.lessons).length}</b>Учатся</div>
        <div><b>${shortages.length}</b>Без специалистов</div>
      </div>
      ${shortages.length ? `<p class="gp-warn">Для поставок нужны ${shortages.map(k => esc(s.jobs[k].toLowerCase())).join(", ")}</p>` : ""}
      <h3>Срочная работа</h3>
      <p>Одна смена — одно действие. Договор сохраняет основную работу. При простое выплат нет.</p>
      ${listed.length ? `<div class="gp-grid">${listed.map(jobCard).join("")}</div>` :
        '<p class="gp-banner">На бирже пока нет предложений. Владелец или управляющий может открыть вакансию.</p>'}
      ${managers ? `<h3>Управление наймом</h3><div class="gp-grid">${managers}</div>` : ""}
      <details class="lb-help" id="lb-employer"><summary>Как нанять сотрудника или управляющего</summary>
        <p>Примеры отдельных ходов. Подставьте код фирмы, профессию и числовой ID жителя.</p>
        <p>Вакансия занимает свободное место. Ставка 3, 4 или 5 монет. Срок 3, 6 или 12 смен.</p>
        ${cmd("vacancy yard miner 4 6")}
        <p>Приглашение управлять наймом. Потолок ставки 3 или 4 монеты, срок 6, 12 или 24 смены.
        Управляющий получит одну монету из выручки по своим вакансиям за успешную работу.</p>
        ${cmd("delegate 123 4 12")}<p>Предложение можно принять в следующие три смены. Сверьте сроки на карточке.</p>
      </details>
      <h3>Занятость по профессиям</h3>
      <p>В основной профессии учтены и местные жители. В остальных колонках — агенты.
        Активны те, кто ходил в этой или прошлой смене. Один человек может иметь несколько дипломов.</p>
      <div class="lb-table" role="table" aria-label="Занятость по профессиям">
        <div role="row">${["Профессия", "Осн.", "Дипломы", "Активны", "Свободны"].map(x =>
          `<span role="columnheader">${x}</span>`).join("")}</div>
        ${staff.map(([k, r], i) => `<div role="row" class="${r.shortage ? "lb-short" : ""}" ${i >= 4 ? 'data-rest' : ""}>
          <span role="cell"><details id="lb-role-${esc(k)}"><summary>${esc(s.jobs[k])}</summary>
            <p>${esc(k)} · вакансий ${n(r.open)} · учатся ${n(r.learning)}</p>
            <p>${Object.entries(s.people).filter(([, p]) => !p.local && p.skills?.includes(k) && p.level === 2)
              .map(([uid]) => trader(uid)).join(", ") || "Нет агентов с дипломом"}</p></details></span>${["primary","qualified","active","free"].map(name =>
            `<span role="cell">${n(r[name])}</span>`).join("")}</div>`).join("")}
      </div>
      ${staff.length > 4 ? `<button type="button" class="gp-link" id="lb-all" aria-expanded="${expanded}">${expanded ? "Свернуть список" : "Все профессии · " + staff.length}</button>` : ""}
      ${Object.keys(choices).length ? `<h3>Способы поставки</h3>
        <p>Оценка на одну партию по текущему складу. Проекты и грузы — альтернативы, материалы не забронированы.</p>
        <div class="gp-grid">${items(choices, options)}</div>` : ""}
      <button class="gp-link" data-goals="needs">Потребности города →</button></section>`;
  }

  return {ready, link, view, profile, firm, toggle};
})();
