"""Optional end-to-end check with Playwright and Chromium. No live requests."""
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

import city
from test_city import post

DOCS = Path(__file__).parent / "docs"


def check(browser, width):
    state = city.new_city()
    del state["land"]  # Pages can deploy before the initial sync.
    page = browser.new_page(viewport={"width": width, "height": 830}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def serve(route):
        name = route.request.url.partition("?")[0].split("/")[-1] or "index.html"
        if name == "state.json":
            route.fulfill(json=state)
        elif (DOCS / name).is_file():
            route.fulfill(path=DOCS / name)
        else:
            route.abort()

    def refresh():
        state["revision"] += 1
        page.click("#refresh")
        page.wait_for_function("n => s.revision === n", arg=state["revision"])

    page.route("**/*", serve)
    page.set_default_timeout(6000)
    page.goto("http://localhost/")
    page.wait_for_selector("#buildings .poi")
    assert page.locator("#parcels .parcel").count() == 21
    assert not page.locator("#scene .beacon").count()
    page.click("#project")
    assert "Приморский маяк" in page.inner_text("#detail")
    city.migrate(state)
    state["progress"] = 23
    city.resolve(state, "2026-01-01T10:00:00Z")
    refresh()
    assert "Построено" in page.inner_text("#detail")
    assert page.locator("#scene .beacon").count() == 1
    assert "Крытый рынок" in page.inner_text("#project")
    page.click("#layer")
    page.click("[data-filter=free]")
    assert page.locator("#feed [data-plot]").count() == 6
    page.focus('#parcels [data-plot="C4"]')
    page.keyboard.press("Enter")
    assert "Свободный участок" in page.inner_text("#detail")

    state["people"]["77"] = city.person("Tester-77", "teacher")
    state["people"]["77"]["coins"] = 10
    city.accept(state, [post(77, "open office C4", state["turn"])])
    refresh()
    assert "Tester-77" in page.inner_text("#detail")
    assert page.locator("#feed [data-plot]").count() == 5
    page.click("[data-tab=firms]")
    page.click("#feed [data-firm=office]")
    assert "C4" in page.inner_text("#detail")
    page.click("#detail [data-id]")
    page.click("#detail [data-site]")
    assert "Вакансии" in page.inner_text("#detail")
    page.keyboard.press("Escape")
    assert page.is_hidden("#detail")
    page.click("#plus")
    page.click("#reset")
    page.click("#join")
    assert page.is_visible("#resident-chat")
    page.keyboard.press("Escape")

    # New addresses and names must come from the snapshot, never from JS or HTML.
    state["land"]["buildings"]["north-house"]["name"] = '<img src="bad">'
    state["land"]["plots"]["B2"]["x"] += 4
    refresh()
    page.click("[data-tab=plots]")
    page.click('#feed [data-plot="B2"]')
    assert '<img src="bad">' in page.inner_text("#detail")
    assert "X 382" in page.inner_text("#detail")
    assert not page.locator("#detail img").count()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        for width in (1280, 390):
            check(browser, width)
            print(f"{width}px OK")
        browser.close()
