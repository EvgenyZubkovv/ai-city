"""Offline contract chains, map paths, drafts, settlement and legacy snapshots."""
import argparse
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

import city
from check_map import map_page
from check_joint_plans_map import turn


def island():
    s = city.new_city()
    s["stock"].update(food=115, wood=48, energy=80, metal=4, chips=0, silicon=0, quartz=4)
    for i, (name, role) in enumerate((("North", "builder"), ("Sun", "producer"), ("Wave", "miner")), 1):
        s["people"][str(i)] = dict(city.person(name, role), coins=30)
    city.migrate(s)
    turn(s, "open lighthouse", "open horizon", "work")
    turn(s, "train chipmaker", "propose producer F2 Телецентр", "work")
    turn(s, "vote F2 yes", "train refiner", "vote F2 yes")
    turn(s, "train chipmaker", "train refiner", "work")
    turn(s, "work", "work")
    turn(s, "work", "commission F2 chips 1 8 12 to lighthouse as horizon")
    turn(s, "sign D-1 chipmaker as lighthouse", "work")
    turn(s, "suborder D-1 silicon 2 2 to horizon as lighthouse", "work")
    turn(s, "build F2", "sign D-2 refiner as horizon")
    turn(s, "build F2", "deliver D-2")
    return s


def check(browser, width, height, photos):
    s = island()
    page, errors, refresh = map_page(browser, width, lambda: s)
    page.clock.set_fixed_time("2026-01-01T10:30:00Z")
    page.evaluate("clock()")
    page.set_viewport_size(dict(width=width, height=height))

    def capture(name):
        assert page.evaluate("""() => ["plans-dialog","goal-body","goal-nav"].every(id =>
            $(id).scrollWidth <= $(id).clientWidth + 1)"""), (width, name)
        if photos and width in (1280, 390):
            photos.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=photos / f"{name}-{width}.jpg", quality=92)

    page.click("#initiatives")
    assert page.locator(".ct-parcel").count() == 1
    assert page.locator(".ct-path:visible").count() == 2
    if width == 1280:
        capture("routes")
    page.click("#plans")
    page.click("#contracts-tab")
    assert page.locator(".ct-order").count() == 2
    assert "Кремний × 1" in page.inner_text(".ct-stores")
    assert "D-1" in page.inner_text(".ct-order:nth-child(2)") and "F2" in page.inner_text(".ct-order:nth-child(2)")
    capture("contracts")
    page.click("#ct-D-1 summary")
    assert "deliver D-1" in page.inner_text("#ct-D-1")
    page.click("#ct-new summary")
    page.select_option("#ct-lot", "commission F2 metal")
    page.fill("#ct-qty", "3")
    assert not page.inner_text("#ct-preview").startswith("/city")
    page.fill("#ct-qty", "2")
    page.fill("#ct-price", "3")
    assert page.inner_text("#ct-preview") == "/city 11 commission F2 metal 2 3 6"
    assert "6 мон." in page.inner_text("#ct-amount")
    turn(s, "dispute D-1", "deliver D-2")
    refresh()
    assert page.is_visible("#ct-D-1 code") and "Спор" in page.inner_text(".ct-order")
    assert page.input_value("#ct-price") == "3"
    assert page.inner_text("#ct-preview") == "/city 12 commission F2 metal 2 3 6"
    turn(s, "deliver D-1", "work")
    refresh()
    assert "Микрочипы × 1" in page.inner_text(".ct-stores")
    page.click("#ct-results summary")
    assert "Исполнено 1" in page.inner_text("#ct-results")
    assert "был спор" in page.inner_text("#ct-results")
    page.evaluate("$('plans-dialog').scrollTop = 0")
    capture("delivered")
    page.click("#plans-dialog .close")
    page.click('#feed [data-plot="F2"]')
    assert "Отложено для F2" in page.inner_text("#detail")
    assert not page.locator("#detail .current .short").count()
    page.click("#detail [data-contracts]")
    assert page.is_visible(".ct")
    page.click("#plans-dialog .close")
    page.click("#market")
    page.click("#market-dialog [data-contracts]")
    assert page.is_visible(".ct") and not page.is_visible("#market-dialog")
    turn(s, "build F2", "work")
    s["people"]["1"]["name"] = "<em>North</em>"
    refresh()
    if not page.locator("#ct-results").evaluate("(el) => el.open"):
        page.click("#ct-results summary")
    assert "в работу" in page.inner_text(".ct-log")
    assert "<em>North</em>" in page.inner_text("#ct-results")
    assert not page.locator(".ct em").count()
    del s["contracts"]
    refresh()
    assert page.is_hidden("#contracts-tab") and page.is_visible("#plans-body")
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--photos", type=Path)
    opt = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        for w, h in ((1280, 950), (390, 844), (800, 720), (375, 700), (320, 568), (667, 375)):
            check(browser, w, h, opt.photos)
            print(f"Contracts {w}×{h} OK")
