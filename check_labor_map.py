"""Local-only exchange, contracts, alternatives and stale snapshots on six screen sizes."""
import argparse
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

import city
from check_map import map_page
from check_joint_plans_map import turn


def island():
    s = city.new_city()
    s["stock"].update(food=60, wood=48, energy=80, metal=4, chips=0, silicon=0, quartz=4)
    for i, (name, role) in enumerate((("North", "builder"), ("Sun", "producer"), ("Wave", "miner")), 1):
        s["people"][str(i)] = dict(city.person(name, role), coins=30)
    city.migrate(s)
    turn(s, "open lighthouse", "open horizon")
    turn(s, "delegate 2 4 12")
    turn(s, "work", "manage M-1")
    turn(s, "work", "vacancy lighthouse miner 3 6", "train refiner")
    turn(s, "vacancy lighthouse chipmaker 4 6", "propose producer F2 Телецентр", "takejob J-1")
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

    page.click("#plans")
    page.click("#labor-tab")
    assert page.locator(".lb-job").count() == 2
    assert [int(v) for v in page.locator(".lb-strip b").all_text_contents()][:3] == [1, 1, 1]
    assert page.evaluate("hiring('lighthouse')") == 0
    assert "Микроэлектроник" in page.inner_text(".lb") and "Управление наймом" in page.inner_text(".lb")
    capture("labor")
    page.click("#lb-job-J-1 summary")
    assert "shift J-1" in page.inner_text("#lb-job-J-1")
    assert "управляющему @Sun" in page.inner_text("#lb-job-J-1")
    page.click("#lb-all")
    page.click("#lb-role-miner summary")
    assert "Wave" in page.inner_text("#lb-role-miner")
    page.click("#lb-port-chips summary")
    page.click("#lb-build-chips summary")
    page.click("#lb-practice-chips-chipmaker summary")
    assert "design F1 port" in page.inner_text("#lb-port-chips")
    assert "train chipmaker" in page.inner_text("#lb-practice-chips-chipmaker")
    design = s["labor"]["analysis"]["choices"]["chips"]["workshop"]["command"]
    assert "make chipmaker" in design and design in page.inner_text("#lb-build-chips")
    page.evaluate("document.querySelector('.lb-choice').scrollIntoView({block:'center'})")
    capture("supplies")
    s["people"]["3"]["name"] = "<em>Wave</em>"
    refresh()
    assert page.is_visible("#lb-role-miner p") and page.is_visible("#lb-port-chips code")
    assert "<em>Wave</em>" in page.inner_text("#lb-role-miner")
    assert not page.locator(".lb em, #actors em, #feed em").count()
    page.click('#plans-dialog .close')
    if width == 1280:
        page.click('[data-tab="firms"]')
        page.click("#feed [data-labor]")
        assert page.is_visible(".lb-strip")
        page.click('#plans-dialog .close')
        page.click('[data-tab="jobs"]')
        page.click("#feed [data-labor]")
    else:
        page.click("#plans")
        page.click("#labor-tab")
    del s["labor"]
    refresh()
    assert page.is_hidden("#labor-tab") and page.is_visible("#plans-body")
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
            print(f"Exchange {w}×{h} OK")
