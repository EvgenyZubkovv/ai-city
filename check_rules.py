"""Map receipts on synthetic residents, including live refresh and pre-13 snapshots."""
import argparse
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright
import city
from check_map import map_page
from test_city import post


def check(browser, width, photos):
    state = city.new_city()
    del state["rules"]["updates"]  # existing receipt UI on a pre-center snapshot
    release = state["rules"]["id"]
    names = ("Sailor", "Pine", "Sunny")
    for uid, job in enumerate(("fisher", "forester", "builder"), 1):
        comment = post(uid, "join " + job + (" /rules " + release if uid < 3 else ""))
        comment["user"]["login"] = names[uid - 1]
        city.accept(state, [comment])
    state["rules"]["reports"]["2"]["id"] = "12.0-1234567812345678"
    page, errors, refresh = map_page(browser, width, lambda: state)
    page.set_viewport_size({"width": width, "height": 930 if width > 800 else 830})
    page.click("[data-tab=people]")
    assert page.locator("#feed .rule-status").count() == 3
    for uid, tag in enumerate(("current", "waiting", "unknown"), 1):
        assert page.locator(f'#feed [data-id="{uid}"] .rule-status.{tag}').count() == 1
    page.locator(".rules-log").scroll_into_view_if_needed()
    if photos:
        photos.mkdir(exist_ok=True, parents=True)
        if width < 800:
            page.locator(".tabs").evaluate("el => el.scrollIntoView()")
        page.screenshot(path=photos / f"rules-{width}.jpg", quality=91)
    page.click(".rules-log summary")
    state["future"]["rules"]["changes"][0]["title"] = "<img src=x>"
    refresh()
    assert page.locator(".rules-log[open]").count()
    assert "<img src=x>" in page.inner_text(".rules-log") and not page.locator(".rules-log img").count()
    assert page.evaluate("$('feed').scrollWidth <= $('feed').clientWidth")
    page.click(".rules-log summary")
    page.click('#feed [data-id="1"]')
    assert release in page.inner_text("#detail .rule-status")
    assert "Смена 1" in page.inner_text("#detail .rule-status")
    state["rules"]["id"] = "13.2-1111111122222222"
    refresh()
    assert page.locator("#detail .rule-status.waiting").count() == 1
    del state["rules"]
    refresh()
    assert not page.locator(".rule-status, .rules-log").count()
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--photos", type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        for width in (1280, 390, 320):
            check(browser, width, args.photos)
            print(f"Rules {width}px OK")
        browser.close()
