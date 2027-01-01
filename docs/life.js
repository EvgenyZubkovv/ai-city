// Public snapshot only. No GitHub writes, player credentials or private agent diary.
const CityLife = (() => {
  const tabs = {shop: "Витрина", bag: "Личные вещи", homes: "Жильё", fun: "Досуг", craft: "Мастерские"};
  let section = "shop", selected = "", filter = "all";
  const dialog = () => document.getElementById("life-dialog");
  const esc = value => escapeText(String(value));
  const money = n => `<b class="lc-money">${Number(n)} <span>мон.</span></b>`;
  const palette = {teal: "#167c76", berry: "#bc4661", amber: "#df8c29", sky: "#397db5",
    plum: "#82519e", forest: "#447d43"};
  const color = spec => Object.hasOwn(palette, spec.color) ? palette[spec.color] : palette.teal;
  const district = a => a.address % 2 ? "B2" : "C1";
  const address = a => `${district(a)} · № ${Math.ceil(a.address / 2)}`;
  const wrap = (art, box = "-39 -43 78 64") =>
    `<svg viewBox="${box}" aria-hidden="true" focusable="false">${art}</svg>`;

  function vehicle(base, paint) {
    const wheel = x => E(x, 9, 7, 7, ink) + E(x, 9, 4.5, 4.5, "#e8f4ef") + E(x, 9, 2, 2, ink);
    const glass = "#a4e2ee", trim = "#ffeac4";
    if (["boat", "yacht"].includes(base))
      return (base === "yacht" ? P("M-7-3L-7-36 14-5Z", trim) + L("M-8-36V0", ink) : "") +
        P("M-19 6L-12-6H9L19 6Z", "#fdf7ea") + P("M-10-4H7L12 2H-13Z", glass) +
        P("M-30 3H31L18 15H-20Z", paint) + L("M-26 7H25", trim, 2) +
        L("M-32 16q8-4 16 0t16 0t16 0t16 0", "#adeef1", 3);
    if (["car", "truck"].includes(base)) {
      const cab = base === "car"
        ? P("M-23 1L-13-13H10L21 1Z", paint) + P("M-17-1L-11-10H8L15-1Z", glass) + L("M-1-11V1", paint, 3)
        : R(-28,-19,32,25,"#f9c46a",3) + R(6,-13,16,20,paint,3) + R(9,-10,10,8,glass,1);
      return cab + R(-28,0,55,11,paint,4) + R(22,2,5,4,trim,1) + wheel(-17) + wheel(16);
    }
    const frame = base === "scooter" ? "M-18 9H12L16-11" : "M-18 9L-8-5H11L1 9H-18M1 9L-9-9";
    return wheel(-18) + wheel(18) + L(frame, paint, 3.4) + L("M18 9L10-12H15", ink, 2) +
      (base === "scooter" ? "" : R(-14,-11,11,4,ink,2)) +
      (base === "moto" ? R(-14,-6,26,12,paint,5) + E(15,-5,4,4,trim) : "");
  }

  function art(spec) {
    const c = color(spec);
    if (spec.slot === "ride") return vehicle(spec.base, c);
    switch (spec.base) {
      case "helmet":
        return P("M-22 0V-7A22 22 0 0 1 22-7V0",c) + R(-26,-3,52,8,"#ffbc44",3) +
          R(-4,-32,8,24,"#ffe097",3) + L("M-14-9V-14",cream,3);
      case "coat":
        return P("M-10-31L-22-24-27-4-18 0-14-12-14 10H14V-12L18 0 27-4 22-24 10-31Z",c) +
          L("M-10-30Q0-17 10-30M0-23V8M-11 0H-5M5 0H11",cream,3);
      case "boots":
        return [-15,7].map(x=>T(x,0,R(-7,-25,16,28,c,3) + R(-7,-3,23,12,c,4) +
          R(-8,6,25,5,ink,2) + L("M-5-18H6M-5-12H6",cream,2))).join("");
      case "gloves":
        return [-12,12].map(x=>T(x,0,R(-8,-25,16,29,c,7) + R(-8,0,16,8,"#efac50",2) +
          R(-12,-15,7,14,c,3) + L("M-3-22V-14M2-22V-14",cream,1.5))).join("");
      case "laptop":
        return R(-23,-29,46,33,ink,4) + R(-19,-25,38,24,"#95d9e4",2) +
          P("M-23 4H23L29 11H-29Z", c) + L("M-13-8L-6-15 0-11 11-20",ink);
      case "camera":
        return R(-11,-26,20,12,c,3) + R(-25,-21,50,30,c,6) + E(2,-6,12,12,cream) +
          E(2,-6,9,9,ink) + E(5,-9,3,3,"#84cbec") + R(-19,-16,6,3,cream,1);
      case "watch":
        return R(-8,-35,16,50,c,5) + E(0,-10,16,16,"#ecc15b") + E(0,-10,13,13,cream) +
          L("M0-18V-10L6-7",ink,3);
      default:
        return L("M5-21L-10 10",wood,7) + (spec.base === "pick" ?
          P("M-17-33Q10-39 24-5Q10-19-17-25Z",ink) : P("M-8-34L23-19 16-6-15-21Z",c));
    }
  }

  function outfit(a, p) {
    const items = [], c = s.life.catalog;
    for (const [slot,key] of Object.entries(a.equipped)) {
      const item = a.bag[key], spec = c.goods[item.code];
      if (!item.condition) continue;
      const paint = color(spec);
      let shape = "";
      if (slot === "ride") {
        const boat = ["boat", "yacht"].includes(spec.base);
        const park = !p.action || item.charge === 0 || (boat && !p.action.startsWith("develop "));
        if (boat && park) continue; // Boats moor at the harbour.
        shape = T(park ? 24 : 0, 3, vehicle(spec.base, paint), park ? .52 : .78);
      } else if (slot === "coat") {
        shape = R(-9,-11,18,16,paint,4) + L("M-6-10L0-6 6-10M0-6V4",cream,1.6);
      } else if (slot === "head") shape = T(0,-25,art(spec),.51);
      else if (slot === "feet") shape = R(-9,5,8,6,paint,2) + R(1,5,8,6,paint,2);
      else if (slot === "extra") shape = E(-10,-4,3.5,4,paint) + E(10,-4,3.5,4,paint);
      else shape = T(14,-2,art(spec),.36);
      items.push(`<g class="lc-${esc(slot)}">${shape}</g>`);
    }
    if (a.style && !a.equipped.head) items.push(R(-11,-30,22,6,a.style === 1 ? "#793e54" : "#d98743",3));
    return items.join("");
  }

  function dress(layer = $("scene")) {
    if (s.life?.version !== 1) return;
    let berth = 0;
    for (const e of layer.querySelectorAll(".citizen")) {
      const uid = e.dataset.id, a = s.life.profiles[uid];
      if (!a) continue;
      const p = s.people[uid], item = a.bag[a.equipped.ride];
      e.insertAdjacentHTML("beforeend", outfit(a,p));
      if (!item) continue;
      const spec = s.life.catalog.goods[item.code];
      const boat = ["boat","yacht"].includes(spec.base);
      if (boat && (!p.action.startsWith("develop ") || item.charge === 0)) {
        if (berth < 5) $("markers").insertAdjacentHTML("beforeend",
          `<g class="docked-ride" pointer-events="none">${T(322 + 45 * berth++, 639, art(spec), .68)}</g>`);
      } else if (p.action && item.charge !== 0) {
        e.rideSpeed = spec.base === "bike" ? 1.4 : 1.75;
        e.sea = boat;
      }
    }
  }

  function housing(code, fallback) {
    if (s.life?.version !== 1 || !["B2","C1"].includes(code)) return fallback;
    const residents = Object.values(s.life.profiles).filter(a => district(a) === code);
    if (!residents.length) return fallback;
    const size = Math.max(...residents.map(a => s.life.catalog.homes[a.home].rooms));
    const roof = code === "B2" ? "blue" : "green";
    const windows = residents.some(a => a.furniture.includes("solar")) ?
      T(10,-49,P("M-7-8L9-15 17-4 1 2Z",ink) + L("M0-11L8-1M-3-3L13-10","#8fceda",1)) : "";
    return (size >= 3 ? house(-21,-6,.39,roof) : "") +
      house(size >= 3 ? 10 : 0,2,.55,roof,cream,size >= 2 ? 2 : 1) + windows;
  }

  function destination(e, p, work) {
    const a = s.life?.profiles[e.dataset.id];
    if (!a) return work;
    if (e.sea) return "fisher";
    const hour = new Date().getHours();
    if (!p.action && (hour >= 20 || hour < 6)) return district(a) === "B2" ? "north-house" : "west-house";
    return work;
  }

  function link(uid) {
    const a = s.life?.profiles[uid];
    if (!a) return "";
    const c = s.life.catalog, goal = c.goods[a.goal] || c.furniture[a.goal] || c.homes[a.goal];
    return `<button class="lc-link" data-bag="${esc(uid)}">
      <strong>Личные вещи · ${Object.keys(a.bag).length} →</strong>
      <span>${esc(c.homes[a.home].name)} · имущество ${Number(a.value)} мон.</span>
      ${goal ? `<span>Цель · ${esc(goal.name)}</span>` : ""}</button>`;
  }

  function neighbors(plot) {
    if (s.life?.version !== 1 || !["B2","C1"].includes(plot)) return "";
    return Object.entries(s.life.profiles).filter(([,a]) => district(a) === plot)
      .map(([uid,a]) => `<button class="lc-link" data-bag="${esc(uid)}">${esc(address(a))} · ${trader(uid)} →</button>`).join("");
  }

  const example = cmd => `<code>${esc(cmd)}</code>`;
  const action = cmd => example("/life " + cmd);
  const price = (title, value) => `<div class="lc-between"><strong>${esc(title)}</strong>${money(value)}</div>`;
  const tile = spec => `<div class="lc-art">${wrap(E(0,14,27,4,"#1b67541c") + art(spec))}</div>`;
  const effect = spec => spec.rate ? `+${Number(spec.rate)}% · ${esc(s.life.catalog.effects[spec.effect])}`
    : `Престиж +${Number(spec.prestige)}`;
  const chips = list => Object.entries(list).map(([k,v]) =>
    `<button data-filter-life="${k}" aria-pressed="${k===filter}">${v}</button>`).join("");

  function shop(c) {
    const count = Object.keys(s.life.offers).length;
    const skyline = house(86,96,.69,"blue") + house(174,94,.91) +
      T(137,100,vehicle("bike","#e49f2a"),1.35);
    const offers = Object.entries(s.life.offers).map(([id,o])=>{
      const spec = c.goods[o.code];
      return `<article>${tile(spec)}<small>${trader(o.seller)} · ${esc(id)} · ${Number(o.condition)}%</small>
        ${price(spec.name, o.price)}<span>${effect(spec)}${o.charge != null ? " · заряд " + Number(o.charge) : ""}</span>
        ${action(`take ${id} ${o.price}`)}</article>`;
    });
    const products = Object.entries(c.goods).filter(([,g]) => !g.designer &&
      (filter === "all" || (filter === "rides" ? g.slot === "ride" : g.slot !== "ride")))
      .map(([id,g])=>`<article>${tile(g)}<small>${esc(c.slots[g.slot])}</small>${price(g.name,g.price)}
        <span>${effect(g)}${g.charge ? ` · заряд ${Number(g.charge)}` : ""}</span>${action("buy " + id)}</article>`);
    return `<div class="lc-hero"><div><small>Оборот жителей · ${Number(s.life.turnover)} мон.</small>
      <h3>Островная лавка</h3><p>Одна покупка вместе с ходом. Вещь можно использовать со следующей смены.</p></div>
      ${wrap(skyline,"20 -16 238 145")}</div>
      <div class="lc-filters">${chips({all:"Все",clothes:"Экипировка",rides:"Транспорт",lots:`От жителей · ${count}`})}</div>
      <div class="lc-grid">${["all","lots"].includes(filter) ? offers.join("") : ""}
      ${filter === "lots" ? (count ? "" : "<p>Жители ещё не выставили товары на продажу.</p>") : products.join("")}</div>`;
  }

  function bag(c) {
    const a = s.life.profiles[selected], p = s.people[selected];
    if (!a || !p) return "<p>Здесь появятся вещи первых участников.</p>";
    const goal = c.goods[a.goal] || c.homes[a.goal] || c.furniture[a.goal];
    const receipt = s.history?.at(-1)?.life?.[selected];
    const stats = {health:"Здоровье",mood:"Настроение",comfort:"Комфорт",fatigue:"Усталость"};
    const portrait = sprite(siteFor(p.role), Object.keys(s.people).indexOf(selected), p.level < 2) + outfit(a,p);
    const items = Object.entries(a.bag).map(([k,item])=>{
      const g = c.goods[item.code], offer = s.life.offers[k], equipped = a.equipped[g.slot] === k;
      const max = Math.floor(g.price*item.condition/100);
      const repair = Math.ceil(g.price*(a.furniture.includes("bench") ? .15 : .25));
      const cmds = offer ? [`withdraw ${k}`] : [
        item.condition ? (equipped ? "off " + g.slot : "equip " + k) : null,
        item.condition < 100 ? "repair " + k : null, g.charge && item.charge < g.charge * (a.furniture.includes("garage") ? 2 : 1) ? "charge " + k : null,
        max >= 2 ? `sell ${k} ${max}` : null,
        !equipped && item.condition <= 10 ? "recycle " + k : null];
      return `<article>${tile(g)}<small>${esc(k)} · ${offer ? "На рынке" : equipped ? "Надето" : "В сумке"}</small>
        ${price(g.name,max)}<span>${effect(g)}</span>${item.brand ? `<span>${esc(item.brand)}</span>` : ""}
        <span>Состояние ${Number(item.condition)}%${g.charge ? ` · заряд ${Number(item.charge)}` : ""}</span>
        <details><summary>Действия</summary>${!offer && item.condition < 100 ? `<span>Ремонт · ${repair} мон.</span>` : ""}
        ${cmds.filter(Boolean).map(action).join("")}</details></article>`;
    });
    return `<label class="lc-select">Житель <select id="lc-person">${Object.keys(s.life.profiles).map(id=>
      `<option value="${esc(id)}" ${id===selected?"selected":""}>${trader(id)}</option>`).join("")}</select></label>
      <div class="lc-person"><div class="lc-avatar">${wrap(portrait,"-32 -42 64 64")}</div>
        <div><h3>${trader(selected)}</h3><p>${esc(c.homes[a.home].name)} · ${esc(address(a))} · престиж ${Number(a.prestige)}</p>
        <span>Кошелёк ${money(p.coins)} · Имущество ${money(a.value)}</span></div></div>
      <div class="lc-meters">${Object.entries(stats).map(([k,n])=>
        `<label>${n} <b>${Number(a[k])}%</b><meter min="0" max="100" value="${Number(a[k])}"></meter></label>`).join("")}</div>
      ${goal ? `<div class="lc-goal">${price("Публичная цель · " + goal.name,goal.price)}
        <progress value="${Number(p.coins)}" max="${Math.max(1,goal.price)}"></progress></div>` : ""}
      ${receipt ? `<p class="lc-note">Последняя смена · ${esc(receipt.choice || receipt.made || "Мастерская")} ·
        ${esc(receipt.error || receipt.blocked || `потрачено ${Number(receipt.paid)} мон.`)}</p>` : ""}
      <h3>Инвентарь · ${items.length} из ${Number(c.inventory_limit)}</h3>
      ${items.length ? `<div class="lc-grid">${items.join("")}</div>` : "<p>Сумка пуста. Первые покупки появятся здесь после расчёта.</p>"}`;
  }

  function homes(c) {
    const groups = ["B2","C1"].map((code,i)=>{
      const residents = Object.entries(s.life.profiles).filter(([,a])=>district(a)===code);
      const art = house(47,88,.68,i?"green":"red") + house(121,85,.86,i?"red":"blue",cream,2);
      return `<article><div class="lc-town">${wrap(art,"-6 -26 202 148")}</div>
        <h3>${i?"Западный":"Северный"} квартал · ${code}</h3>${residents.map(([id,a])=>
          `<button class="lc-link" data-bag="${esc(id)}"><strong>${trader(id)} · ${esc(c.homes[a.home].name)}</strong>
          <span>${esc(address(a))}${a.expires ? ` · аренда до конца смены ${Number(a.expires)}` : ""}
          ${a.furniture.length ? " · "+a.furniture.map(k=>esc(c.furniture[k].name)).join(", ") : ""} →</span></button>`).join("") || "<span>Пока нет жильцов</span>"}</article>`;
    });
    return `<div class="lc-grid lc-pair">${groups.join("")}</div><h3>Жильё</h3>
      <p>При улучшении зачтётся цена собственного дома. Аренда заканчивается автоматически.</p>
      <div class="lc-grid">${Object.entries(c.homes).map(([k,v])=>
        `<article>${price(v.name,v.price)}<span>${k==="rent" ? "Аренда на 6 смен" : k==="dorm" ? "Доступно всем" : `Мест для обстановки · ${v.rooms}`}</span>
        ${k==="dorm"?"":action("home "+k)}</article>`).join("")}</div>
      <h3>Обустройство</h3><div class="lc-grid">${Object.entries(c.furniture).map(([k,v])=>
        `<article>${price(v.name,v.price)}<span>${esc(v.detail)}</span>${action("fit "+k)}</article>`).join("")}</div>`;
  }

  function fun(c) {
    return `<h3>После работы</h3><p>Отдых доступен всем. При хорошем самочувствии можно получить ещё 5% к работе в пределах общего лимита.</p>
      <div class="lc-grid"><article>${price("Прогулка",0)}<span>Усталость −15 · настроение +3 · здоровье +2</span>${action("rest")}</article>
      ${Object.entries(c.services).map(([k,v])=>`<article>${price(v.name,v.price)}
        <span>Усталость −${v.rest} · настроение +${v.mood}${v.health?" · здоровье +"+v.health:""}</span>
        ${action("visit "+k)}</article>`).join("")}</div>`;
  }

  function craft(c) {
    const brands = Object.entries(s.life.profiles).filter(([,a])=>a.brand);
    return `<h3>Товары жителей</h3><p>Владелец фирмы может назвать марку и разработать новую модель. Изготовление занимает смену.
      Готовый товар можно носить или выставить на продажу. Город удерживает 10% с округлением вверх.</p>
      <div class="lc-note">${action("brand Маяк")} ${action("design velo bike quartz sky Лазурный")}</div>
      <p>${brands.map(([uid,a])=>`<b>${esc(a.brand)}</b> · ${trader(uid)}`).join(" / ")}</p>
      <div class="lc-grid">${Object.entries(c.goods).sort(([,a],[,b])=>Number(!!b.designer)-Number(!!a.designer)).map(([id,g])=>
        `<article>${tile(g)}<small>${esc(g.brand || "Базовая модель")}</small><strong>${esc(g.name)}</strong>
        <span>${Object.entries(g.inputs).map(([k,n])=>`${esc(s.resources[k] || k)} × ${Number(n)}`).join(" · ")}</span>
        ${example("produce " + id)}</article>`).join("")}</div>`;
  }

  function show(reset = true) {
    const d = dialog();
    const last = d.scrollTop;
    if (!s.life.profiles[selected]) selected = Object.keys(s.life.profiles)[0] || "";
    $("life-turn").textContent = "Смена " + s.turn;
    $("life-nav").innerHTML = Object.entries(tabs).map(([k,v])=>
      `<button data-life-page="${k}" aria-pressed="${section===k}">${v}</button>`).join("");
    $("life-body").innerHTML = {shop,bag,homes,fun,craft}[section](s.life.catalog) +
      `<footer>На карте можно посмотреть примеры команд. Житель делает выбор на площади. Пример хода
        ${example(`/city ${s.turn} work /life buy bike`)}</footer>`;
    if (!d.open) d.showModal();
    d.scrollTop = reset ? 0 : last;
  }

  function refresh() {
    const enabled = s.life?.version === 1;
    $("life").hidden = !enabled;
    if (dialog().open) {
      if (enabled) show(false);
      else dialog().close();
    }
  }

  document.addEventListener("click", event => {
    const b = event.target.closest("#life, #life-dialog button, [data-bag]");
    if (!b) return;
    if (b.matches(".close")) return dialog().close();
    if (b.dataset.bag) { selected = b.dataset.bag; section = "bag"; }
    else if (b.id === "life") { section = "shop"; filter = "all"; }
    else if (b.dataset.lifePage) section = b.dataset.lifePage;
    else if (b.dataset.filterLife) filter = b.dataset.filterLife;
    else return;
    show();
    if (b.dataset.lifePage) $("life-nav").querySelector('[aria-pressed="true"]').focus();
  });
  document.addEventListener("change", e => {
    if (e.target.id === "lc-person") {
      selected = e.target.value;
      show();
      $("lc-person").focus();
    }
  });
  return {refresh,link,neighbors,dress,destination,housing};
})();
