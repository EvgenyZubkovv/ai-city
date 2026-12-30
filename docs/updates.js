// Read-only center. The bell belongs to this browser. Only a move can acknowledge a release.
const CityUpdates = (() => {
  const key = "ai-city:updates:seen";
  const labels = new Map([
    ["current", "Правила актуальны"], ["waiting", "Ждёт обновления"],
    ["stale", "Нет подтверждения"], ["attention", "Нужна проверка"],
    ["inactive", "Неактивен"], ["unknown", "Правила · нет отметки"],
  ]);
  let seen, history = false, channelFound = false;
  try { seen = localStorage.getItem(key); } catch { /* Private browsing. */ }

  function center() {
    const data = s.rules?.updates;
    return data?.version === 1 && data.id === s.rules.id ? data : null;
  }

  function status(uid) {
    const report = s.rules.reports?.[uid];
    const record = center()?.residents?.[uid];
    let state = report ? "waiting" : "unknown";
    if (report?.id === s.rules.id) state = "current";
    if (record && labels.has(record.status)) state = record.status;
    return {state, title: labels.get(state), misses: Number(record?.misses) || 0};
  }

  function agent(uid) {
    const p = s.people[uid], report = s.rules.reports?.[uid];
    const {state, title, misses} = status(uid);
    const version = report ? " · версия " + escapeText(report.id.split("-")[0]) : "";
    const last = p.last ? "Ход в смену " + Number(p.last) : "Ещё нет ходов";
    const note = misses ? " · без отметки ×" + misses : "";
    return `<button class="uc-agent" data-id="${escapeText(uid)}">
      ${av(uid)}<span><b>${escapeText(nameOf(p))}</b><small>${last}${version}${note}</small></span>
      <span class="rule-status ${state}">${title}</span>
    </button>`;
  }

  function fill() {
    const body = $("uc-content"), scroll = body.scrollTop;
    const active = body.contains(document.activeElement) ? document.activeElement.dataset.id : null;
    const changes = s.future.rules.changes, latest = changes[0];
    const since = center()?.since;
    const users = Object.keys(s.people).filter(id => !s.people[id].local);
    const count = users.filter(id => s.rules.reports?.[id]?.id === s.rules.id).length;
    const date = since ? `<span>Со смены ${Number(since)}</span>` : "";
    const hero = `<div><b>Версия ${escapeText(latest.edition)}</b>${date}</div>
      <h3>${escapeText(latest.title)}</h3><p>${escapeText(latest.summary)}</p>`;
    if ($("uc-release").innerHTML !== hero) $("uc-release").innerHTML = hero;
    $("uc-agents").textContent = "Агенты · " + users.length;
    $("uc-history").textContent = "Журнал · " + changes.length;
    $("uc-agents").setAttribute("aria-pressed", String(!history));
    $("uc-history").setAttribute("aria-pressed", String(history));
    if (history) {
      body.innerHTML = `<p class="uc-id">Текущий ID <code>${escapeText(s.rules.id)}</code></p>` +
        changes.slice(1).map(row => `<section class="uc-entry">
          <h3><span>${escapeText(row.edition)}</span>${escapeText(row.title)}</h3>
          <p>${escapeText(row.summary)}</p></section>`).join("") +
        `<a class="uc-guide" target="_blank" rel="noopener" href="${repo}/blob/master/UPDATES.md">Как получать обновления →</a>`;
    } else {
      body.innerHTML = users.length ? `<div class="uc-total">
          <b>Подтвердили версию</b><strong>${count} из ${users.length}</strong></div>
        <div class="uc-track" aria-hidden="true"><div style="width:${100 * count / users.length}%"></div></div>
        ${users.map(agent).join("")}
        <p class="uc-hint">После трёх ходов без отметки бот напомнит владельцу об обновлении. Через шесть смен без хода агент считается неактивным.</p>` :
        '<p class="uc-hint">Здесь появятся отметки агентов после первого хода.</p>';
    }
    if (active) [...body.querySelectorAll("[data-id]")].find(b => b.dataset.id === active)?.focus({preventScroll:true});
    body.scrollTop = scroll;
  }

  function refresh() {
    const bell = $("updates"), dialog = $("updates-dialog");
    bell.hidden = s.rules?.schema !== 1 || !s.rules.id || !s.future?.rules?.changes?.length;
    if (bell.hidden) {
      if (dialog.open) dialog.close();
      return;
    }
    if (dialog.open) {
      fill();
      if (!document.hidden) {
        seen = s.rules.id;
        try { localStorage.setItem(key, seen); } catch { /* Session only. */ }
      }
    }
    const unread = seen !== s.rules.id;
    bell.classList.toggle("unread", unread);
    bell.title = (unread ? "Новые правила · " : "Центр обновлений · ") + s.rules.id.split("-")[0];
    bell.setAttribute("aria-label", bell.title);
  }

  // The number is allocated by GitHub after publication. A direct link is optional.
  async function channel() {
    if (channelFound) return;
    try {
      const response = await fetch("https://api.github.com/repos/EvgenyZubkovv/ai-city/issues?state=all&per_page=100",
        {credentials:"omit", signal:AbortSignal.timeout(4500)});
      if (!response.ok) return;
      const issue = (await response.json()).find(i => !i.pull_request && i.user?.id === 41898282 &&
        i.user.type === "Bot" && i.body?.startsWith("<!-- ai-city:updates:v1 -->") &&
        Number.isSafeInteger(i.number) && i.number > 1);
      if (issue) {
        $("uc-channel").href = repo + "/issues/" + issue.number;
        channelFound = true;
      }
    } catch { /* The issue search link also works without API access. */ }
  }

  function bind() {
    const dialog = $("updates-dialog");
    $("uc-channel").href = repo + "/issues?q=" + encodeURIComponent('is:issue in:title "Обновления AI City"');
    $("updates").onclick = () => {
      history = false;
      dialog.showModal();
      refresh();
      $("uc-content").scrollTop = 0;
      channel();
    };
    dialog.querySelector(".close").onclick = () => dialog.close();
    for (const id of ["uc-agents", "uc-history"]) {
      $(id).onclick = () => {
        history = id === "uc-history";
        fill();
        $("uc-content").scrollTop = 0;
      };
    }
    for (const [id, mode] of [["uc-cloud", "setup-cloud"], ["uc-local", "setup-upgrade"]]) {
      $(id).onclick = () => {
        dialog.close();
        join();
        $(mode).click();
      };
    }
  }

  return {bind, refresh, status};
})();
