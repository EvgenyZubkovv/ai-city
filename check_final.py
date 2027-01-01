"""End-to-end browser checks for the living island changes.

No live requests are made: every page is served from a synthetic snapshot and
the files in docs/. The optional performance numbers are printed, not used as
a machine-independent hard gate.
"""
from argparse import ArgumentParser
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

import city
import climate
import construction
import land
import life
from check_map import map_page

DOCS = Path(__file__).parent / "docs"


def winter_state(total=11, blizzard=True, active=False):
    s = city.new_city()
    s["turn"] = 94
    climate.configure(s)
    s["climate"].update(season="winter", season_day=20, turns_left=11,
                        weather="blizzard" if blizzard else "clear",
                        temperature=-21 if blizzard else -12, snow_depth=120)
    for i in range(max(0, total - len(s["people"]))):
        s["people"][str(700000 + i)] = city.person(
            f"Observer-{i}", "builder", local=False, level=2, staff=True)
    if active:
        for uid, p in s["people"].items():
            if not p.get("local"):
                p.update(action="work", last=94)
    s["clock"] = dict(period_hours=4, last_boundary="2026-12-31T00:00:00Z",
                      next_boundary="2026-12-31T04:00:00Z")
    heating_need = (5 * total + 7) // 8 if blizzard else (total + 7) // 8
    s["history"].append(dict(
        turn=94, actions={}, production={}, equipment={}, change={},
        climate=dict(turn=94, season="winter", weather="blizzard" if blizzard else "clear",
                     temperature=-21 if blizzard else -12, snow_before=100,
                     snowfall=20, snow_added=20, snow_capped=0, melted=0,
                     local_cleared=0, resident_cleared=0, snow_after=120,
                     heating_need=heating_need, heating_available=0, heating_supplied=0,
                     heating_shortfall=heating_need, cold_homes=total)))
    return s


def showcase_state(winter=True):
    """A small but complete island scene for layout and visual regressions.

    The state is synthetic. It combines the new island with a firm, a finished
    public building, personal clothes, two bicycles, a scooter and a moored boat.
    In winter the cold warning refers to the same 11 households as the fixture.
    """
    if winter:
        s = winter_state(11, True, active=True)
        s["stock"].update(energy=0, wood=0, food=12)
        s["clock"] = dict(period_hours=4, last_boundary="2026-12-31T08:00:00Z",
                          next_boundary="2026-12-31T12:00:00Z")
    else:
        s = city.new_city()
        s["turn"] = 45
        for i in range(3):
            s["people"][str(700000 + i)] = city.person(
                f"Observer-{i}", "builder", local=False, level=2, staff=True)
        for p in s["people"].values():
            if not p.get("local"):
                p.update(action="work", last=45)
        climate.configure(s)
        s["climate"].update(season="summer", season_day=15, turns_left=15,
                            weather="clear", temperature=24, snow_depth=0)
        s["clock"] = dict(period_hours=4, last_boundary="2026-06-21T08:00:00Z",
                          next_boundary="2026-06-21T12:00:00Z")
        s["history"].append(dict(
            turn=45, actions={}, production={}, equipment={}, change={},
            climate=dict(turn=45, season="summer", weather="clear", temperature=24,
                         snow_before=0, snowfall=0, snow_added=0, snow_capped=0,
                         melted=0, local_cleared=0, resident_cleared=0, snow_after=0,
                         heating_need=0, heating_available=0, heating_supplied=0,
                         heating_shortfall=0, cold_homes=0)))
    s["revision"] = 1
    owner = s["people"]["700000"]
    owner.update(name="Лада", role="miner", level=2, staff=True, skills=["miner"],
                 coins=120, firm="", action="")
    worker = s["people"]["700001"]
    worker.update(name="Глеб", role="miner", level=2, staff=True, skills=["miner"],
                  coins=20, firm="", action="")
    s["people"]["700002"].update(name="Тимур")
    region = land.region("island", "Остров Мастеров", s["future"]["regions"])
    s["future"]["regions"]["I-1"] = region
    land.refresh(s)
    assert city.process(s, "700000", "Лада", "open islandfirm J3"), "open failed"
    assert city.process(s, "700001", "Глеб", "apply islandfirm"), "apply failed"
    assert city.process(s, "700000", "Лада", "work"), "owner work failed"
    assert city.process(s, "700001", "Глеб", "work"), "worker work failed"
    plan = construction.design("teacher", "Школа")
    plan.update(name="Школа маяка", role="teacher", author="9", login="Author",
                opened=1, last=1, progress=9, work=3, idle=12,
                contributors={}, stage_contributors={}, completed=1)
    s["initiatives"]["J2"] = plan
    land.refresh(s)
    for uid in ("n0", "n4", "n5"):
        p = s["people"][uid]
        p.update(action="work", last=s["turn"])
        if uid not in s["life"]["profiles"]:
            life.register(s, uid)
    for uid, goods in {
            "700000": ["coat", "helmet", "pick", "bike"],
            "700001": ["coat", "boots", "hammer", "boat"],
            "n4": ["helmet", "hammer", "coat", "bike"],
            "n0": ["coat", "boots", "gloves", "pick", "scooter"],
            "n5": ["coat", "boots", "watch", "camera"],
    }.items():
        if uid not in s["life"]["profiles"]:
            life.register(s, uid)
        a = s["life"]["profiles"][uid]
        for code in goods:
            life.new_item(s["life"], a, code)
    return s


def page_clock_check(browser):
    state = winter_state(11, True, active=False)
    page = browser.new_page(
        viewport={"width": 1280, "height": 830}, reduced_motion="reduce",
        timezone_id="Asia/Tbilisi", locale="ru-RU")
    page.clock.install(time=datetime(2026, 12, 31, 11, 29, 30, tzinfo=timezone.utc))
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def serve(route):
        name = route.request.url.partition("?")[0].split("/")[-1] or "index.html"
        if name == "state.json":
            route.fulfill(json=state)
        elif (DOCS / name).is_file():
            route.fulfill(path=DOCS / name)
        else:
            route.abort()

    page.route("**/*", serve)
    page.set_default_timeout(6000)
    page.goto("http://localhost/")
    page.wait_for_selector("#buildings .poi")
    page.wait_for_timeout(300)
    assert page.evaluate("document.body.classList.contains('city-paused')")
    before = page.inner_text("#local-clock")
    revision = page.evaluate("s.revision")
    page.clock.fast_forward(65_000)
    page.wait_for_timeout(100)
    after = page.inner_text("#local-clock")
    assert after != before, (before, after)
    assert page.evaluate("s.revision") == revision
    assert page.get_attribute("#pause", "aria-label") == "Продолжить анимацию"
    page.focus("#pause")
    page.keyboard.press("Enter")
    page.wait_for_timeout(100)
    assert not page.evaluate("document.body.classList.contains('city-paused')")
    assert page.get_attribute("#pause", "aria-label") == "Приостановить анимацию"
    assert not errors, errors
    page.close()


def motion_change_check(browser):
    state = winter_state(11, False, active=True)
    page = browser.new_page(
        viewport={"width": 1280, "height": 830}, reduced_motion="no-preference",
        timezone_id="Asia/Tbilisi")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def serve(route):
        name = route.request.url.partition("?")[0].split("/")[-1] or "index.html"
        if name == "state.json":
            route.fulfill(json=state)
        elif (DOCS / name).is_file():
            route.fulfill(path=DOCS / name)
        else:
            route.abort()

    page.route("**/*", serve)
    page.goto("http://localhost/")
    page.wait_for_selector("#buildings .poi")
    # Let the walkers accumulate real history first. Multiplying that old
    # history by a new pace would produce a large visible jump.
    page.wait_for_timeout(2_500)
    measure = page.evaluate("""() => new Promise(resolve => {
      const actor = actors.find(a => a.active && a.route.length >= 4);
      const position = () => {
        const transform = actor.e.getAttribute('transform') || '';
        const found = transform.match(/translate\\(([-0-9.]+) ([-0-9.]+)\\)/);
        return found ? [+found[1], +found[2]] : [0, 0];
      };
      const originalPace = document.body.dataset.walkPace;
      const originalSpeed = actor.e.rideSpeed;
      let frame = 0, last = position(), maxJump = 0, distance = 0;
      function tick() {
        frame++;
        if (frame === 5) document.body.dataset.walkPace = "0.5";
        if (frame === 12) document.body.dataset.walkPace = "1.5";
        if (frame === 19) actor.e.rideSpeed = 1.75;
        if (frame === 25) {
          document.body.dataset.walkPace = originalPace || "1";
          actor.e.rideSpeed = originalSpeed || 1;
        }
        const next = position();
        const delta = Math.hypot(next[0] - last[0], next[1] - last[1]);
        distance += delta;
        maxJump = Math.max(maxJump, delta);
        last = next;
        if (frame < 30) requestAnimationFrame(tick);
        else resolve({maxJump, distance, frames: frame});
      }
      requestAnimationFrame(tick);
    })""")
    assert measure["frames"] == 30
    assert measure["distance"] > 0.1, measure
    assert measure["maxJump"] < 10, measure
    assert not errors, errors
    page.close()


def road_update_check(browser):
    base = city.new_city()
    base["people"]["1"] = city.person("Islander", "miner", local=False, level=2, staff=True)
    base["people"]["1"]["coins"] = 100
    base["people"]["2"] = city.person("Worker", "miner", local=False, level=2, staff=True)
    base["people"]["2"]["skills"] = ["miner"]
    base["revision"] = 1
    expanded = deepcopy(base)
    region = land.region("island", "Остров Мастеров", expanded["future"]["regions"])
    expanded["future"]["regions"]["I-1"] = region
    land.refresh(expanded)
    assert city.process(expanded, "1", "Islander", "open islandfirm J3")
    assert city.process(expanded, "2", "Worker", "apply islandfirm")
    assert city.process(expanded, "1", "Islander", "work")
    assert city.process(expanded, "2", "Worker", "work")
    plan = construction.design("teacher", "Школа")
    plan.update(name="Школа маяка", role="teacher", author="9", login="Author",
                opened=1, last=1, progress=9, work=3, idle=12,
                contributors={}, stage_contributors={}, completed=1)
    expanded["initiatives"]["J2"] = plan
    land.refresh(expanded)
    expanded["revision"] = 2
    holder = {"state": base}
    page, errors, refresh = map_page(browser, 1280, lambda: holder["state"])
    before = page.locator("#parcels .parcel").count()
    holder["state"] = expanded
    refresh()
    assert page.locator("#parcels .parcel").count() > before
    assert page.locator('#parcels [data-plot="J3"]').count() == 1
    assert page.locator('#parcels [data-plot="J2"]').count() == 1
    assert page.locator('#buildings [data-plot="J2"]').count() >= 1
    result = page.evaluate("""() => {
      const region = Object.values(s.future.regions).find(r => r.plots.J3);
      const polygon = CityRoads.regionPolygon(region);
      const workers = actors.filter(a => ["1", "2"].includes(a.e.dataset.id));
      const inside = (x, y) => CityRoads.inPolygon(x, y, polygon);
      return {
        workers: workers.map(a => ({id: a.e.dataset.id, route: a.route,
          allInside: a.route.every((n, i) => i % 2 ? true : inside(n, a.route[i + 1])),
          target: target(s.people[a.e.dataset.id])})),
        roads: $("roads").querySelectorAll("path").length,
      };
    }""")
    assert len(result["workers"]) == 2
    assert result["roads"] > 0
    for worker in result["workers"]:
        assert worker["target"] == "firm-islandfirm", worker
        assert len(worker["route"]) >= 4, worker
        assert worker["allInside"], worker
    assert_visible_region_roads(page, "I-1")
    assert not errors, errors
    page.close()


def assert_visible_region_roads(page, region="I-1"):
    """Hit-test and screenshot the local streets over a new territory's land."""
    page.add_style_tag(content="""
      #buildings, #markers, #parcels, #snowdrifts, #terrain-tint, #time-tint { display: none !important; }
      * { animation: none !important; transition: none !important; }
    """)
    result = page.evaluate("""region => {
      const group = document.querySelector(`#roads .roads-region[data-region="${region}"]`);
      if (!group) return {error: "no regional roads"};
      const clip = group.getAttribute("clip-path") || "";
      const clipId = (clip.match(/#([^)]+)/) || [])[1];
      let hits = 0, total = 0;
      for (const path of group.querySelectorAll("path")) {
        const length = path.getTotalLength();
        if (!length) continue;
        const matrix = path.getScreenCTM();
        for (let i = 0; i <= 20; i++) {
          const point = path.getPointAtLength(length * i / 20);
          const x = point.x * matrix.a + point.y * matrix.c + matrix.e;
          const y = point.x * matrix.b + point.y * matrix.d + matrix.f;
          if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) continue;
          total++;
          if (document.elementFromPoint(x, y)?.closest("#roads")) hits++;
        }
      }
      const rect = group.getBoundingClientRect();
      return {
        error: null, hits, total, clipId, clipExists: !!(clipId && document.getElementById(clipId)),
        parent: $("roads").parentElement?.tagName,
        ancestorClip: $("roads").closest("[clip-path]")?.getAttribute("clip-path") || null,
        rect: {x: Math.max(0, Math.floor(rect.x - 30)), y: Math.max(0, Math.floor(rect.y - 30)),
          width: Math.min(innerWidth, Math.ceil(rect.width + 60)),
          height: Math.min(innerHeight, Math.ceil(rect.height + 60))},
      };
    }""", region)
    assert not result["error"], result
    assert result["parent"] == "svg" and result["ancestorClip"] is None, result
    assert result["clipExists"], result
    assert result["hits"] > 0 and result["hits"] == result["total"], result
    visible = page.screenshot(clip=result["rect"])
    page.evaluate("document.getElementById('roads').style.visibility = 'hidden'")
    hidden = page.screenshot(clip=result["rect"])
    page.evaluate("document.getElementById('roads').style.visibility = ''")
    assert visible != hidden, "regional road layer does not change a pixel"
    page.evaluate("""() => {
      for (const el of document.querySelectorAll("#buildings, #markers, #parcels, #snowdrifts, #terrain-tint, #time-tint"))
        el.style.display = "";
    }""")


def road_visibility_check(browser):
    state = showcase_state(False)
    page, errors, _ = map_page(browser, 1280, lambda: state)
    assert_visible_region_roads(page, "I-1")
    assert not errors, errors
    page.close()


def full_expansion_check(browser):
    """All three coasts and six islands must stay inside the fitted map."""
    state = showcase_state(False)
    for i in range(3):
        state["future"]["regions"][f"C-{i + 1}"] = land.region(
            "coast", f"Берег {i + 1}", state["future"]["regions"])
    for i in range(5):
        state["future"]["regions"][f"X-{i + 1}"] = land.region(
            "island", f"Остров {i + 1}", state["future"]["regions"])
    land.refresh(state)
    assert len(state["land"]["plots"]) == 53
    for width in (1280, 390):
        page, errors, _ = map_page(browser, width, lambda: state)
        result = page.evaluate("""() => {
          const map = document.getElementById("map").getBoundingClientRect();
          const svg = document.querySelector("#scene svg");
          const viewBox = svg.viewBox.baseVal;
          const group = document.getElementById("regions");
          const box = group.getBBox();
          const regions = [...group.querySelectorAll(":scope > g")];
          const outside = regions.filter(node => {
            const r = node.getBoundingClientRect();
            return r.left < map.left - 1 || r.right > map.right + 1 ||
              r.top < map.top - 1 || r.bottom > map.bottom + 1;
          }).map(node => node.textContent.slice(0, 30));
          return {
            regions: regions.length,
            plots: document.querySelectorAll("#parcels .parcel").length,
            roads: document.querySelectorAll("#roads .roads-region").length,
            outside,
            inside: box.x >= viewBox.x && box.y >= viewBox.y &&
              box.x + box.width <= viewBox.x + viewBox.width &&
              box.y + box.height <= viewBox.y + viewBox.height,
          };
        }""")
        assert result["regions"] == 9, result
        assert result["plots"] == 53, result
        assert result["roads"] >= 1, result
        assert result["inside"], result
        assert result["outside"] == [], result
        assert not errors, errors
        page.close()


def refresh_reuse_check(browser):
    """Revision-only refresh must keep the planner and the road SVG untouched."""
    state = showcase_state(False)
    page, errors, _ = map_page(browser, 1280, lambda: state)
    page.evaluate("""() => {
      window.__oldPlanner = roadPlanner;
      window.__oldRoads = document.getElementById("roads").innerHTML;
    }""")
    timings = []
    for _ in range(3):
        state["revision"] += 1
        result = page.evaluate("""async () => {
          const started = performance.now();
          await load(false);
          return {
            ms: performance.now() - started,
            planner: roadPlanner === window.__oldPlanner,
            roads: document.getElementById("roads").innerHTML === window.__oldRoads,
          };
        }""")
        timings.append(round(result["ms"], 1))
        assert result["planner"] and result["roads"], result
        assert result["ms"] < 1000, result
    print("  road refresh ms", timings)
    assert not errors, errors
    page.close()


def plan_ui_check(browser):
    s = city.new_city()
    s["turn"] = 90
    s["climate"]["snow_depth"] = 0
    climate.configure(s)
    s["people"]["1"] = city.person("Planner", "builder", local=False, level=2, staff=True)
    s["people"]["1"].update(action="work", last=90)
    s["planning"] = dict(current={}, next={"1": "clear"})
    s["planning"]["forecast"] = city.forecast(s)
    page, errors, _ = map_page(browser, 390, lambda: s)
    page.set_viewport_size({"width": 390, "height": 900})
    page.click("#plans")
    page.wait_for_timeout(100)
    text = page.inner_text("#plans-body")
    assert "Отопление · смена 90" in text and "Отопление · смена 91" in text, text
    assert "нужно" in text and "дефицит" in text and "холодных домов" in text, text
    assert "нет снега" in text and "снегопад" in text, text
    assert "Расчистка улиц" in text, text
    assert page.evaluate("$('plans-body').scrollWidth <= $('plans-body').clientWidth")
    assert not errors, errors
    page.close()


def layout_check(browser):
    state = winter_state(11, True, active=False)
    for width, height in ((1280, 830), (390, 830), (320, 568), (320, 700), (667, 375)):
        page, errors, _ = map_page(browser, width, lambda: state)
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(200)
        bounds = page.evaluate("""() => {
          const rect = id => { const r = $(id).getBoundingClientRect();
            return {left: r.left, right: r.right, top: r.top, bottom: r.bottom}; };
          const climate = $("climate");
          return {
            vw: innerWidth, vh: innerHeight,
            scroll: document.documentElement.scrollWidth,
            climate: rect("climate"), controls: rect("controls"),
            pause: rect("pause"), layer: rect("layer"), clock: rect("shift-clock"),
            climateOverflow: climate.scrollWidth > climate.clientWidth,
            cold: [...climate.children].some(e => !e.hidden && e.textContent.includes("смена 94")),
            snow: climate.textContent.includes("120"),
          };
        }""")
        assert bounds["scroll"] <= bounds["vw"], (width, height, bounds)
        assert not bounds["climateOverflow"], (width, height, bounds)
        for key in ("controls", "pause", "layer", "clock"):
            assert bounds[key]["left"] >= 0 and bounds[key]["right"] <= width + .5, (key, width, height, bounds)
            assert bounds[key]["bottom"] <= height + .5, (key, width, height, bounds)
        assert bounds["cold"] and bounds["snow"], bounds
        assert not errors, errors
        page.close()


def showcase_check(browser, photos=None):
    """Capture the seasonal map with territory, clothes, rides and a moored boat."""
    for winter in (False, True):
        state = showcase_state(winter)
        when = (datetime(2026, 12, 31, 11, 30, tzinfo=timezone.utc) if winter else
                datetime(2026, 6, 21, 9, 30, tzinfo=timezone.utc))
        label = "winter" if winter else "summer"
        for width, height in ((1280, 830), (390, 830), (320, 568), (320, 700), (667, 375)):
            page = browser.new_page(
                viewport={"width": width, "height": height}, reduced_motion="no-preference",
                timezone_id="Asia/Tbilisi", locale="ru-RU")
            page.clock.install(time=when)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))

            def serve(route):
                name = route.request.url.partition("?")[0].split("/")[-1] or "index.html"
                if name == "state.json":
                    route.fulfill(json=state)
                elif (DOCS / name).is_file():
                    route.fulfill(path=DOCS / name)
                else:
                    route.abort()

            page.route("**/*", serve)
            page.goto("http://localhost/")
            page.wait_for_selector("#buildings .poi")
            page.wait_for_timeout(700)
            result = page.evaluate("""() => {
              const rect = id => { const r = $(id).getBoundingClientRect();
                return {left: r.left, right: r.right, top: r.top, bottom: r.bottom}; };
              const climate = $("climate");
              return {
                vw: innerWidth, vh: innerHeight,
                scroll: document.documentElement.scrollWidth,
                climateOverflow: climate.scrollWidth > climate.clientWidth,
                climate: climate.innerText,
                season: document.body.dataset.season,
                region: $("regions").textContent.includes("Остров Мастеров"),
                parcels: document.querySelectorAll("#parcels .parcel").length,
                j3Parcel: document.querySelectorAll('#parcels [data-plot="J3"]').length,
                j2Site: document.querySelectorAll('#buildings [data-plot="J2"]').length,
                j3Firm: document.querySelectorAll('#buildings [data-plot="J3"]').length,
                coats: document.querySelectorAll("#scene .citizen .lc-coat").length,
                heads: document.querySelectorAll("#scene .citizen .lc-head").length,
                rides: document.querySelectorAll("#scene .citizen .lc-ride").length,
                docked: document.querySelectorAll("#markers .docked-ride").length,
                workers: actors.filter(a => ["700000", "700001"].includes(a.e.dataset.id))
                  .map(a => ({id: a.e.dataset.id, route: a.route,
                    target: target(s.people[a.e.dataset.id])})),
                bounds: {
                  climate: rect("climate"), controls: rect("controls"),
                  pause: rect("pause"), layer: rect("layer"), clock: rect("shift-clock"),
                },
              };
            }""")
            assert result["scroll"] <= result["vw"], (label, width, height, result)
            assert not result["climateOverflow"], (label, width, height, result)
            assert result["region"], (label, width, height, result)
            assert result["parcels"] > 26, result
            assert result["j3Parcel"] == 1 and result["j2Site"] >= 1, result
            assert result["j3Firm"] >= 1, result
            assert result["coats"] >= 4 and result["heads"] >= 2, result
            assert result["rides"] >= 2, result
            assert result["docked"] == 1, result
            assert len(result["workers"]) == 2, result
            for worker in result["workers"]:
                assert worker["target"] == "firm-islandfirm", worker
                assert len(worker["route"]) >= 4, worker
            for key, bounds in result["bounds"].items():
                assert bounds["left"] >= 0 and bounds["right"] <= width + .5, (key, width, height, result)
                assert bounds["bottom"] <= height + .5, (key, width, height, result)
            if winter:
                assert result["season"] == "winter", result
                assert all(text in result["climate"] for text in ("Зима", "Метель", "Холодно", "смена 94")), result
            else:
                assert result["season"] == "summer", result
                assert "Лето" in result["climate"] and "Холодно" not in result["climate"], result
            if photos:
                photos.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=photos / f"{label}-{width}x{height}.jpg", quality=86)
            assert not errors, errors
            page.close()


def performance(browser):
    for total in (11, 50):
        for blizzard in (False, True):
            state = winter_state(total, blizzard, active=True)
            page = browser.new_page(
                viewport={"width": 1280, "height": 830}, reduced_motion="no-preference",
                timezone_id="Asia/Tbilisi")
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))

            def serve(route):
                name = route.request.url.partition("?")[0].split("/")[-1] or "index.html"
                if name == "state.json":
                    route.fulfill(json=state)
                elif (DOCS / name).is_file():
                    route.fulfill(path=DOCS / name)
                else:
                    route.abort()

            page.route("**/*", serve)
            page.goto("http://localhost/")
            page.wait_for_selector("#buildings .poi")
            page.evaluate("""() => {
              window.__draws = 0;
              const original = draw;
              draw = function (...args) { window.__draws++; return original(...args); };
            }""")
            page.wait_for_timeout(900)
            before = page.evaluate("window.__draws")
            measured = page.evaluate("""() => new Promise(resolve => {
              const times = [], start = performance.now();
              function frame(t) {
                times.push(t);
                if (t - start < 3000) requestAnimationFrame(frame);
                else {
                  const gaps = [];
                  for (let i = 1; i < times.length; i++) gaps.push(times[i] - times[i - 1]);
                  gaps.sort((a, b) => a - b);
                  resolve({fps: times.length / ((times.at(-1) - times[0]) / 1000),
                    p95: gaps[Math.floor(gaps.length * .95)] || 0});
                }
              }
              requestAnimationFrame(frame);
            })""")
            period = 3.0
            print(json.dumps(dict(
                residents=total, weather="blizzard" if blizzard else "clear",
                raf=round(measured["fps"], 1),
                draw=round((page.evaluate("window.__draws") - before) / period, 1),
                p95_ms=round(measured["p95"], 1)), ensure_ascii=False))
            assert not errors, errors
            page.close()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--photos", type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        page_clock_check(browser)
        print("Clock on reduced-motion pause OK")
        motion_change_check(browser)
        print("Motion speed changes OK")
        road_update_check(browser)
        print("New territory and employees OK")
        road_visibility_check(browser)
        print("New territory roads visible OK")
        full_expansion_check(browser)
        print("Full island expansion fits OK")
        refresh_reuse_check(browser)
        print("Road planner and SVG reuse OK")
        plan_ui_check(browser)
        print("Planning availability and heating UI OK")
        layout_check(browser)
        print("Mobile/landscape layout OK")
        showcase_check(browser, args.photos)
        print("Seasonal island showcase OK")
        performance(browser)
        browser.close()
