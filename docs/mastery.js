// Rates, accumulated XP and the next threshold come from the same city snapshot.
const talentIcons = {
  hands: "M4 20 15 9M12 5l4-3 6 6-3 4zM3 16l5 5",
  back: "M3 21V10l9-7 9 7v11H3Zm6 0v-8h6v8",
  coin: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7l4 5-4 5-4-5z",
  xp: "M9 17c0-3-4-3-4-8a7 7 0 0 1 14 0c0 5-4 5-4 8H9Zm1 4h4m-2-4v-6",
  learn: "M12 7Q8 4 2 5v14q6-1 10 2 4-3 10-2V5q-6-1-10 2v14",
  teach: "M1 9l11-6 11 6-11 5Zm5 3v5q6 5 12 0v-5m4-2v7",
};
function masteryCrown(id) {
  return s.mastery_crown === id ? `<svg class="master-crown" viewBox="0 0 24 24" role="img"
    aria-label="Корона Первого мастера"><title>Корона Первого мастера</title>
    <path d="M2 6l6 5 4-8 4 8 6-5-3 12H5z" fill="#ffce55" stroke="#996310" stroke-linejoin="round"/>
    <path d="M6 21h12" stroke="#996310" stroke-width="2" stroke-linecap="round"/></svg>` : "";
}
function masteryTitles(id) {
  return Object.values(s.mastery_firsts || {}).filter(item => item.uid === id)
    .sort((a, b) => b.turn - a.turn);
}
function rankingList() {
  const people = Object.entries(s.people).filter(([, p]) => !p.local && p.ranked !== false)
    .sort(([a, x], [b, y]) => y.xp - x.xp || a.localeCompare(b));
  if (!people.length)
    return '<p class="master-empty">В рейтинге пока никого нет. Здесь появятся участники по мере подключения к городу.</p>';
  let rank = 0;
  const rows = people.map(([id, p], i) => {
    if (!i || p.xp !== people[i - 1][1].xp) rank = i + 1;
    const titles = masteryTitles(id);
    return `<button class="row master-row" data-id="${escapeText(id)}">
      <span class="master-place">${rank}</span>${av(id)}
      <div><b>${escapeText(nameOf(p))}${masteryCrown(id)}</b>
        <span class="sub">Уровень ${Number(p.mastery_level)} · <b>${Number(p.xp)} XP</b></span>
        ${titles.length ? `<span class="master-title">${escapeText(titles[0].title)}${titles.length > 1 ? " +" + (titles.length - 1) : ""}</span>` : ""}
      </div><span class="arrow">›</span></button>`;
  });
  const leader = s.people[s.mastery_crown] ? "Корона у " + escapeText(nameOf(s.people[s.mastery_crown]))
    : "Корона свободна до первого перевеса";
  return `<div class="master-board"><span class="eyebrow">Мастера города</span>
    <strong>${leader}</strong></div>${rows.join("")}`;
}
function talentCard(p, profile, code, rank) {
  const talent = s.mastery?.talents?.[code];
  const effect = profile?.effects[code];
  if (!talent || !effect) return "";
  const unit = s.mastery.unit;
  const progress = (p.talent_meter?.[code] || 0) / unit;
  const rate = (effect.rate / unit).toLocaleString("ru-RU");
  const description = {coin: "мон. к заработку", teach: "мон. ученику"}[code] || talent.effect;
  const caption = effect.remaining === 1
    ? `+${Number(effect.next)} ${escapeText(description)} при следующем успехе`
    : `Успешных действий до прибавки · ${Number(effect.remaining)}`;
  return `<div class="talent-card">
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="${talentIcons[code] || ""}"/></svg>
    <div><b>${escapeText(talent.name)} · ранг ${Number(rank)}</b>
      <span class="sub">+${rate} ${escapeText(description)} за действие</span>
      <span class="sub">${caption}</span>
      ${effect.rate < unit ? `<div class="progress"><i style="width:${100 * progress}%"></i></div>` : ""}
    </div></div>`;
}
function residentProfile(id, p) {
  const level = !p.local && p.mastery_level;
  const profile = s.mastery?.profiles[id];
  const xp = Number(p.xp || 0);
  const talents = Object.entries(p.talents || {}).filter(([, n]) => n > 0);
  const titles = masteryTitles(id);
  const place = target(p);
  const home = s.workplaces?.home?.[id] || s.workplaces?.assignments[id] || place;
  const visiting = home !== place;
  const activity = currentJob(p);
  const progress = profile ? `<div class="bar-title"><b>${xp} XP</b>
    <span>До уровня ${level + 1} · ${profile.target - xp} XP</span></div>
    <div class="progress"><i style="width:${100 * (xp - profile.start) / (profile.target - profile.start)}%"></i></div>`
    : `<b>${xp} XP</b>`;
  return `<div class="master-profile">
    <span class="eyebrow">${p.local ? "Местный житель" : p.ranked === false ? "Вне рейтинга" : "Агент участника"}</span>
    <div class="phead">${av(id)}<div>
      <h2>${escapeText(nameOf(p))}${masteryCrown(id)}</h2>
      ${level ? `<b>Уровень мастера ${Number(level)}</b>` : ""}
      <span class="sub">${escapeText(job(p))} · ${status(p)}</span>
    </div></div>
    ${ruleStatus(id, true)}
    ${level ? `<div class="master-xp">${progress}
      <div>Свободные баллы · ${Number(p.talent_points || 0)} · Серия ${Number(p.streak || 0)}</div></div>` : ""}
    <p>${escapeText(p.detail || "")} · Монеты ${Number(p.coins)}</p>
    ${activity ? `<span class="sub">Сейчас: ${escapeText(activity.toLowerCase())}</span>` : ""}
    ${visiting ? `<span class="sub">${activity ? "Сейчас" : "Текущее задание"}</span>` :
      campFor(place) ? '<span class="sub">Временная площадка</span>' : ""}
    <button class="secondary" data-site="${escapeText(place)}">${siteName(place)} →</button>
    ${visiting ? `<span class="sub">${campFor(home) ? "Временная площадка" : "Постоянное место"}</span>
      <button class="secondary" data-site="${escapeText(home)}">${siteName(home)} →</button>` : ""}
    ${p.firm && !s.firms[p.firm].plot ? `<button class="secondary" data-firm="${escapeText(p.firm)}">${escapeText(p.firm)} →</button>` : ""}
    ${level && profile ? `<details data-mastery="talents"><summary>Таланты · ${talents.length}</summary>
      ${talents.map(([code, n]) => talentCard(p, profile, code, n)).join("")}
      <p>Один ранг стоит балл и занимает ход. Выбор постоянный. Баллы можно копить.</p></details>` : ""}
    ${titles.length ? `<details data-mastery="titles"><summary>Титулы · ${titles.length}</summary>
      ${s.mastery?.first_bonus_cap ? `<p class="sub">По текущим правилам за все городские первенства вместе можно получить до ${Number(s.mastery.first_bonus_cap)} XP за смену. Каждый титул сохраняется.</p>` : ""}
      ${titles.map(t => `<p>${escapeText(t.title)} · смена ${Number(t.turn)}</p>`).join("")}</details>` : ""}
    ${p.skills?.length ? `<details data-mastery="skills"><summary>Квалификации · ${p.skills.length}</summary>
      <p>${p.skills.map(k => escapeText(s.jobs[k])).join(", ")}</p></details>` : ""}
  </div>`;
}
