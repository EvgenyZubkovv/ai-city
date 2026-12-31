// A local view of public volunteer programs. Nothing here creates a move or a permanent duty.
const CityPrograms = (() => {
  const esc = x => escapeText(String(x));
  const rules = () => s.future?.rules?.society?.programs;
  const enabled = () => Boolean(s.society?.programs && rules()?.terms);
  const items = () => enabled() ? Object.entries(s.society.programs) : [];
  const forAxis = axis => items().find(([, p]) => p.metric === axis)?.[0];
  const sign = axis => axis === "tension" ? -1 : 1;
  const delta = value => (value > 0 ? "+" : "") + Number(value);
  const goal = p => (p.metric === "tension" ? "≤ " : "≥ ") + Number(p.target);
  const shifts = (n, required) => Number(n) >= required ? Number(n) + " ✓" : Number(n) + " / " + Number(required);
  const ids = ["cp-axis", "cp-goal", "cp-term", "cp-name"];

  function link(axis) {
    if (!enabled()) return "";
    const key = forAxis(axis);
    if (!key && !possible(axis)) return "";
    return `<button data-section="programs" data-program-axis="${esc(axis)}">
      ${key ? "Программа " + esc(key) : "Предложить программу"} →</button>`;
  }

  function range(axis) {
    const score = Number(s.society.scores[axis]), k = sign(axis);
    const a = score + k * rules().min_gain, b = score + k * rules().max_gain;
    return {score, min: Math.max(0, Math.min(a,b)), max: Math.min(100, Math.max(a,b)), initial: a};
  }

  function possible(axis) {
    const {min, max} = range(axis);
    return min <= max && !forAxis(axis);
  }

  function form(options) {
    const empty = !items().length;
    return `<details id="cp-start"${empty ? " open" : ""}>
      <summary>Предложить программу</summary>
      <p>Выберите, что улучшить и как это сделать. Одна программа на автора и на показатель. Организация не обязательна.</p>
      <div class="cp-fields">
        <label>Показатель<select id="cp-axis">${options(s.society.names)}</select></label>
        <label>Цель<input id="cp-goal" type="number" step="1" inputmode="numeric"></label>
        <label>Срок, смен<select id="cp-term">${rules().terms.map(n => `<option>${Number(n)}</option>`).join("")}</select></label>
      </div>
      <p id="cp-range"></p>
      <label>Замысел жителей<input id="cp-name" maxlength="120" placeholder="Например, открыть школу навигации"></label>
      <code id="cp-command" aria-live="polite"></code>
      <p>В ход можно включить одну команду /civic. Карта ничего не отправляет.</p>
    </details>`;
  }

  function preview(reset) {
    const axis = $("cp-axis").value, key = forAxis(axis);
    const {score, min, max, initial} = range(axis);
    const field = $("cp-goal"), text = $("cp-name").value.trim();
    field.min = min;
    field.max = max;
    if (reset) field.value = possible(axis) ? initial : "";
    const limit = key ? "Уже есть программа " + key :
      min > max ? "Показатель близок к пределу" : "";
    $("cp-range").textContent = limit || `Сейчас ${score} · цель от ${min} до ${max} · ${sign(axis) < 0 ? "снижаем" : "повышаем"} показатель`;
    const valid = /^[А-Яа-яЁёA-Za-z0-9 ,.!?«»()—–-]{2,120}$/.test(text) &&
      /[А-Яа-яЁёA-Za-z]/.test(text) && !/[\p{L}\d]\.[\p{L}\d]/u.test(text);
    $("cp-command").textContent = limit ? "Выберите другой показатель." :
      !field.value || !field.validity.valid ? "Укажите целое число в допустимых пределах." :
      !valid ? "От 2 до 120 знаков. Без личных данных, команд и ссылок." :
      `/civic program ${axis} ${Number(field.value)} ${$("cp-term").value} ${text}`;
  }

  function draft() {
    if (!$("cp-start")) return null;
    return {open: $("cp-start").open, fields: ids.map(id => $(id).value),
            focus: document.activeElement?.id, caret: $("cp-name").selectionStart};
  }

  function restore(saved) {
    if (saved) {
      $("cp-start").open = saved.open;
      ids.forEach((id, i) => { $(id).value = saved.fields[i]; });
      if (ids.includes(saved.focus)) $(saved.focus).focus({preventScroll: true});
      $("cp-name").setSelectionRange(saved.caret, saved.caret);
    } else {
      const first = Object.keys(s.society.names).find(possible);
      if (first) $("cp-axis").value = first;
    }
    preview(!saved);
  }

  function select(axis) {
    const key = forAxis(axis);
    if (key) return $("sc-" + key).scrollIntoView({block: "center"});
    $("cp-start").open = true;
    $("cp-axis").value = axis;
    preview(true);
    $("cp-name").focus({preventScroll: true});
    $("cp-start").scrollIntoView({block: "center"});
  }

  function commands(key, p) {
    const cmd = `/civic volunteer ${esc(key)}`;
    const groups = Object.entries(s.society.groups).flatMap(([code, g]) =>
      g.services.map((v, i) => v.metric === p.metric && v.audience === "all" ?
        `<div class="sc-service"><button data-society="${esc(code)}">${esc(g.name)} →</button>
        · ${esc(v.name)}<code>${cmd} ${esc(code)} ${i+1}</code></div>` : "")).join("");
    const pending = Object.values(s.society.pending || {}).filter(r =>
      typeof r.civic === "string" && r.civic.split(" ").slice(0,2).join(" ") === "volunteer " + key);
    return `<details><summary>Как участвовать · заявок на смену ${pending.length}</summary>
      <p>Лично · до 1 пункта. Только на эту смену, без взносов и выплат.</p><code>${cmd}</code>
      ${groups ? "<p>От службы · до 2 пунктов. Нужны действующее членство и общедоступная услуга.</p>" + groups :
        `<p>Общедоступной услуги пока нет.</p><button data-section="found" data-axis="${esc(p.metric)}">Создать службу →</button>`}
      ${!p.last_work ? `<p>До начала работы автор может отозвать программу.</p><code>/civic retract ${esc(key)}</code>` : ""}
      </details>`;
  }

  function card([key, p], user) {
    const score = Number(s.society.scores[p.metric]), n = Object.keys(p.workers).length;
    const percent = Math.max(0, Math.min(100, 100*(score-p.start)/(p.target-p.start)));
    const need = Math.min(Number(p.due), Number(p.last_work || p.opened) + rules().idle_limit);
    const done = p.last_result;
    return `<article class="cp-card" id="sc-${esc(key)}">
      <div class="sc-line"><span class="cp-chip">${esc(key)} · ${esc(s.society.names[p.metric])}</span>
      <small>До конца смены ${Number(p.due)}</small></div>
      <h3>${esc(p.text)}</h3>
      <div class="sc-line"><span>Автор · ${user(p.author)}</span><span>Участников · ${n}</span></div>
      <div class="cp-track">
        <div class="sc-line"><span>Старт ${Number(p.start)}</span><b>Сейчас ${score}</b><span>Цель ${goal(p)}</span></div>
        <progress value="${percent}" max="100" aria-label="Продвижение от старта к цели"></progress>
        <div class="sc-line"><span>Смен с эффектом <b>${shifts(p.useful, rules().useful_shifts)}</b></span>
          <span>Цель удержана <b>${shifts(p.streak, rules().hold_shifts)}</b></span></div>
      </div>
      <p>${done ? `Вклад в смену ${Number(done.turn)} · <b>${delta(done.change)}</b> &nbsp; За всё время · <b>${delta(sign(p.metric)*p.impact)}</b>` :
                  "Программа открыта. Нужны добровольцы."}</p>
      ${done?.units > Math.abs(done.change) ? "<p>Часть помощи не изменила показатель из-за лимита услуг или границы шкалы.</p>" : ""}
      ${need <= s.turn ? `<p class="sc-warning">${s.turn >= p.due ? "Последняя смена программы." : "Без участия в эту смену программа закроется."}</p>` : ""}
      ${commands(key, p)}</article>`;
  }

  function panel(user, options) {
    const rows = items().sort((a,b) => a[1].due-b[1].due);
    const archive = s.society.program_log || [];
    const states = {completed:"Цель достигнута", expired:"Срок истёк", inactive:"Нет добровольцев",
                    cancelled:"Отозвана", departed:"Автор уехал"};
    return `<div class="cp-head"><h3>Городские программы</h3>
      <p>Нужен вклад добровольцев в ${Number(rules().useful_shifts)} сменах. Удержите цель ${Number(rules().hold_shifts)} смены подряд.
      Общий вклад до ${Number(rules().per_shift)} пунктов за смену. После ${Number(rules().idle_limit)} смен без участия программа закрывается.</p></div>
      ${form(options)}
      ${rows.length ? `<div class="cp-grid">${rows.map(p => card(p, user)).join("")}</div>` : ""}
      ${archive.length ? "<h3>Завершённые программы</h3>" : ""}
      ${archive.slice().reverse().map(p => `<article class="sc-result">
        <div class="sc-line"><b>${esc(p.id)} · ${esc(p.text)}</b><small>${esc(states[p.status])} · смена ${Number(p.turn)}</small></div>
        <p>${esc(s.society.names[p.metric])} ${Number(p.start)} → ${Number(p.final)} · цель ${goal(p)} · вклад ${delta(sign(p.metric)*p.impact)} · участников ${Number(p.contributors)}</p>
      </article>`).join("")}`;
  }

  return {enabled, items, panel, preview, draft, restore, select, link};
})();
