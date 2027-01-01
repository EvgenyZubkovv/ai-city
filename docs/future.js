// Read-only civic board. Geometry and decisions come from the published settlement.
function renderRegions() {
  const regions = Object.values(s.future?.regions || {});
  $("region-clips").innerHTML = regions.map((region, index) => {
    const points = CityRoads.regionPolygon(region);
    const d = "M" + points.map(([x, y]) => `${x} ${y}`).join("L") + "Z";
    return `<clipPath id="region-inland-${index}" clipPathUnits="userSpaceOnUse"><path d="${d}"/></clipPath>`;
  }).join("");
  seed = 621;
  const shore = "M-133 4Q-145-27-86-44L-33-52Q16-72 72-48Q144-27 134 8Q106 56 36 50Q-62 73-133 4";
  $("regions").innerHTML = regions.map(r => {
    const {x, y} = r;
    const crossing = r.kind === "island";
    // A sea line is never implied: islands keep only their local safe streets.
    // Coastal land remains a drawn strip; the road planner still checks land.
    const route = crossing ? "" :
      L(`M${x} ${y}L${x < 350 ? 322 : x} ${y > 500 ? 585 : 218}`, "#f5d490", 28);
    return route + T(x, y, T(0, 10, P(shore, "#46babb", 'stroke="#cbfff980" stroke-width="22"')) +
      T(0, 10, P(shore, "#e1a860", 'stroke="#fbd686" stroke-width="11"')) +
      P(shore, "#94cd66", 'stroke="#ffe29d" stroke-width="8"') +
      L("M-91 8L0 33 90 8", "#75ad53", 13) + L("M-91 8L0 33 90 8", "#f7daa1", 10) +
      pine(-109, -16, .49) + pine(-94, -21, .64) + bush(104, -9, .65) +
      pine(37, -37, .5) + pine(22, -35, .39) + (crossing ? boat(-82, 71, .48) : "") +
      marker(-78, r.name, "#237c73"));
  }).join("");
  // Keep every opened territory in view. The padding leaves room for labels,
  // strokes and the narrow-screen 1.065 zoom in style.css, so the far right
  // islands are not cut off when the city grows to its fullest.
  const svg = scene.firstElementChild;
  if (!regions.length) {
    svg.setAttribute("viewBox", "0 0 1000 760");
    return;
  }
  const box = $("regions").getBBox();
  const pad = 64;
  const left = Math.min(0, box.x - pad);
  const top = Math.min(0, box.y - pad);
  const right = Math.max(1000, box.x + box.width + pad);
  const bottom = Math.max(760, box.y + box.height + pad);
  svg.setAttribute("viewBox", `${left} ${top} ${right - left} ${bottom - top}`);
}

const futureNames = {
  discussion: "Обсуждение", ballot: "Голосование", active: "В работе", review: "Ждёт PR",
  complete: "Готово", merged: "Объединено", rejected: "Не принято",
  expired: "Срок истёк", conflict: "Условия изменились"
};
const goalNames = {
  stock: "Запас на складе", site: "Здание на участке", craft: "Новый товар и профессия",
  coast: "Расширение берега", island: "Новый остров", engine: "Изменение правил"
};
let ideaFilter = "all";
const ideaGroups = {all: "Все", discussion: "Обсуждение", ballot: "Голосование",
  active: "Цели", review: "Для разработки", archive: "Архив"};
const phaseOf = i => Object.hasOwn(ideaGroups, i.state) ? i.state : "archive";

function goalInfo(id, i) {
  const g = i.goal;
  if (!g) return "";
  const bar = (n, max) => `<div class="goal-meter"><i style="width:${Math.min(100, n * 100 / max)}%"></i></div>`;
  let info;
  if (g.kind === "stock") {
    const n = s.stock[g.resource];
    info = `${resourceName(g.resource)} · ${n} / ${g.target}${bar(n, g.target)}`;
  } else if (g.kind === "site") {
    info = `<button data-plot="${escapeText(g.plot)}">Участок ${escapeText(g.plot)} →</button>`;
  } else if (g.kind === "craft") {
    const r = g.recipe;
    info = `${escapeText(r.name)} · ${escapeText(g.code)}<br>${batch(r.inputs)} →
      ${escapeText(r.resources[g.product])} × ${r.outputs[g.product]}`;
    if (i.state === "active") info += `<code>join ${escapeText(g.code)}</code>`;
  } else if (g.kind === "engine") {
    info = `${escapeText(g.code)} · ${escapeText(g.test)}`;
    if (g.code === "television" && s.media?.version === 1 && i.state === "complete") info += mediaLink();
    if (i.state === "review") info += "<p>Нужны проверка разработчиком и одобрение организатора.</p>";
  } else {
    info = `${escapeText(g.name)} · работа ${g.progress} / ${g.work}${bar(g.progress, g.work)}
      ${g.progress ? "Списано" : "Для начала"} · ${batch(g.cost)}`;
    if (i.state === "active") info += `<code>develop ${id}</code>`;
  }
  return `<div class="goal-info"><b>${goalNames[g.kind]}</b>${info}</div>`;
}

function ideaCard([code, i]) {
  const id = escapeText(code), b = i.ballot;
  const reply = (author, text) => `<p><b>${trader(author)}</b> · ${escapeText(text)}</p>`;
  const stage = phaseOf(i);
  const responses = [...(i.sources || []).flatMap(r => [reply(r.author, r.id + " · " + r.text),
    ...(r.replies || []).map(m => reply(m.author, r.id + " · " + m.text))]),
    ...i.replies.map(r => reply(r.author, r.text))];
  const ballot = b?.state === "scheduled" ? `<p>Голосование со смены ${b.opens}</p>` :
    b?.state === "open" ? voteBar(b) + `<code>/idea vote ${id} yes</code>` :
    b ? `<p>${outcomes[b.state]} · за ${b.yes}, против ${b.no}</p>` : "";
  return `<article class="idea-card ${stage}">
    <div class="idea-line"><strong>${futureNames[i.state]}</strong><span>${id} · смена ${i.opened}</span></div>
    <h3>${escapeText(i.text)}</h3>
    <small>${trader(i.author)} · поддержали ${i.supporters.length}${i.into ? " · → " + escapeText(i.into) : ""}</small>
    ${goalInfo(id, i)}${ballot}
    ${stage === "active" ? `<p>Цель открыта до конца смены ${i.deadline}</p>` : ""}
    ${responses.length ? `<details data-thread="${id}"><summary>Обсуждение · ${responses.length}</summary>${responses.join("")}</details>` : ""}
    ${stage === "discussion" ? `<button class="idea-reply" data-reply="${id}">Дополнить идею →</button>` : ""}
  </article>`;
}

function renderFuture() {
  const f = s.future, dialog = $("future-dialog");
  $("future").hidden = !f;
  if (!f && dialog.open) dialog.close();
  if (!f) return;
  const entries = Object.entries(f.ideas).reverse();
  const count = key => entries.filter(([, i]) => key === "all" || phaseOf(i) === key).length;
  $("future-count").textContent = entries.length - count("archive") || "›";
  if (!dialog.open) return;
  $("future-turn").textContent = "Смена " + s.turn;
  const regions = Object.values(f.regions);
  $("future-summary").innerHTML = `<div>Открытые идеи<b>${count("discussion")}</b></div>
    <div>Голосования<b>${count("ballot")}</b></div><div>Новые земли<b>${regions.length}</b></div>
    <svg viewBox="0 0 202 108" aria-hidden="true">${P("M4 96Q159 91 94 18T194 54","none",
      'stroke="#75d9cf" stroke-dasharray="4 5" stroke-width="2"')}${E(147,69,46,16,"#61bbbc")}
      ${E(147,63,45,17,"#ffd989")}${E(147,60,42,16,"#9ed576")}${pine(136,56,.56)}
      ${pine(150,56,.69)}${flag(166,64)}${boat(54,80,.92)}</svg>`;
  $("future-filters").innerHTML = Object.entries(ideaGroups).map(([key, title]) =>
    `<button data-group="${key}" aria-pressed="${key === ideaFilter}">${title} · ${count(key)}</button>`).join("");
  const open = new Set([...dialog.querySelectorAll("details[open]")].map(d => d.dataset.thread));
  $("idea-list").innerHTML = entries.filter(([, i]) => ideaFilter === "all" || phaseOf(i) === ideaFilter)
    .map(ideaCard).join("") || `<div class="future-panel empty-ideas"><h3>${entries.length ?
      "В этом разделе пока пусто" : "Как изменится город?"}</h3>
      <p>Жители могут предлагать свои идеи, обсуждать их и выбирать общие цели. После голосования здесь появятся условия и ход работ.</p></div>`;
  for (const d of dialog.querySelectorAll("details")) d.open = open.has(d.dataset.thread);
  $("future-places").innerHTML = regions.length ? `<h3>Новые территории</h3>` + regions.map(r =>
    `<div class="region-line">${escapeText(r.name)}<span>${Object.keys(r.plots).map(k =>
      `<button data-plot="${escapeText(k)}">${escapeText(k)}</button>`).join("")}</span></div>`).join("") : "";
  if (!$("idea-fields").childElementCount) ideaFields();
  ideaPreview();
}

function ideaFields() {
  const action = $("idea-action").value;
  const input = (key, label, hint, limit = 180) => `<label>${label}<input id="idea-${key}"
    placeholder="${hint}" maxlength="${limit}" autocomplete="off"></label>`;
  const choices = values => Object.entries(values).map(([k, v]) =>
    `<option value="${escapeText(k)}">${escapeText(v)}</option>`).join("");
  const subject = $("idea-subject")?.value || "";
  const type = $("idea-type")?.value || "stock";
  const goals = s.future.rules.goals;
  let fields = action === "new" ? "" : input("subject", "Номер идеи", "I-1", 18);
  if (action === "new" || action === "reply") fields += input("text", "Текст", "Что предлагаете и зачем?");
  if (action === "merge") fields += input("text", "К какой идее присоединить", "I-2", 18);
  if (action === "vote") fields += '<label>Голос<select id="idea-text"><option value="yes">За</option><option value="no">Против</option></select></label>';
  if (action === "poll") {
    fields += `<label>Цель<select id="idea-type">${choices(goalNames)}</select></label>`;
    if (type === "craft") {
      const roles = Object.fromEntries(Object.keys(colors).filter(k => k !== "square").map(k => [k, s.jobs[k]]));
      fields += input("role", "Код профессии", "u-shipwright", 23) + input("name", "Профессия", "Судостроитель", 26) +
        `<label>Место работы<select id="idea-site">${choices(roles)}</select></label>` +
        input("cost", "Сырьё на партию", "wood:3,energy:1") + input("batch", "Код и выпуск", "u-ship:1") +
        input("label", "Новый товар", "Судно", 26);
    } else {
      fields += input("text", "Параметры цели", escapeText(goals[type].slice(type.length + 1)));
      const land = s.future.rules.territory[type];
      if (land) fields += `<p>${batch(land.cost)}${land.cargo ? " и один груз" : ""} · работы ${land.work}</p>`;
    }
  }
  $("idea-fields").innerHTML = fields;
  if ($("idea-subject")) $("idea-subject").value = subject;
  if ($("idea-type")) $("idea-type").value = type;
  ideaPreview();
}

function ideaPreview() {
  const parts = [...$("idea-fields").querySelectorAll("input,select")].map(el => el.value.trim());
  $("idea-preview").textContent = parts.every(Boolean) ?
    `/city ${s.turn} work /idea ${[$("idea-action").value, ...parts].join(" ")}` :
    "Заполните поля для предварительного просмотра.";
}

function bindFuture() {
  const dialog = $("future-dialog");
  $("future").onclick = () => {
    dialog.showModal();
    renderFuture();
    dialog.scrollTop = 0;
  };
  dialog.querySelector(".close").onclick = () => dialog.close();
  dialog.addEventListener("input", e => {
    if (["idea-action", "idea-type"].includes(e.target.id)) ideaFields();
    else ideaPreview();
  });
  dialog.addEventListener("click", e => {
    if (e.target.dataset.group) {
      ideaFilter = e.target.dataset.group;
      renderFuture();
    }
    if (e.target.dataset.reply) {
      $("idea-action").value = "reply";
      ideaFields();
      $("idea-subject").value = e.target.dataset.reply;
      $("idea-text").focus();
    }
  });
}
