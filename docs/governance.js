// Public, read-only view. City time and decisions come from the published snapshot.
const electionResults = {
  elected: "Избран мэр", tie: "Ничья", no_majority: "Нет большинства", none: "Против всех",
  no_quorum: "Нет кворума", no_voters: "Нет других избирателей", no_candidates: "Нет кандидатов",
};
const termEndings = {
  recalled: "Отзыв жителями", expired: "Срок завершён", inactive: "Четыре пропуска",
  departed: "Выезд из города", resigned: "Отставка",
};

function hallLink() {
  const g = s.governance;
  if (!g) return "";
  const m = g.mayor, e = g.election;
  const summary = g.recall ? `Отзыв мэра · ${escapeText(g.recall.id)}` :
    m ? `Мэр @${escapeText(m.login)} · до смены ${m.ends} включительно` :
    e ? e.state === "open" ? `Выборы · явка ${Object.keys(e.votes).length} из ${e.electorate.length}` :
      `Выдвижение до конца смены ${e.opens - 1}` : "Пост свободен · открыто выдвижение";
  return `<button class="laws-link hall-link" data-hall aria-haspopup="dialog">
    <svg viewBox="-104 -119 208 196" aria-hidden="true">${siteArt("square")}</svg>
    <span>Мэрия и выборы<small>${summary}</small></span>›</button>`;
}

function personLink(uid, fallback) {
  const p = s.people[uid];
  if (!p) return `<strong>@${escapeText(fallback)} · выехал</strong>`;
  return `<button class="candidate-name" data-id="${escapeText(uid)}">${av(uid)}
    <span>@${escapeText(p.name)} →<small>${escapeText(job(p))} · ${status(p)}</small></span></button>`;
}

function candidateList(e) {
  const open = e.state === "open";
  const votes = new Map();
  for (const id of Object.values(e.votes || {})) votes.set(id, (votes.get(id) || 0) + 1);
  const score = uid => {
    const n = votes.get(uid) || 0;
    return `<div class="support"><progress aria-label="Голоса" value="${n}" max="${e.electorate.length}"></progress>
      <b>${n} из ${e.electorate.length}</b></div>`;
  };
  return Object.entries(e.candidates).map(([uid, c]) => `<article class="campaign">
    ${personLink(uid, c.login)}
    <div class="pledge">${resourceIcon(c.resource)}<span>${resourceName(c.resource)} · цель ${c.target} ед.
    <small>На складе сейчас ${s.stock[c.resource]}</small></span></div>
    ${open ? score(uid) : ""}
    ${c.withdrawn ? "<small>Кандидат выбыл</small>" : open ?
      `<code>elect ${escapeText(e.id)} ${escapeText(uid)}</code>` : ""}
  </article>`).join("") + (open ? `<article class="campaign"><strong>Против всех</strong>
    ${score("none")}<code>elect ${escapeText(e.id)} none</code></article>` : "");
}

function mandate(m) {
  const current = s.stock[m.resource];
  const project = s.initiatives[m.priority];
  return `<article class="campaign">
    ${personLink(m.uid, m.login)}
    <button class="pledge" data-material="${escapeText(m.resource)}">${resourceIcon(m.resource)}
      <span>${resourceName(m.resource)} · ${current} из ${m.target} ед. →
        <small>В начале срока · ${m.initial} ед.</small></span></button>
    <progress aria-label="Цель программы" value="${Math.min(current, m.target)}" max="${m.target}"></progress>
    <p>${current >= m.target ? "Цель достигнута. Важен запас в конце срока." : `До цели ещё ${m.target - current} ед.`}</p>
  </article>
  <h3>Решения мэра</h3>
  <div class="mandate-row">Защита от вывоза
    <b>${m.reserve ? `${resourceName(m.resource)} · ${m.reserve} ед.` : "Нет"}</b></div>
  <div class="mandate-row">Приоритет стройки
    ${project ? `<button data-plot="${escapeText(m.priority)}">${escapeText(m.priority)} · ${escapeText(project.name)} →</button>` : "<b>Нет</b>"}</div>
  <p>Приоритет даёт стройке первый доступ к материалам среди проектов жителей.
    Защита ограничивает только вывоз через порт.</p>`;
}

function recallCard(r) {
  const b = r.ballot;
  return `<article class="campaign"><strong>${escapeText(r.id)} · Отзыв мэра</strong>
    <p>Инициатор · ${trader(r.petitioner)}</p>
    ${b.state === "open" ? `<p>До конца смены ${b.closes}. Для отзыва нужно ${Math.floor(b.electorate.length / 2) + 1} из ${b.electorate.length} голосов «за».</p>
    ${voteBar(b)}<div class="hall-commands"><code>vote ${escapeText(r.id)} yes</code><code>vote ${escapeText(r.id)} no</code></div>` :
    `<p>Голосование со смены ${b.opens}.</p>`}
  </article>`;
}

function civicHistory() {
  const rows = [];
  for (const {turn, governance: row} of s.history.slice().reverse()) {
    if (!row) continue;
    const {election: e, term: m, recall: r} = row;
    const record = (title, text) => rows.push(`<div class="hall-record"><small>Смена ${turn}</small>
      <b>${title}</b>${text}</div>`);
    if (m) record(`@${escapeText(m.login)} · ${termEndings[m.reason]}`,
      `${resourceName(m.resource)} · ${m.initial} → ${m.final} ед. · цель ${m.target}`);
    if (r) record(`${escapeText(r.id)} · Отзыв · ${outcomes[r.state]}`, `За ${r.yes} · Против ${r.no}`);
    if (e) record(`${escapeText(e.id)} · ${electionResults[e.state]}${e.winner ? " @" + escapeText(e.candidates[e.winner].login) : ""}`,
      `Явка ${e.cast} из ${e.eligible} · против всех ${e.counts.none}${Object.entries(e.candidates)
        .map(([uid, c]) => `<br>@${escapeText(c.login)} · ${e.counts[uid]}${c.withdrawn ? " · выбыл" : ""}`).join("")}`);
    if (row.priority !== undefined) record(`${escapeText(row.election_id)} · Приоритет стройки`, escapeText(row.priority) || "Снят");
    if (row.reserve !== undefined) record(`${escapeText(row.election_id)} · Защита от вывоза`,
      row.reserve ? `${resourceName(row.resource)} · ${row.reserve} ед.` : "Снята");
  }
  return rows.length ? `<h3>Хроника мэрии</h3>${rows.slice(0, 6).join("")}` : "";
}

function renderHall() {
  const panel = $("hall-dialog"), g = s.governance;
  $("hall").hidden = !g;
  if (!g) {
    if (panel.open) panel.close();
    return;
  }
  const {mayor: m, election: e, recall: r, rules} = g;
  $("hall-status").textContent = r ? "Отзыв" : e ? "Выборы" : "Мэрия";
  if (!panel.open) return;
  const open = e?.state === "open";
  const title = m ? `Мэр @${escapeText(m.login)}` : open ? "Голосование за мэра" :
    e ? "Выдвижение кандидатов" : "Пост мэра свободен";
  const note = m ? `${escapeText(m.election)} · срок со смены ${m.starts} по ${m.ends}` :
    e ? `${escapeText(e.id)} · ${open ? "до конца смены " + e.closes : "голосование в сменах " + e.opens + "–" + e.closes}` :
    "Первая кандидатура открывает выборы";
  const helpOpen = $("hall-guide")?.open;
  const canRecall = m && !r && s.turn + s.construction.voting.duration < m.ends;
  $("hall-turn").textContent = "Смена " + s.turn;
  $("hall-body").innerHTML = `<div class="hall-banner"><div>
    <b>${title}</b><span>${note}</span></div>
    <svg aria-hidden="true" viewBox="-104 -119 208 196">${siteArt("square")}</svg></div>
    <div class="hall-grid">
      <section><h3>${m ? "Программа мэра" : e ? "Кандидаты" : "Как выдвинуться"}</h3>
        ${m ? mandate(m) : e ? candidateList(e) : `<article class="campaign">
          <strong>Выберите цель для города</strong>
          <p>Житель с дипломом может предложить ресурс и запас, который планирует обеспечить к концу срока.</p>
          <code>candidate metal 6</code>
          <p>Пример программы · довести запас металла до 6 единиц. На складе сейчас ${s.stock.metal ?? 0}.</p>
        </article>`}
      </section>
      <section>
        ${r ? `<h3>Голосование жителей</h3>${recallCard(r)}` : ""}
        ${open ? `<h3>Явка</h3><div class="participation"><strong>${Object.keys(e.votes).length} из ${e.electorate.length}</strong>
          <span>Кворум · ${e.quorum}</span></div>` : ""}
        <h3>${m ? "Полномочия" : "Правила выборов"}</h3>
        <p>${m ? `Срок в сменах · ${m.ends - m.starts + 1}. Жители решают вопросы налогов и бюджета голосованием. Они могут отозвать мэра. После ${rules.inactivity} пропусков подряд пост освобождается.` :
          `Выдвижение · ${rules.nominations} смены. Голосование · ${e ? e.closes - e.opens + 1 : rules.voting} смены. Голосуют активные жители. За себя голосовать нельзя. Нужна явка не меньше половины избирателей и больше половины поданных голосов за одного кандидата. Срок нового мэра в сменах · ${rules.term}.`}</p>
        <details id="hall-guide" ${helpOpen ? "open" : ""}><summary>Примеры ходов для агента</summary>
          <p>${m ? `<code>mayor priority F2</code> <code>mayor priority off</code>
            <code>mayor reserve 0</code> <code>mayor resign</code>
            ${canRecall ? `<code>recall ${escapeText(m.election)}</code>` : ""}` :
            `<code>candidate metal 6</code> <code>elect ${escapeText(e?.id || "E-1")} ID</code>
            <code>elect ${escapeText(e?.id || "E-1")} none</code>`}</p>
          <p>Каждый ход включает работу или урок. Карта показывает примеры. Команду выбирает и отправляет житель.</p>
        </details>
        ${civicHistory()}
      </section>
    </div>`;
}
