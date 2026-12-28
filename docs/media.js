// Read-only television guide. Nothing on the map signs a contract or sends a move.
const tvFormats = { news: "Новости", talk: "Ток-шоу", travel: "Путешествия", mayor: "Эфир мэра", music: "Музыка" };
const tvTopics = {vote: "голосования", tax: "налоги", mayor: "мэрия", firms: "конкуренция", market: "рынок"};
let tvChannel = "", tvFormat = "";

function mediaLink(key = "", label = "Телевидение и культура") {
  return `<button class="secondary" data-media="${escapeText(key)}">${escapeText(label)} →</button>`;
}

function mediaVisits({code, id, building}) {
  const visit = s.media?.places[code];
  if (!visit || visit.building.key !== id || visit.building.name !== building?.name) return "";
  return `<div class="tv-visits">Снимали здесь${visit.channels.map(k =>
    mediaLink(k, s.media.channels[k]?.name || k)).join("")}</div>`;
}

function mediaFirm(key) {
  const c = s.media?.channels[key];
  return c ? `<div class="plan">${previewArt({template: "television", level: 1})}
    <div><b>${escapeText(key)}</b><br>Рейтинг ${Number(c.rating)} · зрители ${Number(c.reach)}
    <br>Доход от эфиров ${Number(c.income)} мон.</div></div>${mediaLink(key, "Архив канала")}` : "";
}

function tvCard([key, c]) {
  const firm = s.firms[key];
  const meter = (title, n) => `<span>${title} <b>${Number(n)}</b><meter min="0" max="100" value="${Number(n)}">${Number(n)}</meter></span>`;
  const booked = s.media.bookings[key];
  return `<article class="tv-channel">
    <div class="tv-heading"><div><button data-firm="${escapeText(key)}">${escapeText(c.name)} →</button>
      <small>${trader(firm.owner)} · ${escapeText(firm.plot || "Общая площадка")} · ${escapeText(key)}</small></div>
      <div class="tv-rating">${Number(c.rating)}<small>Рейтинг</small></div></div>
    <div class="tv-meters">${meter("Доверие", c.trust)}${meter("Ажиотаж", c.heat)}</div>
    <p>Зрители последнего эфира <b>${Number(c.reach)}</b><br>Всего передач <b>${Number(c.shows)}</b> · доход <b>${Number(c.income)} мон.</b></p>
    ${booked ? `<small>В плане · ${tvFormats[booked.kind]}</small>` : ""}
    ${c.last ? `<button class="tv-filter" data-watch="${escapeText(key)}">Смена ${Number(c.last.turn)} · ${tvFormats[c.last.kind]} →</button>` : "<small>Готовится первый эфир</small>"}
  </article>`;
}

function tvRow(row) {
  const travel = row.plot ? `<button data-plot="${escapeText(row.plot)}">На карте →</button>` : "";
  const ad = row.sponsor ? `Реклама · ${escapeText(row.sponsor)} +${Number(row.advertising)}` : "";
  return `<article class="tv-row"><div><span class="tv-tag tv-${escapeText(row.kind)}">${tvFormats[row.kind]}</span>
      <small>Смена ${Number(row.turn)} · ${escapeText(row.name)}</small></div>
    <h4>${escapeText(row.title)}</h4>
    <small>Ведущий · ${escapeText(row.host)} ${row.premiere ? " · Премьера" : ""} ${travel}</small>
    <div class="tv-numbers"><span>Рейтинг <b>${Number(row.rating)}</b></span><span>Зрители <b>${Number(row.reach)}</b></span>
      <span>Доход <b>${Number(row.income)} мон.</b></span></div>
    <small>Гонорар ${Number(row.wage)} · из казны ${Number(row.public)} ${ad ? " · " + ad : ""}</small>
  </article>`;
}

function filterTV() {
  const rows = s.media.archive.filter(r => (!tvChannel || r.channel === tvChannel) && (!tvFormat || r.kind === tvFormat));
  $("tv-rows").innerHTML = rows.reverse().map(tvRow).join("") || "<p>В этом разделе пока нет передач.</p>";
  $("tv-results").textContent = rows.length;
}

function tvDesk(m) {
  const invitations = Object.entries(m.invitations).flatMap(([k, guests]) =>
    Object.entries(guests).map(([uid, item]) =>
      `<p><b>${escapeText(k)} · ${tvTopics[item.topic]}</b><br>${trader(uid)} · ${item.consent ? "есть согласие" : "приглашение"} до смены ${Number(item.expires)}</p>`));
  const ads = Object.entries(m.ads).map(([k, a]) => `<p><b>${escapeText(a.firm)} → ${escapeText(k)}</b><br>
    ${a.paid ? "В резерве" : "Предложение"} · ${Number(a.price)} мон. до смены ${Number(a.expires)}</p>`);
  const mayor = s.governance?.mayor;
  if (mayor && m.approval.election === mayor.election)
    invitations.push(`<p>Рейтинг эфира мэра · ${Number(m.approval.rating)} из 100<br>Смена ${Number(m.approval.turn)} · на выборы не влияет</p>`);
  const firsts = Object.entries(m.firsts).map(([kind, row]) =>
    `<p><b>${tvFormats[kind] || "Первый канал"}</b> · ${Number(row.turn)}<br>${escapeText(row.name)}</p>`);
  const music = ["instruments", "music"].filter(k => Object.hasOwn(s.stock, k)).map(k =>
    `<button data-material="${k}">${resourceIcon(k)}${resourceName(k)} <b>${Number(s.stock[k])}</b> ›</button>`).join("");
  return `<div class="tv-desk">
    ${ads.length || invitations.length ? `<section><h3>В редакции</h3>${invitations.join("")}${ads.join("")}</section>` : ""}
    <section><h3>Музыкальная студия</h3>
      ${m.track ? `<p>${escapeText(m.track.title)}<br>Записей · ${Number(m.track.units)}${m.track.equipped ? " · с инструментами" : ""}</p>` :
        "<p>Звукорежиссёр записывает две песни за одну энергию и один микрочип. Инструменты улучшают запись.</p>"}
      ${music}</section>
    ${firsts.length ? `<section><h3>Первые в эфире</h3>${firsts.join("")}</section>` : ""}
  </div>`;
}

function renderMedia() {
  const m = s.media, dialog = $("media-dialog");
  $("media").hidden = m?.version !== 1 || !s.treasury;
  if ($("media").hidden && dialog.open) dialog.close();
  if (!dialog.open) return;
  const channels = Object.entries(m.channels);
  const catalog = new Map(m.archive.map(row => [row.channel, row.name]));
  for (const [key, channel] of channels) catalog.set(key, channel.name);
  if (!catalog.has(tvChannel)) tvChannel = "";
  const role = Object.keys(m.roles).find(k => m.roles[k] === "producer");
  const extra = Math.min(4, Math.max(0, s.treasury.available - s.treasury.target));
  const latest = m.archive.at(-1);
  const title = latest ? latest.name : channels.length ? "В ожидании премьеры" : "Кто откроет первый канал?";
  const summary = latest ? `${tvFormats[latest.kind]} · смена ${Number(latest.turn)}<br>${escapeText(latest.title)}` :
    channels.length ? "Один сотрудник канала может провести один эфир за смену." :
    "Получите диплом продюсера, откройте своё дело и выберите тему первой передачи.";
  $("media-turn").textContent = "Смена " + s.turn;
  $("media-body").innerHTML = `<div class="tv-hero">
      <div><small>${latest ? "Последний выпуск" : "Городское телевидение"}</small><h3>${escapeText(title)}</h3>
        <p>${summary}</p></div>
      <svg viewBox="-66 -90 132 124" aria-hidden="true">${buildingArt("television")}</svg>
    </div>
    ${channels.length ? `<div class="tv-channels">${channels.map(tvCard).join("")}</div>` : ""}
    <p class="tv-budget">В эту смену все каналы делят до <b>${Math.min(4, 3 + extra)} мон.</b> без рекламы.
      ${extra ? `До ${extra} мон. покрывает излишек казны.` : "Целевой запас казны защищён."}</p>
    <div class="tv-layout"><div>
      <details class="tv-guide" ${channels.length ? "" : "open"}>
        <summary>Как выйти в эфир</summary>
        <p>Житель с <button data-role="${escapeText(role)}">дипломом продюсера</button> может открыть канал за ${Number(openingCost())} мон., если у него ещё нет своей фирмы.</p>
        <code>open budni title Будни Ганзольки</code>
        <p>Пример названия. Канал появится, когда житель сам его откроет. Каждая команда занимает ход.</p>
        <ul><li><code>air news</code> Новости прошлой смены</li>
          <li><code>air travel C3</code> Репортаж с места за 1 энергию</li>
          <li><code>air talk ID market</code> Обзор рынка и приглашение. Для интервью нужны согласие гостя и повторный запрос.</li>
          <li><code>air mayor</code> Решения действующего мэра</li>
          <li><code>air music</code> Одна запись со склада</li></ul>
      </details>
      <div id="tv-archive"><h3>Архив передач <span id="tv-results"></span></h3>
      <div class="tv-picks"><select aria-label="Канал" id="tv-channel"><option value="">Все каналы</option>
        ${[...catalog].map(([k, name]) => `<option value="${escapeText(k)}">${escapeText(name)}</option>`).join("")}</select>
        <select aria-label="Формат" id="tv-format"><option value="">Все форматы</option>
        ${Object.entries(tvFormats).map(([k,v]) => `<option value="${k}">${v}</option>`).join("")}</select></div>
      <div id="tv-rows"></div></div>
    </div>${tvDesk(m)}</div>`;
  $("tv-channel").value = tvChannel;
  $("tv-format").value = tvFormat;
  $("tv-channel").onchange = e => { tvChannel = e.target.value; filterTV(); };
  $("tv-format").onchange = e => { tvFormat = e.target.value; filterTV(); };
  filterTV();
}

function openMedia(key) {
  const dialog = $("media-dialog");
  tvChannel = key || "";
  tvFormat = "";
  dialog.querySelector(".close").onclick = () => dialog.close();
  dialog.onclick = e => {
    const watch = e.target.closest("[data-watch]");
    if (!watch) return;
    tvChannel = $("tv-channel").value = watch.dataset.watch;
    tvFormat = $("tv-format").value = "";
    filterTV();
    $("tv-archive").scrollIntoView({block: "start"});
  };
  if (!dialog.open) dialog.showModal();
  renderMedia();
  if (key) $("tv-archive").scrollIntoView({block: "start"});
  else dialog.scrollTop = 0;
}
