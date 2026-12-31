"""Optional end-to-end check with Playwright and Chromium. No live requests."""
from datetime import datetime
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

import city
import check_future
import land
import mastery
from production import BASIC, install
from test_city import post

DOCS = Path(__file__).parent / "docs"


def map_page(browser, width, current):
    page = browser.new_page(viewport={"width": width, "height": 830}, reduced_motion="reduce",
                            timezone_id="Asia/Tbilisi")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def serve(route):
        name = route.request.url.partition("?")[0].split("/")[-1] or "index.html"
        if name == "city-client":
            import json
            policy = dict(schema=1, serial=1, sha="a"*40, paused=False, revoked=[], expires=4102444800,
                          repo="EvgenyZubkovv/ai-city")
            route.fulfill(json=dict(body="```json\n" + json.dumps(dict(policy=policy, signature="fixture")) + "\n```"))
        elif name == "state.json":
            route.fulfill(json=current())
        elif (DOCS / name).is_file():
            route.fulfill(path=DOCS / name)
        else:
            route.abort()

    def refresh():
        state = current()
        state["revision"] += 1
        if page.is_visible("dialog[open]"):
            page.evaluate("load()")  # Periodic refresh while the modal covers the controls.
        else:
            page.click("#refresh")
        page.wait_for_function("n => s.revision === n", arg=state["revision"])

    page.route("**/*", serve)
    page.set_default_timeout(6000)
    page.goto("http://localhost/")
    page.wait_for_selector("#buildings .poi")
    return page, errors, refresh


def check(browser, width):
    state = city.new_city()
    del state["land"]  # Pages can deploy before the initial sync.
    del state["construction"], state["initiatives"]
    del state["market"]
    del state["treasury"]
    del state["laws"]
    del state["governance"]
    del state["planning"]
    del state["future"]
    for role in state.pop("science")["roles"]:
        del state["jobs"][role], state["limits"][role]
    del state["resources"]
    state["stock"] = {k: state["stock"][k] for k in BASIC}
    for role in set(state["recipes"]) - {"baker"}:
        del state["jobs"][role], state["recipes"][role], state["limits"][role]
    page, errors, refresh = map_page(browser, width, lambda: state)
    assert page.locator("#parcels .parcel").count() == len(land.CATALOG["plots"])
    assert page.is_hidden("#initiatives")
    assert page.is_hidden("#market")
    assert page.is_hidden("#treasury")
    assert page.is_hidden("#council")
    assert page.is_hidden("#hall")
    assert page.is_hidden("#plans")
    assert page.is_hidden("#future")
    assert page.is_hidden("#science")
    assert page.is_hidden("#shift-clock")
    assert not page.locator("#scene .beacon").count()
    page.click("#warehouse")
    assert page.locator("#inventory button").count() == 3
    assert "Пекарь" in page.inner_text("#chain")
    page.keyboard.press("Escape")
    page.click("#project")
    assert "Приморский маяк" in page.inner_text("#detail")
    city.migrate(state)
    state["progress"] = 23
    city.resolve(state, "2026-01-01T10:00:00Z")
    refresh()
    assert "Построено" in page.inner_text("#detail")
    assert page.locator("#scene .beacon").count() == 1
    assert "Крытый рынок" in page.inner_text("#project")
    page.click("#project")
    page.click("#detail [data-market]")
    assert "Заказов пока нет" in page.inner_text("#contracts")
    page.keyboard.press("Escape")
    page.click("#layer")
    page.click("[data-filter=free]")
    assert page.locator("#feed [data-plot]").count() == 6
    page.focus('#parcels [data-plot="C4"]')
    page.keyboard.press("Enter")
    assert "Свободный участок" in page.inner_text("#detail")

    state["people"]["77"] = city.person("Tester-77", "chipmaker")
    state["people"]["77"]["coins"] = 10
    city.accept(state, [post(77, "open office C4", state["turn"])])
    refresh()
    assert "Tester-77" in page.inner_text("#detail")
    assert page.locator("#feed [data-plot]").count() == 5
    page.click("[data-tab=firms]")
    page.click("#feed [data-firm=office]")
    assert "C4" in page.inner_text("#detail")
    page.click("#detail [data-material=chips]")
    assert page.locator("#chain .stage").count() >= 3
    assert page.locator("#chain .recipe").count() >= 4
    assert page.locator("#chain .good.short").count()
    assert page.evaluate('["industry","chain","inventory"].every(id => $(id).scrollWidth <= $(id).clientWidth)')
    page.click("#chain .formula [data-material=metal]")
    assert "Кузнец" in page.inner_text("#chain .uses")
    page.click("#chain [data-role=chipmaker]")
    assert page.is_hidden("#industry")
    assert "Кремний" in page.inner_text("#detail")
    page.click("#detail [data-material=chips]")

    # A new recipe and a shortage arrive with the dialog still open.
    install(state, {"test-glazier": dict(name="Стекольщик-тест", site="engineer", inputs={"quartz": 1},
                                         outputs={"test-pane": 2}, resources={"test-pane": "Пробное стекло"})})
    city.resolve(state, "2026-01-01T11:00:00Z")
    state["revision"] += 1
    page.evaluate("load()")
    assert "Микрочипы" in page.inner_text("#chain h3")
    assert "простоев 1" in page.inner_text("#chain")
    page.click("#inventory [data-material=test-pane]")
    assert page.locator("#chain .selected-good svg").count()
    assert "Стекольщик" in page.inner_text("#chain")
    assert "undefined" not in page.inner_text("#industry")
    page.click("#industry .close")
    page.click("#detail [data-firm=office]")
    page.click("#detail [data-id]")
    assert "Уровень мастера 1" in page.inner_text("#detail")
    page.click("#detail [data-site]")
    assert "Вакансии" in page.inner_text("#detail")
    page.keyboard.press("Escape")
    assert page.is_hidden("#detail")
    page.click("#plus")
    page.click("#reset")
    page.click("#join")
    page.wait_for_function("() => !document.getElementById('copy').disabled")
    prompt = page.evaluate("residentPrompt('')")
    assert "client_trust.py" in prompt and "--pin " + "a"*40 in prompt
    assert all(flag in prompt for flag in ("--mastery", "--future", "--chat", "--pr", "--media"))
    assert page.locator(".setup-actions input").count() == 0
    assert "одного черновика PR за 72 часа" in page.inner_text("#modal")
    assert "смена длится 4 часа" in page.inner_text("#modal")
    assert "за 72 часа" in prompt
    page.keyboard.press("Escape")

    # Keep one plot open across proposal, voting, work, shortage and completion.
    page.click("#initiatives")
    assert page.locator("#scene .build-site:visible").count() == len(land.project_sites())
    page.click('#feed [data-plot="F2"]')
    assert "propose chipmaker F2" in page.inner_text("#detail")
    state["people"]["88"] = dict(city.person("Tester-88", "builder"), coins=6)
    city.accept(state, [post(88, "propose chipmaker F2 Фабрика маяка", state["turn"])])
    refresh()
    assert "Фабрика маяка" in page.inner_text("#detail")
    assert "Предложено" in page.inner_text("#feed")
    assert page.locator("#parcels .proposed").count() == 1
    assert "Tester-88" in page.inner_text("#detail")
    city.resolve(state, "2026-01-01T12:00:00Z")
    refresh()
    assert page.is_visible("#detail .poll-info")
    assert "build F2" not in page.inner_text("#detail")
    assert page.locator("#parcels .ballot").count() == 1
    assert page.inner_text("#vote-count") == "1"
    page.click("#council")
    assert "Явка 0 из 1" in page.inner_text("#feed")
    page.click('#feed .vote-card[data-plot="F2"]')
    city.accept(state, [post(77, "vote F2 yes", state["turn"])])
    refresh()
    assert "За 1" in page.inner_text("#detail .tally")
    assert "build F2" not in page.inner_text("#detail")
    assert page.evaluate('["civic-tabs","detail","feed"].every(id => $(id).scrollWidth <= $(id).clientWidth)')
    city.resolve(state, "2026-01-01T12:30:00Z")
    refresh()
    assert "build F2" in page.inner_text("#detail")
    assert "Одобрено" in page.inner_text("#detail")
    assert "Одобрено" in page.inner_text("#feed .result")
    assert page.inner_text("#vote-count") == "0"
    for progress in (3, 6, 6, 9):
        if progress == 9:
            state["stock"].update(tools=5, metal=5)
        city.accept(state, [post(88, "build F2", state["turn"])])
        city.resolve(state, "2026-01-01T13:00:00Z")
        refresh()
        assert f"{progress} / 9" in page.inner_text("#detail")
        assert page.evaluate('$("detail").scrollWidth <= $("detail").clientWidth')
        if state["history"][-1]["construction"]["F2"].get("blocked"):
            assert page.locator("#detail .budget .short").count() == 2
            page.click("#detail [data-material=metal]")
            assert "Металл" in page.inner_text("#chain h3")
            page.click('#chain .uses [data-plot="F2"]')
            assert "Фабрика маяка" in page.inner_text("#detail")
    assert "+1 городское место" in page.inner_text("#detail")
    assert page.locator('#parcels .ready[data-plot="F2"]').count()
    page.click("#detail [data-role=chipmaker]")
    assert "Микроэлектроник" in page.inner_text("#detail")

    # A rejected plan becomes a free site with an explanation and a refund.
    city.accept(state, [post(88, "propose teacher F3", state["turn"]), post(77, "work", state["turn"])])
    city.resolve(state, "2026-01-01T14:00:00Z")
    refresh()
    page.click('#feed .vote-card[data-plot="F3"]')
    city.accept(state, [post(77, "vote F3 no", state["turn"])])
    city.resolve(state, "2026-01-01T15:00:00Z")
    refresh()
    assert "Отклонено" in page.inner_text("#detail")
    assert "Возврат 6 монет" in page.inner_text("#feed")
    assert "propose chipmaker F3" in page.inner_text("#detail")
    assert page.locator('#parcels .site[data-plot="F3"]').count() == 1
    page.click("#layer")
    page.click("[data-filter=site]")
    assert page.locator("#feed [data-plot]").count() == len(land.project_sites()) - 1

    # New addresses and names must come from the snapshot, never from JS or HTML.
    state["land"]["buildings"]["north-house"]["name"] = '<img src="bad">'
    state["land"]["plots"]["B2"]["x"] += 4
    refresh()
    page.click("[data-tab=plots]")
    page.click('#feed [data-plot="B2"]')
    assert '<img src="bad">' in page.inner_text("#detail")
    assert "X 382" in page.inner_text("#detail")
    assert not page.locator("#detail img").count()
    page.keyboard.press("Escape")

    # A cached snapshot must show a delay, not silently roll the deadline forward.
    state["opened"] = "2026-12-24T09:22:49Z"
    page.clock.set_fixed_time(datetime.fromisoformat("2026-12-24T11:59:59Z"))
    refresh()
    assert "16:00" in page.inner_text("#clock-label")
    assert "12:00 UTC" in page.inner_text("#next")
    assert page.inner_text("#countdown") == "00:00:01"
    page.clock.set_fixed_time(datetime.fromisoformat("2026-12-24T12:15:00Z"))
    page.wait_for_selector("#shift-clock.late")
    assert "Задержка" in page.inner_text("#clock-label")
    assert page.inner_text("#countdown") == "00:15:00"
    assert "12:00 UTC" in page.inner_text("#next")
    city.advance(state, [], "tick", "2026-12-24T12:15:00Z")
    refresh()
    assert page.inner_text("#turn") == str(state["turn"])
    assert "20:00" in page.inner_text("#clock-label")
    assert "16:00 UTC" in page.inner_text("#next")
    assert page.inner_text("#countdown") == "03:45:00"
    assert not page.locator("#shift-clock.late").count()
    # During deployment an explicit old deadline takes precedence over the fallback.
    clock = state.pop("clock")
    refresh()
    assert "16:00 UTC" in page.inner_text("#next")
    state["clock"] = dict(period_hours=4, last_boundary="2026-12-24T12:17:00Z",
                          next_boundary="2026-12-24T16:17:00Z")
    refresh()
    assert "16:17 UTC" in page.inner_text("#next")
    assert "20:17" in page.inner_text("#clock-label")
    state["clock"] = clock
    refresh()

    # Only the synthetic city advances. Exploring routes on the map is read-only.
    revision = state["revision"]
    state = city.new_city()
    state["revision"] = revision
    state["stock"].update(food=70, wood=40, energy=45)
    for uid in (3, 4):
        state["people"][str(uid)] = dict(city.person(f"Tester-{uid}", "builder"), coins=6)
    refresh()
    page.click("#initiatives")
    page.click('#feed .open-sites [data-plot="F1"]')
    assert "design F1 port" in page.inner_text("#detail")
    assert "design F1 make" in page.inner_text("#detail")
    city.accept(state, [post(3, "design F1 port"), post(4, "design F2 make builder wood:2,metal:1 tools:2 Артель")])
    city.resolve(state, "2026-01-01T10:00:00Z")
    refresh()
    assert "После открытия" in page.inner_text("#detail .facility")
    assert "trade F1" not in page.inner_text("#detail")
    page.click('#feed .vote-card[data-plot="F2"]')
    assert "Инструменты" in page.inner_text("#detail .facility")
    assert "operate F2" not in page.inner_text("#detail")
    city.accept(state, [post(3, "vote F2 yes", 2), post(4, "vote F1 yes", 2)])
    city.resolve(state, "2026-01-01T11:00:00Z")
    for _ in range(3):
        city.accept(state, [post(3, "build F1", state["turn"]), post(4, "build F2", state["turn"])])
        city.resolve(state, "2026-01-01T12:00:00Z")
    refresh()
    assert "operate F2" in page.inner_text("#detail")
    page.click('#feed .project-card[data-plot="F1"]')
    assert "trade F1 food ore" in page.inner_text("#detail")
    page.select_option(".trade-picker label:first-child select", "ore")
    assert "trade F1 ore ore" not in page.inner_text("#detail")
    page.select_option(".trade-picker label:last-child select", "metal")
    assert "trade F1 ore metal" in page.inner_text("#detail")
    assert "не хватает сырья" in page.inner_text("#detail")
    assert page.evaluate('!Object.keys(s.claimed).length && $("detail").scrollWidth <= $("detail").clientWidth')
    city.accept(state, [post(3, "trade F1 food metal", 6), post(4, "operate F2", 6)])
    refresh()
    assert "Занято" in page.inner_text("#detail .facility")
    assert not page.locator(".trade-picker").count()
    city.resolve(state, "2026-01-01T13:00:00Z")
    refresh()
    assert "Металл × 2" in page.inner_text("#detail .service-history")
    page.click("#warehouse")
    page.click("#inventory [data-material=metal]")
    assert "Металл +2" in page.inner_text("#chain")
    page.click('#chain [data-plot="F2"]')
    assert "Простой" in page.inner_text("#detail .service-history")
    # Fund an order. The preview validates the budget without sending anything.
    state["people"]["5"] = dict(city.person("Tester-5", "teacher"), coins=20)
    city.accept(state, [post(5, "request metal 3 2", state["turn"])])
    refresh()
    page.click("#market")
    assert "Со смены 8" in page.inner_text("#contracts")
    assert page.inner_text("#order-count") == "1"
    page.fill("#order-qty", "31")
    assert "/city" not in page.inner_text("#request-preview")
    page.fill("#order-qty", "4")
    page.fill("#order-price", "3")
    assert "12 мон." in page.inner_text("#order-total")
    assert page.inner_text("#request-preview") == "/city 7 request metal 4 3"
    assert page.evaluate('Object.keys(s.claimed).join() === "5"')
    city.resolve(state, "2026-01-01T14:00:00Z")
    refresh()
    assert page.inner_text("#request-preview") == "/city 8 request metal 4 3"
    page.click("#contracts summary")
    assert "supply 1" in page.inner_text("#contracts")
    assert "trade F1" in page.inner_text("#contracts") and "metal for 1" in page.inner_text("#contracts")
    page.click("#contracts [data-material=metal]")
    assert page.is_hidden("#market-dialog")
    page.click("#chain [data-market=metal]")
    assert page.is_hidden("#industry")
    city.accept(state, [post(4, "trade F1 food metal for 1", state["turn"])])
    refresh()
    assert "Исполнитель · @Tester-4" in page.inner_text("#contracts")
    city.resolve(state, "2026-01-01T15:00:00Z")
    refresh()
    assert "Поставлено 2 из 3" in page.inner_text("#contracts")
    assert "4 мон." in page.inner_text("#receipts")
    assert page.evaluate('["market-dialog","market-body","civic-tabs"].every(id => $(id).scrollWidth <= $(id).clientWidth)')
    page.click("[data-quote=tools]")
    assert "request tools 4 3" in page.inner_text("#request-preview")
    page.keyboard.press("Escape")
    assert page.is_hidden("#market-dialog")
    # Treasury holds are immediate, payroll and taxes appear only at close.
    page.click("#treasury")
    assert "нет бюджетных строек" in page.inner_text("#accounts")
    assert page.inner_text("#available") == str(state["treasury"]["available"])
    assert state["treasury"]["available"] >= 9
    page.keyboard.press("Escape")
    city.accept(state, [post(3, "fund propose teacher F3 Школа", 9, 900)])
    refresh()
    page.click("#treasury")
    assert "резерв 9" in page.inner_text(".grant-row")
    assert page.evaluate('Object.keys(s.claimed).join() === "3"')
    page.click(".grant-row")
    assert page.is_hidden("#treasury-dialog")
    assert "Из казны · 9" in page.inner_text("#detail .grant-info")
    city.resolve(state, "2026-01-01T16:00:00Z")
    refresh()
    page.click("#council")
    assert "Из казны · 9" in page.inner_text("#feed .vote-card")
    city.accept(state, [post(4, "vote F3 yes", 10, 901), post(5, "vote F3 yes", 10, 902)])
    city.resolve(state, "2026-01-01T17:00:00Z")
    refresh()
    page.click('#feed .result[data-plot="F3"]')
    page.click("#detail [data-treasury]")
    assert "Взнос 2" in page.inner_text("#fiscal-details")
    city.accept(state, [post(3, "build F3", 11, 903)])
    city.resolve(state, "2026-01-01T18:00:00Z")
    refresh()
    assert "Выплачено 3 из 9" in page.inner_text(".grant-row")
    assert "Оплата труда 3" in page.inner_text("#fiscal-details")
    page.click('[data-period="9"]')
    assert "В резерв 9" in page.inner_text("#fiscal-details")
    assert page.evaluate('["treasury-dialog","accounts","fiscal-turns"].every(id => $(id).scrollWidth <= $(id).clientWidth)')
    page.keyboard.press("Escape")
    page.click("[data-tab=plots]")
    page.click('#feed [data-plot="C3"]')
    page.click("#detail [data-treasury]")
    assert "Смена 11" in page.inner_text("#fiscal-details")
    page.click("#treasury-dialog .close")
    assert page.evaluate('["detail","feed"].every(id => $(id).scrollWidth <= $(id).clientWidth)')
    # A proposal, ballot, public delivery and actual outlay, with the same modal open across shifts.
    state = dict(city.new_city(), revision=state["revision"])
    state["treasury"].update(fees=12, available=12)
    state["stock"].update(ore=6, energy=80)
    for uid, role in enumerate(("teacher", "smelter", "farmer"), 1):
        state["people"][str(uid)] = city.person(f"Tester-{uid}", role)
    city.accept(state, [post(1, "procure metal 6 2"), post(2, "law opening 4"), post(3, "work")])
    refresh()
    page.click("#council")
    assert page.inner_text("#vote-count") == "2"
    assert "Резерв · 12 мон." in page.inner_text("#feed [data-laws]")
    page.click("#feed [data-laws]")
    assert "Со смены 2" in page.inner_text("#laws-body")
    assert not page.locator("#laws-body .choices").count()
    page.click("#law-examples summary")
    city.resolve(state, "2026-01-01T10:00:00Z")
    city.accept(state, [post(3, "vote L-1 yes L-2 yes", 2)])
    refresh()
    assert "Явка 1 из 2" in page.inner_text("#laws-body")
    assert "vote L-1 yes" in page.inner_text("#laws-body")
    assert page.locator("#law-examples").evaluate("d => d.open")
    assert page.evaluate('["laws-dialog","laws-body","feed"].every(id => $(id).scrollWidth <= $(id).clientWidth)')
    city.accept(state, [post(1, "vote L-2 yes", 2), post(2, "vote L-1 yes", 2)])
    city.resolve(state, "2026-01-01T12:00:00Z")
    refresh()
    assert page.inner_text("#vote-count") == "0"
    assert page.inner_text("#order-count") == "1"
    assert "Открытие фирмы · 4 мон." in page.inner_text("#laws-body")
    page.click("#laws-dialog [data-market=metal]")
    assert page.is_hidden("#laws-dialog")
    assert "Госзаказ L-1" in page.inner_text("#contracts")
    page.click("#contracts summary")
    assert "supply 1" in page.inner_text("#contracts")
    assert "cancel 1" not in page.inner_text("#contracts")
    city.accept(state, [post(2, "supply 1", 3)])
    city.resolve(state, "2026-01-01T18:00:00Z")
    refresh()
    # The proposal and vote included normal production and used up the ore.
    assert "Простой" in page.inner_text("#receipts")
    assert "В резерве 12 мон." in page.inner_text("#contracts")
    state["stock"]["ore"] = 3
    city.accept(state, [post(2, "supply 1", 4)])
    city.resolve(state, "2026-01-01T19:00:00Z")
    refresh()
    assert "Поставлено 3 из 6" in page.inner_text("#contracts")
    assert "Госзаказ L-1" in page.inner_text("#receipts")
    page.keyboard.press("Escape")
    page.click("#treasury")
    assert "Госзаказ №1" in page.inner_text("#fiscal-details")
    assert "Резерв · 6 мон." in page.inner_text("#accounts [data-laws]")
    page.click("#accounts [data-laws]")
    assert page.is_hidden("#treasury-dialog")
    page.click("#laws-dialog [data-treasury]")
    assert page.is_hidden("#laws-dialog")
    page.keyboard.press("Escape")
    page.click("[data-tab=firms]")
    assert "4 мон." in page.inner_text("#feed")
    assert state["claimed"] == {}

    state = dict(city.new_city(), revision=state["revision"])
    for uid in (1, 2, 3):
        state["people"][str(uid)] = dict(city.person(f"Tester-{uid}", "teacher"), coins=12)
    refresh()
    page.click("#hall")
    assert "Пост мэра свободен" in page.inner_text(".hall-banner")
    page.click("#hall-guide summary")
    assert "Выдвижение · 2 смены. Голосование · 3 смены." in page.inner_text("#hall-body")
    assert "Срок нового мэра в сменах · 42" in page.inner_text("#hall-body")
    city.accept(state, [post(1, "candidate metal 6"), post(2, "propose teacher F2"), post(3, "work")])
    city.resolve(state, "2026-01-01T10:00:00Z")
    refresh()
    assert "Выдвижение кандидатов" in page.inner_text(".hall-banner")
    assert page.inner_text("#vote-count") == "2"
    city.accept(state, [post(1, "vote F2 yes", 2), post(3, "vote F2 yes", 2)])
    city.resolve(state, "2026-01-01T10:00:00Z")
    city.accept(state, [post(2, "elect E-1 1", 3)])
    refresh()
    assert "elect E-1 1" in page.inner_text("#hall-body")
    assert "1 из 2" in page.inner_text(".participation")
    assert page.locator("#hall-guide").evaluate("d => d.open")
    city.accept(state, [post(3, "elect E-1 1", 3)])
    city.resolve(state, "2026-01-01T10:00:00Z")
    refresh()
    assert "Мэр @Tester-1" in page.inner_text(".hall-banner")
    assert "Срок в сменах · 42" in page.inner_text("#hall-body")
    assert page.inner_text("#vote-count") == "0"
    city.accept(state, [post(1, "mayor priority F2", 4), post(2, "recall E-1", 4)])
    city.resolve(state, "2026-01-01T10:00:00Z")
    refresh()
    assert "vote R-1 yes" in page.inner_text("#hall-body")
    page.click("#hall-body [data-plot=F2]")
    assert page.is_hidden("#hall-dialog")
    assert "Приоритет мэрии" in page.inner_text("#detail")
    page.click("#detail [data-hall]")
    city.accept(state, [post(2, "vote R-1 yes", 5), post(3, "vote R-1 yes", 5)])
    city.resolve(state, "2026-01-01T10:00:00Z")
    refresh()
    assert "Пост мэра свободен" in page.inner_text(".hall-banner")
    assert "Отзыв жителями" in page.inner_text("#hall-body")
    assert page.evaluate('["hall-dialog","hall-body","feed"].every(id => $(id).scrollWidth <= $(id).clientWidth)')
    page.keyboard.press("Escape")
    page.click("#council")
    page.click("#feed [data-hall]")
    assert page.is_visible("#hall-dialog")
    assert state["claimed"] == {}
    page.keyboard.press("Escape")

    # A shift can turn from "next" to "current" while the board is open.
    state = dict(city.new_city(), revision=state["revision"])
    for uid, role in enumerate(("teacher", "baker", "smelter"), 1):
        state["people"][str(uid)] = dict(city.person(f"Tester-{uid}", role), coins=12)
    city.accept(state, [post(1, "design F1 port"), post(2, "work"), post(3, "work")])
    city.resolve(state, "2026-01-01T10:00:00Z")
    city.accept(state, [post(1, "work /plan build F1", 2), post(2, "vote F1 yes /plan build F1", 2),
                        post(3, "vote F1 yes /plan work", 2)])
    state["planning"]["forecast"] = city.forecast(state)
    refresh()
    page.click("#plans")
    assert "Далее · 3" in page.inner_text(".plan-tabs [aria-pressed=true]")
    assert "Руда" in page.inner_text(".plan-notice.warning")
    assert "Участников 2" in page.inner_text(".plan-team")
    assert page.locator(".plan-entry").count() == 3
    assert page.evaluate('["plans-dialog","plans-body","feed"].every(id => $(id).scrollWidth <= $(id).clientWidth)')
    page.click(".balances [data-material=ore]")
    assert page.is_hidden("#plans-dialog")
    assert "Риск дефицита" in page.inner_text("#chain [data-plans]")
    page.click("#chain [data-plans]")
    assert page.is_hidden("#industry")
    page.click("[data-horizon=current]")
    assert page.locator(".plan-entry .confirmed").count() == 3
    page.click("[data-horizon=next]")
    page.click("#plan-guide summary")
    city.resolve(state, "2026-01-01T10:00:00Z")
    state["planning"]["forecast"] = city.forecast(state)
    refresh()
    assert "Сейчас · 3" in page.inner_text(".plan-tabs [aria-pressed=true]")
    assert page.locator("#plan-guide").evaluate("d => d.open")
    assert state["claimed"] == {}
    city.accept(state, [post(3, "study miner", 3)])
    state["planning"]["forecast"] = city.forecast(state)
    refresh()
    assert page.locator(".plan-entry .confirmed").count() == 1
    assert "Учёба" in page.inner_text("#plans-body")
    assert not page.locator(".plan-notice.warning").count()
    page.click(".plan-team")
    assert page.is_hidden("#plans-dialog")
    assert "Морской торговый порт" in page.inner_text("#detail")
    page.click("#detail .close")

    # Keep an open research record across a vote, escrow, a team effort and a discovery.
    state = dict(city.new_city(), revision=state["revision"])
    state["treasury"].update(fees=3, available=3)
    for uid, role in enumerate(("scientist", "researcher", "inventor"), 1):
        state["people"][str(uid)] = dict(city.person(f"Tester-{uid}", role), coins=12)
    refresh()
    page.click("#science")
    assert "Предложите первую идею" in page.inner_text("#science-body")
    assert page.locator(".institute-job").count() == 3
    assert page.locator("[data-tech]").count() == 6
    assert page.locator(".tech-links path").count() == 6
    page.focus("[data-tech=electronics]")
    page.keyboard.press("Enter")
    assert "Микрочипы" in page.inner_text("#tech-info")
    assert "«Автоматизация» и «Логистика»" in page.inner_text("#tech-info")
    assert page.locator(".tech-links .related").count() == 2
    refresh()
    assert page.get_attribute("[data-tech=electronics]", "aria-pressed") == "true"
    page.click("#tech-info [data-material=chips]")
    assert page.is_hidden("#science-dialog")
    page.click("#inventory [data-material=wood]")
    page.click("#chain [data-science=materials]")
    assert page.is_hidden("#industry")
    assert "Древесина" in page.inner_text("#tech-info")
    legacy = state["science"].pop("tree")
    refresh()
    assert not page.locator("#technologies").count()
    state["science"]["tree"] = legacy
    refresh()
    page.click("#science-body [data-role=scientist]")
    assert page.is_hidden("#science-dialog")
    assert "энергетика" in page.inner_text("#detail")
    page.click("#detail [data-science]")
    city.accept(state, [post(1, "fund invent energy Солнечная панель"), post(2, "work"), post(3, "work")])
    refresh()
    assert "откроется голосование" in page.inner_text(".research-card")
    page.click(".research-card [data-science=energy]")
    assert "invent energy" in page.inner_text("#tech-info")
    page.click(".research-card summary")
    city.resolve(state, "2026-01-01T10:00:00Z")
    city.accept(state, [post(2, "vote S-1 yes", 2)])
    refresh()
    assert page.inner_text("#vote-count") == "1"
    assert page.locator(".research-card details").evaluate("d => d.open")
    assert "vote S-1 yes" in page.inner_text("#science-body")
    assert "За 1" in page.inner_text(".research-card")
    city.accept(state, [post(3, "vote S-1 yes", 2)])
    city.resolve(state, "2026-01-01T10:00:00Z")
    refresh()
    assert "pledge S-1 2" in page.inner_text(".research-card")
    page.click(".research-card [data-treasury]")
    assert page.is_hidden("#science-dialog")
    assert "Резерв · 3 мон." in page.inner_text("#accounts [data-science]")
    page.click("#accounts [data-science]")
    assert page.is_hidden("#treasury-dialog")
    city.accept(state, [post(2, "pledge S-1 2 /plan research S-1", 3)])
    state["planning"]["forecast"] = city.forecast(state)
    refresh()
    assert "research S-1" in page.inner_text(".research-card")
    page.keyboard.press("Escape")
    page.click("#plans")
    page.click("[data-horizon=next]")
    assert "S-1 +3" in page.inner_text("#plans-body [data-science]")
    page.click("#plans-body [data-science]")
    assert page.is_hidden("#plans-dialog")
    city.resolve(state, "2026-01-01T10:00:00Z")
    city.accept(state, [post(uid, "research S-1", 4) for uid in (1, 2, 3)])
    city.resolve(state, "2026-01-01T10:00:00Z")
    refresh()
    assert "10 / 12" in page.inner_text(".research-card")
    city.accept(state, [post(1, "research S-1", 5)])
    city.resolve(state, "2026-01-01T10:00:00Z")
    refresh()
    assert "Солнечная панель" in page.inner_text(".discovery")
    assert page.locator(".discovery").evaluate("d => d.open")
    assert "Tester-2" in page.inner_text(".discovery")
    assert "Уровень 1/2" in page.inner_text("[data-tech=energy]")
    assert page.evaluate('["science-dialog","science-body","feed"].every(id => $(id).scrollWidth <= $(id).clientWidth)')
    page.click("#science-dialog .close")
    page.click("#treasury")
    assert "Грант 3 мон." in page.inner_text("#fiscal-details")
    page.keyboard.press("Escape")
    for _ in range(3):
        city.resolve(state, "2026-01-01T10:00:00Z")
    state["planning"]["forecast"] = city.forecast(state)
    refresh()
    page.click("#plans")
    page.click("[data-horizon=current]")
    assert "Энергия × 1" in page.inner_text("#plans-body")
    page.click("#plans-body [data-science]")
    assert "3 / 4" in page.inner_text("#tech-info")
    city.resolve(state, "2026-01-01T10:00:00Z")
    refresh()
    assert "получено +1" in page.inner_text("#tech-info")
    assert "0 / 4" in page.inner_text("#tech-info")
    page.keyboard.press("Escape")
    # Civic proposal, new industry and an actual building across the water.
    state = dict(city.new_city(), revision=state["revision"])
    state["people"]["test-food"] = city.person("Ада", "farmer", True)
    for i in range(22):
        city.accept(state, [post(uid, action, i+1, 100*i+uid)
                            for uid, action in enumerate(check_future.actions(i, None), 1)])
        city.resolve(state, "2026-01-01T10:00:00Z")
    city.accept(state, [post(1, "work /idea new Морское сообщение", 23, 2301)])
    refresh()
    assert page.locator('#buildings [data-plot="J2"]').count() == 1
    assert "Восточный" in page.text_content("#regions")
    page.click("#future")
    assert "Морское сообщение" in page.inner_text("#idea-list")
    page.click('[data-reply="I-4"]')
    page.fill("#idea-text", "Добавить маршрут")
    assert "/city 23 work /idea reply I-4 Добавить маршрут" in page.inner_text("#idea-preview")
    refresh()
    assert page.input_value("#idea-text") == "Добавить маршрут"
    page.select_option("#idea-action", "poll")
    page.select_option("#idea-type", "craft")
    for key, text in dict(role="u-potter", name="Гончар", cost="wood:3", batch="u-pot:1", label="Посуда").items():
        page.fill("#idea-" + key, text)
    assert "poll I-4 craft u-potter Гончар farmer wood:3 u-pot:1 Посуда" in page.inner_text("#idea-preview")
    assert page.evaluate('["future-dialog","future-body","feed"].every(id => $(id).scrollWidth <= $(id).clientWidth)')
    page.click('#future-filters [data-group="archive"]')
    assert "Судостроитель" in page.inner_text("#idea-list")
    page.click('#future-places [data-plot="J2"]')
    assert page.is_hidden("#future-dialog")
    assert "Верфь" in page.inner_text("#detail")
    city.resolve(state, "2026-01-01T10:00:00Z")
    assert state["claimed"] == {}
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    page.close()


def check_mastery(browser, width, screenshots=None):
    state = city.new_city()
    state["turn"] = 741
    page, errors, refresh = map_page(browser, width, lambda: state)
    if width == 1280:
        page.set_viewport_size(dict(width=width, height=940))
    page.click("#ranking")
    assert "пока никого нет" in page.inner_text("#feed")
    people = state["people"]
    for i, (name, role, level) in enumerate((
            ("Marin", "baker", 34), ("Luna", "teacher", 23),
            ("Kai", "builder", 23), ("Terra", "builder", 35)), 1):
        people[str(i)] = dict(city.person(name, role), last=740, mastery_level=level,
                              xp=mastery.total_for_level(level) + 10, talent_points=level - 1)
    people["4"]["ranked"] = False
    p = people["1"]
    p.update(xp=mastery.total_for_level(34) + 123, streak=12, talent_points=1, coins=96,
             skills=["baker", "farmer", "fisher"], detail="Выпечка хлеба",
             talents=dict(hands=20, coin=4, learn=3, back=2, xp=2, teach=1),
             talent_meter=dict(coin=620, learn=350, back=91, xp=118, teach=130))
    state["mastery_firsts"] = {
        "diploma:baker": dict(uid="1", title="Первый мастер · Пекарь", turn=10),
        "level:34": dict(uid="1", title="Покоритель уровня 34", turn=715),
        "object": dict(uid="3", title="Первый строитель", turn=70),
    }
    mastery.publish(state)
    refresh()
    assert page.locator(".master-place").all_text_contents() == ["1", "2", "2"]
    assert page.locator("#feed .master-crown").count() == 1
    assert "Первый строитель" in page.inner_text("#feed")
    assert "Terra" not in page.inner_text("#feed")

    def capture(name):
        assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
          [...document.querySelectorAll('#feed, .tabs, #detail, .master-profile')].every(
            el => el.scrollWidth <= el.clientWidth)""")
        if screenshots:
            page.locator(".tabs" if name == "ranking" else "#detail").evaluate(
                "el => el.scrollIntoView({block: 'center'})")
            page.screenshot(path=screenshots / f"{name}-{width}.jpg", quality=91)

    capture("ranking")
    page.click('#feed [data-id="1"]')
    assert "Свободные баллы · 1" in page.inner_text("#detail")
    assert f"До уровня 35 · {mastery.need(34) - 123} XP" in page.inner_text("#detail")
    assert page.locator("#detail .master-crown").count() == 1
    assert page.evaluate("""() => document.querySelector('#detail [data-site]').getBoundingClientRect().bottom
                           <= Math.min(innerHeight, $('detail').getBoundingClientRect().bottom)""")
    capture("profile")
    page.click('[data-mastery="talents"] summary')
    assert page.locator(".talent-card").count() == 6
    assert "+1 к выпуску" in page.inner_text(".master-profile")
    assert "до прибавки" in page.inner_text(".master-profile")
    page.click('[data-mastery="titles"] summary')
    refresh()
    assert page.locator("#detail details[open]").count() == 2
    assert "Первый мастер · Пекарь" in page.inner_text("#detail")
    people["1"]["name"] = "LongUsername" * 3 + "123"
    refresh()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.evaluate("['feed', 'detail'].every(k => $(k).scrollWidth <= $(k).clientWidth)")
    assert page.get_attribute("#detail [data-site]", "data-site") == "camp-bakery"
    page.click("#detail [data-site]")
    assert page.evaluate("display") == ["site", "camp-bakery"]
    assert "Походная пекарня" in page.inner_text("#detail")
    assert page.locator('#detail [data-id="1"]').count() == 1
    page.keyboard.press("Escape")
    p["ranked"] = False
    mastery.publish(state)
    refresh()
    assert page.locator(".master-place").all_text_contents() == ["1", "1"]
    assert "Корона свободна" in page.inner_text("#feed")
    del state["mastery"]
    del p["mastery_level"]
    refresh()
    assert page.is_hidden("#ranking")
    page.click('#feed [data-id="1"]')
    assert "Уровень мастера" not in page.inner_text("#detail")
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        for width in (1280, 390):
            check(browser, width)
            print(f"{width}px OK")
        for width in (1280, 390, 320):
            check_mastery(browser, width)
            print(f"Mastery {width}px OK")
        browser.close()
