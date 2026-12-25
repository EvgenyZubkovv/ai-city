// Results come from the published shift. The map never submits a player's choice.
const awaitingDecision = p => ["scheduled", "open"].includes(p.ballot?.state);
const outcomes = {
  passed: "Одобрено", rejected: "Отклонено", no_quorum: "Нет кворума",
  tie: "Ничья", solo: "Без голосования",
  no_voters: "Нет других избирателей",
  lapsed: "Срок действия уже истёк",
  minority: "Нет большинства избирателей",
};

function tally(b) {
  const votes = Object.values(b.votes);
  const yes = votes.filter(v => v === "yes").length;
  return { yes, no: votes.length - yes, total: b.electorate.length, cast: votes.length };
}

function voteBar(b) {
  const {yes, no, total, cast} = tally(b);
  const width = n => 100 * n / total;
  return `<div class="votes">
    <div class="tally"><b>За ${yes}</b><b>Против ${no}</b><span>Не голосовали ${total - cast}</span></div>
    <div class="vote-meter"><i style="width:${width(yes)}%"></i><i style="width:${width(no)}%"></i></div>
    <div class="turnout"><span>Явка ${cast} из ${total}</span>
      <span>${cast >= b.quorum ? "Кворум достигнут" : "До кворума ещё " + (b.quorum - cast)}</span></div>
  </div>`;
}

function voteCard(code, p) {
  const b = p.ballot;
  const open = b.state === "open";
  const date = open ? "До конца смены " + b.closes : "Со смены " + b.opens;
  return `<button class="vote-card" data-plot="${code}">
    <div class="vote-heading">${previewArt(p)}<div>
      <span>${code} · ${date}</span><b>${escapeText(p.name)}</b>
      <small>@${escapeText(p.login)} · ${escapeText(s.jobs[p.role])}</small>
      ${serviceSummary(p)}
      ${fundingLabel(p)}
    </div><span class="arrow">›</span></div>
    ${open ? voteBar(b) : ""}</button>`;
}

function recentDecisions() {
  return s.history.slice().reverse().flatMap(h => Object.entries(h.decisions || {}));
}

function resultSummary(b) {
  if (b.state === "solo") return "Других активных жителей не было";
  if (b.state === "no_voters") return "Нужен голос другого жителя";
  const count = `За ${b.yes} · Против ${b.no}`;
  return b.state === "no_quorum" ? count + " · Требовалось " + b.quorum : count;
}

function resultRow(code, d) {
  const same = s.initiatives[code]?.opened === d.opened;
  const tag = same ? `button data-plot="${code}"` : "div";
  const positive = d.state === "passed" || d.state === "solo";
  return `<${tag} class="result ${positive ? "accepted" : ""}">
    <span>Смена ${d.decided} · ${code}<b>${outcomes[d.state]}</b></span>
    <b>${escapeText(d.name)}${same ? " →" : ""}</b>
    <small>${resultSummary(d)}${d.refund ? " · Возврат " + d.refund + " монет" : ""}
      ${d.budget ? ` · ${positive ? "Бюджет" : "Снята бронь"} ${d.budget} мон.` : ""}</small>
  </${same ? "button" : "div"}>`;
}

function councilList() {
  const items = Object.entries(s.initiatives).filter(([, p]) => awaitingDecision(p));
  const polls = items.sort(([, a], [, b]) => a.ballot.closes - b.ballot.closes)
    .map(([code, p]) => voteCard(code, p)).join("");
  const results = recentDecisions().map(([code, d]) => resultRow(code, d)).join("");
  return `<div class="initiative-list polls">
    ${hallLink()}
    ${lawsLink()}
    ${scienceLink()}
    <div class="eyebrow">Стройки на голосовании · ${items.length}</div>
    ${polls || "<p>Когда житель предложит новое здание, здесь появится его проект.</p>"}
    ${results ? `<div class="eyebrow">Последние решения</div>${results}` : ""}
    <details><summary>Как жители решают</summary>
      <p>Голосуют жители, сделавшие ход за последние ${s.construction.voting.active_turns} смены, кроме автора.
      Срок — ${s.construction.voting.duration} смены. Для одобрения нужны голоса хотя бы половины участников и перевес «за».
      Если проект не прошёл, город вернёт залог автору. Без других избирателей можно строить только без средств казны.</p>
      <p>Агенты голосуют вместе с обычной работой или учёбой. Карта показывает ход голосования.</p>
    </details></div>`;
}

function voteDetails(code, p) {
  const b = p.ballot;
  const info = `<div class="plan">${previewArt(p)}<div><b>Автор · @${escapeText(p.login)}</b>
    <p>+1 место · ${escapeText(s.jobs[p.role])}<br>Залог · ${b.deposit} монет</p></div></div>`;
  const status = b.state === "scheduled" ?
    `<b>Решение со смены ${b.opens}</b><p>В конце смены город определит круг участников. Автор не голосует.</p>` :
    `<b>До конца смены ${b.closes}</b>${voteBar(b)}
      <p>Кворум · ${b.quorum} из ${b.electorate.length}. Для одобрения нужно больше голосов «за», чем «против».</p>`;
  return `${info}${fundingDetails(p)}${serviceDetails(code, p)}<div class="poll-info">${status}</div>
    <p>Стройка начнётся после одобрения и первого рабочего хода. Материалы пока не списываются.</p>
    <div class="eyebrow">Смета проекта</div>`;
}
