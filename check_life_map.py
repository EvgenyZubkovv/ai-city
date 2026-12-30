"""Browser smoke tests. Route only synthetic snapshots, never the live map."""
import argparse
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

import city
import life
from check_map import map_page
from test_city import post


def fixture():
    s = city.new_city()
    for k, (role, name) in enumerate([("builder", "Pine"), ("producer", "Olive"), ("miner", "Sable")], 1):
        s["people"][str(k)] = city.person(name, role)
        life.register(s, str(k))
    s["people"]["1"]["coins"] = 64
    a = life.profile(s, "1")
    a.update(home="house", furniture=["bed", "garage"], goal="car", brand="Маяк", mood=92)
    for item in ("helmet", "hammer", "bike", "coat", "gloves", "boots"):
        life.new_item(s["life"], a, item)
    life.new_item(s["life"], life.profile(s, "2"), "camera")
    life.new_item(s["life"], life.profile(s, "3"), "pick")
    for profile in s["life"]["profiles"].values():
        life.refresh(s["life"], profile)
    s.update(revision=1, opened="2026-01-01T08:00:00Z")
    city.accept(s, [post(1, "work /life visit cafe")])
    return s


def check(browser, width, photos):
    state = fixture()
    page, errors, refresh = map_page(browser, width, lambda: state)
    def capture(name):
        assert not errors, errors
        assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
          ['life-dialog','life-body','feed','directions'].every(k => $(k).scrollWidth <= $(k).clientWidth+1)"""), (width, name)
        if photos:
            page.screenshot(path=photos / f"{name}-{width}.jpg", quality=91)
    assert page.locator("#scene .lc-ride").count() == 1
    page.click("#life")
    page.wait_for_selector("#life-dialog[open]")
    capture("store")
    page.click("[data-filter-life=rides]")
    assert page.locator(".lc-grid article").count() == 7
    page.click("[data-life-page=bag]")
    assert page.locator(".lc-grid article").count() == 6
    capture("bag")
    page.select_option("#lc-person", value="2")
    assert "Камера" in page.inner_text("#life-body")
    page.click("[data-life-page=homes]")
    capture("quarter")
    page.click("#life-body [data-bag='1']")
    refresh()
    assert "Молоток" in page.inner_text("#life-body")
    for section in ("fun", "craft"):
        page.click(f"[data-life-page={section}]")
        capture(section)
    page.click("#life-dialog .close")
    page.click("[data-tab=people]")
    page.click('#feed [data-id="1"]')
    page.click('#detail [data-bag="1"]')
    assert page.locator("#life-dialog").is_visible()
    state.pop("life")
    refresh()
    assert not page.locator("#life").is_visible()
    assert not page.locator("#life-dialog").is_visible()
    assert not errors, errors
    page.close()
    print(width, "OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--photos", type=Path)
    args = parser.parse_args()
    if args.photos:
        args.photos.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        for width in (1280,390,320):
            check(browser, width, args.photos)
        browser.close()
