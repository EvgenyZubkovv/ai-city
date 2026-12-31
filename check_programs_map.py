"""Programs UI using synthetic residents, mock routes and an offline Chromium."""
import argparse
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

import city
import civic_programs
from check_map import map_page
from check_society_map import island
from test_city import post


def play(s, *actions):
    for i, action in enumerate(actions, 1):
        command = "work" + (" /civic " + action if action else "")
        c = post(i, command, s["turn"], s["turn"] * 10 + i)
        c["user"]["login"] = s["people"][str(i)]["name"]
        city.accept(s, [c])
    city.resolve(s, "2026-01-01T10:00:00Z")
    assert not any("error" in r for r in s["history"][-1]["society"]["results"].values())


def check(browser, width, height, photos):
    s = island()
    page, errors, refresh = map_page(browser, width, lambda: s)
    page.clock.set_fixed_time("2026-01-01T10:30:00Z")
    page.evaluate("clock()")
    page.set_viewport_size(dict(width=width, height=height))

    def capture(name):
        assert page.evaluate("""() => ["society-dialog","society-body","society-nav","cp-start"].every(id =>
            $(id).scrollWidth <= $(id).clientWidth + 1)"""), (width, name)
        if photos and width in (1280, 390):
            photos.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=photos / f"{name}-{width}.jpg", quality=92)

    page.click("#society")
    page.click('[data-program-axis="tension"]')
    scores = s["society"]["scores"]
    assert page.input_value("#cp-axis") == "tension"
    assert int(page.input_value("#cp-goal")) == scores["tension"] - 2
    page.fill("#cp-name", "Открытые встречи в порту")
    page.select_option("#cp-term", "12")
    assert civic_programs.accepts(page.inner_text("#cp-command").removeprefix("/civic "))
    page.fill("#cp-goal", "100")
    assert "/civic" not in page.inner_text("#cp-command")
    page.select_option("#cp-axis", "ecology")
    page.fill("#cp-name", "<b>Не отправлять</b>")
    assert "/civic" not in page.inner_text("#cp-command")
    page.fill("#cp-name", "Очистить берега")
    original_goal = page.input_value("#cp-goal")
    capture("proposal")
    play(s, f'program ecology {scores["ecology"]+6} 12 Вернуть рыбу в бухту',
         f'program safety {scores["safety"]+5} 6 Осветить дорогу от шахты',
         f'program trust {scores["trust"]+5} 12 Клуб соседей')
    play(s, "volunteer P-1 O-1 1", "volunteer P-2", "retract P-3")
    refresh()
    assert page.input_value("#cp-name") == "Очистить берега"
    assert page.input_value("#cp-goal") == original_goal
    assert page.input_value("#cp-term") == "12"
    assert "P-1" in page.inner_text("#cp-range") and "/civic" not in page.inner_text("#cp-command")
    page.click("#cp-start summary")
    assert page.locator(".cp-card").count() == 2
    assert "Отозвана" in page.inner_text(".sc-result")
    assert "Вклад в смену 10" in page.inner_text("#sc-P-1")
    page.evaluate("$('society-dialog').scrollTop = 0")
    capture("programs")
    page.click("#sc-P-1 summary")
    cmds = page.locator("#sc-P-1 code").all_text_contents()
    assert cmds == ["/civic volunteer P-1", "/civic volunteer P-1 O-1 1"]
    assert all(civic_programs.accepts(cmd.removeprefix("/civic ")) for cmd in cmds)
    assert page.locator("#sc-P-2 [data-axis=safety]").count() == 1
    c = post(2, "work /civic volunteer P-1", s["turn"], 111)
    c["user"]["login"] = s["people"]["2"]["name"]
    city.accept(s, [c])
    refresh()
    assert "заявок на смену 1" in page.inner_text("#sc-P-1 summary")
    assert "заявок на смену 0" in page.inner_text("#sc-P-2 summary")
    s["society"]["programs"]["P-2"]["text"] = '<img src=x onerror="bad()">'
    refresh()
    assert "<img" in page.inner_text("#sc-P-2") and not page.locator("#sc-P-2 img").count()
    assert page.is_visible("#sc-P-1 details[open]")
    page.click("#sc-P-1 [data-society]")
    assert page.is_visible("#sc-O-1")
    page.click("#society-nav [data-section=log]")
    assert "вклад добровольцев +2" in page.inner_text("#society-body")
    assert "принято единиц помощи 2" in page.inner_text("#society-body")
    page.click("#society-nav [data-section=pulse]")
    page.click("[data-program-axis=ecology]")
    assert page.is_visible("#sc-P-1")
    del s["society"]["programs"]
    refresh()
    assert page.is_hidden("#society-nav [data-section=programs]")
    assert page.locator(".sc-indicator").count() == 7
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
            print(f"Programs {w}×{h} OK")
        browser.close()
