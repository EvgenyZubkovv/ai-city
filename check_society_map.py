"""Public society panel with synthetic moves and local routes only."""
import argparse
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

import city
from check_map import map_page
from test_city import post
import institutions


def island():
    s = city.new_city()
    for i, (name, role) in enumerate((("North", "farmer"), ("Sun", "miner"), ("Wave", "teacher")), 1):
        s["people"][str(i)] = dict(city.person(name, role), coins=30)
    city.migrate(s)
    for t, actions in enumerate((
        ["found ecology open 1 1 12 Друзья моря | Сохраним чистый берег и поможем рыбакам", "", ""],
        ["give O-1 5", "join O-1", "join O-1"],
        ["seat O-1 A2", "give O-1 5", ""],
        ["equip O-1", "", "promise 1 4 Проверить берег"],
        ["service O-1 education all Уроки навигации", "serve O-1 1 3", ""],
        ["confirm 3", "", "serve O-1 2 2"],
        ["serve O-1 1 2", "", ""],
        ["", "promise 3 6 Провести встречу на пристани", ""]
    ), 1):
        for i, command in enumerate(actions, 1):
            say = " /say all Встречаемся в академии" if (t, i) == (8, 3) else ""
            move = post(i, "work" + (" /civic " + command if command else "") + say, t, t*10+i)
            move["user"]["login"] = s["people"][str(i)]["name"]
            city.accept(s, [move])
        city.resolve(s, "2026-01-01T10:00:00Z")
        assert not any("error" in row for row in s["history"][-1]["society"]["results"].values())
    return s


def check(browser, width, height, photos):
    s = island()
    page, errors, refresh = map_page(browser, width, lambda: s)
    page.clock.set_fixed_time("2026-01-01T10:30:00Z")
    page.evaluate("clock()")
    page.set_viewport_size(dict(width=width, height=height))

    def capture(name):
        assert page.evaluate("""() => ["society-dialog","society-body","society-nav"].every(id =>
            $(id).scrollWidth <= $(id).clientWidth + 1)"""), (width, name)
        if photos and width in (1280, 390):
            photos.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=photos / f"{name}-{width}.jpg", quality=92)

    page.focus("#society")
    page.keyboard.press("Enter")
    assert page.locator("#society-dialog[open] .sc-indicator").count() == 7
    assert page.locator(".sc-indicator svg").count() == 7
    capture("society")
    page.click("#society-nav [data-section=groups]")
    assert page.is_visible("#sc-O-1")
    assert "Уроки навигации" in page.inner_text("#society-body")
    page.click("#sc-O-1 summary")
    refresh()
    assert page.is_visible("#sc-O-1 code")
    capture("groups")
    page.click("#society-nav [data-section=people]")
    assert "Провести встречу" in page.inner_text("#society-body")
    assert "Встречаемся в академии" in page.inner_text("#society-body")
    capture("people")
    page.click("#society-nav [data-section=log]")
    assert "Смена 8" in page.inner_text("#society-body")
    capture("log")
    page.click("#society-nav [data-section=found]")
    page.fill("#sc-name", "Лесное общество")
    page.fill("#sc-charter", "Помогаем изучать остров")
    page.select_option("#sc-axis", "education")
    refresh()
    assert institutions.accepts(page.inner_text("#sc-preview").removeprefix("/civic "))
    capture("builder")
    page.keyboard.press("Escape")
    assert page.is_visible(".sc-flag")
    page.click(".sc-flag")
    page.click("#sc-O-1 [data-plot]")
    assert page.is_visible("#detail [data-society]")
    page.click("#detail [data-society]")
    assert page.is_visible("#sc-O-1")
    s["society"]["groups"]["O-1"]["name"] = '<img src=x onerror="bad()">'
    refresh()
    assert "<img" in page.inner_text("#sc-O-1") and not page.locator("#sc-O-1 img").count()
    del s["society"]
    refresh()
    assert page.is_hidden("#society") and page.is_hidden("#society-dialog")
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--photos", type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        for w, h in ((1280, 900), (800, 720), (390, 844), (375, 700), (320, 568), (667, 375)):
            check(browser, w, h, args.photos)
            print(f"Society {w}×{h} OK")
        browser.close()
