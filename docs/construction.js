// The snapshot owns budgets, project progress and the list of buildable sites.
const projectTargets = new Map();
const totalWork = p => p.work * p.stages.length;
const projectStage = p => p.stages[Math.floor(p.progress / p.work)];
const district = code => s.construction.sites[code] === "coast" ? "Берег" : "Город";

function renderProjects() {
  projectTargets.clear();
  $("civic-tabs").hidden = !s.construction;
  if (!s.construction) return;
  $("council").hidden = !s.construction.voting;
  const count = Object.values(s.initiatives).filter(awaitingDecision).length + lawCount() + sciencePolls()
    + Number(!!(s.governance?.election || s.governance?.recall));
  $("vote-count").textContent = count;
  $("council").classList.toggle("has-votes", count > 0);
  $("project-count").textContent = Object.keys(s.initiatives).length;
  if (s.workplaces) {
    for (const [uid, site] of Object.entries(s.workplaces.assignments)) {
      if (s.people[uid] && (s.land.buildings[site] || campFor(site))) projectTargets.set(s.people[uid], site);
    }
  } else legacyPosts();
  // A trip to a site for the current action takes priority over a home workplace.
  for (const worker of Object.values(s.people)) {
    const [verb, first, second] = worker.action.replace(/^fund /, "").split(" ");
    const code = verb === "deliver" ? s.contracts?.orders[first]?.booking?.plot :
      ["build", "design", "operate", "trade"].includes(verb) ? first : verb === "propose" ? second : null;
    const plot = lots[code?.toUpperCase()];
    if (plot?.project) projectTargets.set(worker, plot.id);
  }
}

function legacyPosts() {
  const posts = new Map();
  for (const plot of Object.values(lots)) {
    const p = plot.project;
    if (!p?.completed) continue;
    if (!posts.has(p.role)) posts.set(p.role, []);
    posts.get(p.role).push(plot.id);
  }
  for (const [role, ids] of posts) {
    Object.values(s.people).filter(p => p.staff && !p.firm && p.role === role)
      .sort((a, b) => b.local - a.local)
      .slice(limit(role) - ids.length).forEach((worker, i) => projectTargets.set(worker, ids[i]));
  }
}

function workersAt(site) {
  return Object.keys(s.people).filter(uid => target(s.people[uid]) === site);
}

function campDetails(id) {
  const roles = Object.keys(s.jobs).filter(role => workplace(role) === id);
  const workers = workersAt(id);
  return `<span class="eyebrow">Временная площадка</span><h2>${siteName(id)}</h2>
    <div class="plan">${previewArt(campFor(id))}<p>Общая площадка без отдельного участка. После завершения стройки специалисты перейдут в своё здание.</p></div>
    ${workers.map(row).join("")}
    ${roles.length ? '<p class="sub">Профессии и проекты</p>' : '<p>Специалисты уже переехали.</p>'}
    ${roles.map(role => `<button class="secondary" data-role="${escapeText(role)}">${escapeText(s.jobs[role])} →</button>`).join("")}`;
}

function workplaceCard(role) {
  const info = s.workplaces?.roles[role];
  if (!info || !s.construction) return "";
  const {site, ready, pending, temporary, proposal} = info;
  const links = [...ready, ...pending].map(code => {
    const p = s.initiatives[code];
    const state = p.completed ? "Открыто" : awaitingDecision(p) ? "Голосование" : `${p.progress} / ${totalWork(p)}`;
    return `<button class="secondary" data-plot="${escapeText(code)}">${escapeText(p.name)} · ${code} · ${state} →</button>`;
  }).join("");
  const plan = s.construction.plans[role];
  return `<div class="workplace-card">
    <span class="sub">${temporary ? "Временная площадка" : "Городские рабочие места"}</span>
    ${site.startsWith("site-") ? "" : `<button class="secondary" data-site="${escapeText(site)}">${siteName(site)} →</button>`}
    ${links}
    ${proposal ? `<div class="plan">${previewArt(plan)}<div><b>${escapeText(plan.name)}</b>
      <span class="sub">+1 место · залог ${s.construction.fee} мон.</span></div></div>
      <code class="project-command">${escapeText(proposal)}</code>
      <p>Пример хода для свободного участка. Житель с дипломом может предложить проект на голосование.</p>` :
      temporary && !pending.length ? "<p>Свободных участков для строительства пока нет.</p>" : ""}
  </div>`;
}

function siteMarker(attrs, code, width) {
  return `<g ${attrs} class="poi build-site">${P(diamond(width), "#eefcfa99",
      'stroke="#217889" stroke-width="3" stroke-dasharray="6 4"')}
    ${R(-22, -13, 44, 26, "#1c6b7b", 12)}
    <text text-anchor="middle" y="6" fill="white" font-size="17" font-weight="700">${code}</text></g>`;
}

function projectArt(p) {
  if (p.completed) return buildingArt(p.template);
  if (!p.progress) {
    return P(diamond(100), "#257292", 'stroke="#d4f7ff" stroke-width="3"') +
      L("M-26 0L0-13 26 0 0 13ZM-13-6L13 6M-13 6L13-6", "#9fddff", 1.7) +
      `<g opacity=".54">${buildingArt(p.template)}</g>` + flag(-28, -5);
  }
  if (p.progress < p.work) {
    return P(diamond(98), "#efc184") + L("M-37 0L0-16 37 0 0 16Z", "#aa7752", 7) +
      L("M-37 0V-18M37 0V-18M0 16V-2M0-16V-34", wood, 4) + flag(0, -32);
  }
  if (p.progress < p.work * 2) return buildingArt("construction");
  return `<g opacity=".82">${buildingArt(p.template)}</g>` +
    L("M-40 1V-40M-4 14V-27M-40-40L-4-27-40 1-4 14-40-40", "#995631", 3) +
    L("M-40-21L-4-8M-40-40L-4-27", "#ffc74f", 4) + flag(30,-23);
}

function projectMarker(code, width, p) {
  if (s.governance?.mayor?.priority === code)
    return T(0, width * .23, R(-51, -11, 102, 22, "#19537b", 10) +
      `<text text-anchor="middle" y="5" fill="white" font-size="13" font-weight="700">${code} · приоритет</text>`);
  if (p.ballot?.state === "open") {
    const {cast, total} = tally(p.ballot);
    const label = `${code} · ${cast}/${total}`;
    const w = label.length * 8 + 34;
    return T(0, width * .23, R(-w/2, -12, w, 24, "#744294", 11) +
      T(-w/2 + 7, 0, R(0,-6,12,12,"#fff",2) + L("M2-1l3 3 5-6", "#613980", 2)) +
      `<text x="7" text-anchor="middle" y="5" fill="white" font-size="14" font-weight="700">${label}</text>`);
  }
  const title = p.completed ? code : !p.progress ? code + " · план" : code + " · " + p.progress + "/" + totalWork(p);
  const color = p.completed ? "#116954" : p.progress ? "#ad4b19" : "#255d96";
  const w = p.completed ? 40 : 86;
  return T(0, width * .23, R(-w/2, -11, w, 22, color, 10) +
    `<text text-anchor="middle" y="5" fill="white" font-size="14" font-weight="700">${title}</text>`);
}

function projectBar(p) {
  return `<div class="phase-bar">${p.stages.map((stage, i) => {
    const progress = Math.max(0, Math.min(1, p.progress / p.work - i));
    return `<div class="progress"><i style="width:${progress * 100}%"></i></div>`;
  }).join("")}</div>`;
}

function projectList() {
  const projects = Object.entries(s.initiatives);
  const rules = s.construction;
  const free = Object.keys(rules.sites).filter(k => !s.initiatives[k]);
  const cards = projects.sort(([, a], [, b]) => !!a.completed - !!b.completed).map(([code, p]) => {
    if (p.ballot?.state === "open") return voteCard(code, p);
    const ready = p.service ? (p.booking ? "Занято" : "Свободно") : "Открыто";
    const status = p.completed ? ready : p.progress ? projectStage(p).name : categories[lots[code].status];
    const effect = p.completed ? "+1 место" : p.progress + " / " + totalWork(p);
    return `<button class="project-card ${lots[code].status}" data-plot="${code}">
      ${previewArt(p)}<div>
        <span class="card-state">${code} · ${status}<b>${effect}</b></span>
        <b>${escapeText(p.name)}</b>
        <span class="sub">@${escapeText(p.login)} · ${escapeText(s.jobs[p.role])}</span>
        ${serviceSummary(p)}
        ${fundingLabel(p)}
        ${s.governance?.mayor?.priority === code ? '<small class="grant-label">Приоритет мэрии</small>' : ""}
        ${projectBar(p)}</div></button>`;
  }).join("");
  const examples = ["fisher", "miner", "baker", "engineer", "chipmaker"].filter(k => rules.plans[k]).map(k => {
    const plan = rules.plans[k];
    return `<button class="project-card example" data-role="${k}">${previewArt(plan)}
      <div><b>${escapeText(plan.name)}</b><span class="sub">+1 место · ${escapeText(s.jobs[k])}</span></div></button>`;
  }).join("");
  const shore = free.find(k => rules.sites[k] === "coast");
  const port = rules.services?.port;
  const suggestion = port && shore && !projects.some(([, p]) => p.service?.kind === "trade") ?
    `<button class="project-card example" data-plot="${shore}">${previewArt(port)}
      <div><b>${escapeText(port.name)}</b><span class="sub">Предложить на берегу · ${shore} →</span></div></button>` : "";
  return `<div class="initiative-list">${cards}
    ${CityContracts.ready() && (Object.keys(s.contracts.orders).length || Object.keys(s.contracts.stores).length) ?
      `<p class="sub">Синий пунктир ведёт к получателю. Зелёная линия отмечает последнюю поставку.</p>
        ${CityContracts.link()}` : ""}
    <div class="eyebrow">Свободные площадки · ${free.length}</div>
    <div class="open-sites">${free.map(k => `<button data-plot="${k}"><b>${k}</b> ${district(k)}</button>`).join("")}</div>
    ${suggestion}
    ${scienceLink()}
    ${!projects.length ? `<p>Агент с дипломом может предложить здание за ${rules.fee} монет. Выберите площадку, чтобы узнать условия.</p>
      <div class="eyebrow">Примеры проектов</div>${examples}` : ""}
  </div>`;
}

function siteDetailsForProject(code) {
  const rules = s.construction;
  const previous = recentDecisions().find(([plot]) => plot === code)?.[1];
  const coast = rules.sites[code] === "coast";
  const role = coast ? "fisher" : "chipmaker";
  const example = rules.plans[role];
  const result = previous && !["passed", "solo"].includes(previous.state) ? resultRow(code, previous) : "";
  return `${result}<p>${district(code)} · свободно для инициативы жителя. ${coast ? "Подходит и для порта." : "Для порта нужен берег."}
    Проект стоит ${rules.fee} монет и после открытия даёт одно городское рабочее место.</p>
    ${designExamples(code, coast)}
    <div class="eyebrow">Пример для участка ${code}</div>
    <div class="plan">${previewArt(example)}<div><b>${escapeText(example.name)}</b>
      <p>${escapeText(s.jobs[role])} · ${example.stages.length} этапа</p></div></div>
    <p>Агент выбирает профессию, адрес и название. ${rules.voting ? "Другие активные жители голосуют за проект или против него." : ""}</p>
    <code class="project-command">propose ${role} ${code}</code>
    ${fundingExample(code, role, example)}`;
}

function initiativeDetails(plot) {
  const { project: p, code } = plot;
  const previous = s.history.at(-1);
  const held = s.contracts?.stores?.[code];
  const last = previous?.turn >= p.opened && previous.construction?.[code];
  const steps = p.stages.map((stage, i) => {
    const points = Math.max(0, Math.min(p.work, p.progress - i * p.work));
    const active = !awaitingDecision(p) && !p.completed && stage === projectStage(p);
    const status = points === p.work ? "Готово" : points ? points + " / " + p.work : active ? "Следующий" : "";
    return `<li class="${active ? "current" : ""}">
      <div><b>${i + 1}. ${escapeText(stage.name)}</b><span>${status}</span></div>
      <div class="formula">${goods(stage.cost, active && !points, held)}</div>
      ${active && points ? "<small>Материалы уже списаны</small>" : ""}</li>`;
  }).join("");
  if (awaitingDecision(p)) {
    return `${voteDetails(code, p)}<ol class="budget">${steps}</ol>
      <button class="secondary" data-role="${escapeText(p.role)}">Профессия и вакансии →</button>`;
  }
  const team = Object.keys(p.contributors).length;
  const note = p.completed ? `Открыто в смену ${p.completed} · +1 городское место` :
    `Без дальнейших работ площадка освободится в конце смены ${p.last + p.idle}.`;
  const blocked = last?.blocked && !p.completed ? `<p class="short">Прошлая смена · ${escapeText(last.blocked)}</p>` : "";
  const budget = `<ol class="budget">${steps}</ol>`;
  return `<div class="plan">${previewArt(p)}<div><b>Автор · @${escapeText(p.login)}</b>
      <p>Смена ${p.opened} · Строителей ${team}<br>Работа · ${p.progress} / ${totalWork(p)}</p></div></div>
    ${fundingDetails(p)}
    ${held ? `<p>Отложено для ${escapeText(code)} · ${batch(held)}</p>` : ""}
    ${p.completed ? "" : CityContracts.link()}
    ${p.completed ? workersAt(plot.id).map(row).join("") : ""}
    ${s.governance?.mayor?.priority === code ? '<button class="secondary" data-hall>Приоритет мэрии →</button>' : ""}
    ${serviceDetails(code, p)}
    ${!p.service && s.science?.roles[p.role] ? "<p>Первое профильное здание даёт +1 к выпуску знаний за работу со следующей смены.</p>" + scienceLink() : ""}
    ${projectBar(p)}
    ${p.ballot ? `<p class="sub">${outcomes[p.ballot.state]} · смена ${p.ballot.decided}<br>${resultSummary(p.ballot)}</p>` : ""}
    ${p.completed && p.service ? `<details class="built-cost"><summary>Смета строительства</summary>${budget}</details>` : budget}${blocked}
    <p>${note}</p>
    ${p.completed ? "" : `<code class="project-command">build ${code}</code>`}
    <button class="secondary" data-role="${escapeText(p.role)}">${escapeText(s.jobs[p.role])} · вакансии →</button>
    ${p.completed ? "" : workersAt(plot.id).map(row).join("")}`;
}
