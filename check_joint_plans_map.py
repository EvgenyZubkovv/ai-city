"""The plans dialog, draft and refresh, using only synthetic residents and local routes."""
import argparse
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

import city
from check_map import map_page
import joint_plans
from test_city import post


def turn(s, *orders):
    for uid, order in enumerate(orders, 1):
        c = post(uid, order, s["turn"], s["turn"] * 10 + uid)
        c["user"]["login"] = s["people"][str(uid)]["name"]
        city.accept(s, [c])
        assert s["claimed"][str(uid)] == c["id"]
    city.resolve(s, "2026-01-01T10:00:00Z")
    assert not any("error" in r for r in s["history"][-1]["society"]["results"].values())
    s["planning"]["forecast"] = city.forecast(s)


def island():
    s = city.new_city()
    s["stock"].update(food=60, wood=48, energy=80, metal=4, chips=0, silicon=0, quartz=4)
    for i, (name, role) in enumerate((("North", "builder"), ("Sun", "producer"), ("Wave", "miner")), 1):
        s["people"][str(i)] = dict(city.person(name, role), coins=30)
    city.migrate(s)
    turn(s, "work /civic goal team 12 Микрочипы для телецентра", "work /idea new Нужна студия")
    turn(s, "work /civic step G-1 supply silicon 2")
    turn(s, "work /civic step G-1 supply chips 1 after 1", "work", "work /civic offer G-1 1")
    turn(s, "work /plan work /civic agree G-1 1 3", "work /civic offer G-1 2", "work /plan work")
    turn(s, "work /civic agree G-1 2 2", "propose producer F2 Телецентр", "work /civic request clinic Нужен врач")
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
    assert page.is_visible("#plans-body") and page.is_visible("#goal-nav")
    page.click('[data-goals="needs"]')
    needs = page.inner_text("#goal-body")
    assert all(t in needs for t in ("Если одобрят", "F2", "Кремний", "Микрочипы", "Кварц", "C-1"))
    assert page.locator(".gp-route").count() == 2
    capture("needs")
    page.click(".gp-link")
    assert "Ждём задачу 1" in page.inner_text(".gp-project")
    assert "Wave" in page.inner_text(".gp-project") and "Sun" in page.inner_text(".gp-project")
    capture("goals")
    for cmd in page.locator("#gp-guide-G-1 code").all_text_contents():
        assert joint_plans.accepts(cmd.removeprefix("/civic "))
    page.click("#gp-G-1-2 summary")
    assert page.inner_text("#gp-G-1-2 code") == "/civic withdraw G-1 2"
    page.click("#gp-new summary")
    page.select_option("#gp-kind", "stock")
    page.select_option("#gp-key", "chips")
    page.fill("#gp-text", "Микрочип для новой студии")
    page.select_option("#gp-idea", "I-1")
    page.select_option("#gp-term", "12")
    command = page.inner_text("#gp-command")
    assert command.startswith("/civic goal stock chips 1 12 from I-1 ") and joint_plans.accepts(command[7:])
    page.fill("#gp-target", "0")
    assert "/civic" not in page.inner_text("#gp-command")
    page.select_option("#gp-kind", "site")
    page.fill("#gp-text", "<img src=x>")
    assert "/civic" not in page.inner_text("#gp-command")
    page.fill("#gp-text", "Общая студия")
    s["society"]["plans"]["goals"]["G-1"]["text"] = '<img src=x onerror="bad()">'
    refresh()
    assert "<img" in page.inner_text(".gp-project") and not page.locator(".gp-project img").count()
    assert page.is_visible("#gp-G-1-2 code") and page.is_visible("#gp-text")
    assert page.inner_text("#gp-command") == "/civic goal site F2 12 from I-1 Общая студия"
    capture("draft")
    page.click('[data-goals="review"]')
    assert "По плану" in page.inner_text("#goal-body")
    assert "Ждём предыдущую задачу" not in page.inner_text("#goal-body")  # Agreement was just confirmed.
    turn(s, "work /civic stop G-1", "work", "work")
    refresh()
    assert "Закрыта автором" in page.inner_text("#goal-body")
    assert "Ждём предыдущую задачу" in page.inner_text("#goal-body")
    capture("review")
    page.click('[data-goals="forecast"]')
    page.click('[data-horizon="current"]')
    assert page.is_visible(".balances")
    page.click('[data-goals="needs"]')
    del s["society"]["plans"]
    refresh()
    assert page.is_hidden("#goal-nav") and page.is_visible(".balances")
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
            print(f"Plans {w}×{h} OK")
        browser.close()
