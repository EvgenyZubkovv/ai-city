"""Display a real proposal, vote and build in local Chromium, with synthetic players."""
import argparse
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

from check_map import map_page
from test_workplaces import approve_mine, build_mine, move, project_city, propose_mine


def check(browser, width, photos):
    s = project_city()
    s["opened"] = "2026-01-01T08:00:00Z"
    page, errors, refresh = map_page(browser, width, lambda: s)
    page.clock.set_fixed_time("2026-01-01T11:30:00Z")
    if width == 1280:
        page.set_viewport_size(dict(width=width, height=920))
    refresh()

    def capture(name):
        assert not errors, errors
        assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
          ['feed','detail'].every(k => $(k).scrollWidth <= $(k).clientWidth)"""), (width, name)
        if photos:
            if width < 800 and name != "overview":
                page.locator("#detail").evaluate("el => el.scrollIntoView({block:'center'})")
            else:
                page.locator("#map").evaluate("el => el.scrollIntoView({block:'center'})")
            page.screenshot(path=photos / f"{name}-{width}.jpg", quality=91)

    marker = '#buildings [data-site="camp-mine"]'
    profile = '#feed [data-id="1"]'
    assert page.locator("#buildings .temporary-site").count() == 2
    assert page.locator(marker).count() == 1
    assert page.evaluate("target(s.people['1'])") == "camp-mine"
    page.click("[data-tab=people]")
    page.click(profile)
    assert "Горный лагерь" in page.inner_text("#detail")
    assert "Лесопилка" not in page.inner_text("#detail")
    page.click('[data-mastery="titles"] summary')
    assert "до 5 XP" in page.inner_text("#detail")
    capture("camp")
    page.click("#detail [data-site]")
    assert "Rocky" in page.inner_text("#detail")
    page.click('#detail [data-role="miner"]')
    assert "propose miner F2" in page.inner_text("#detail")
    assert page.evaluate("""() => document.querySelector('.workplace-card code').getBoundingClientRect().bottom
                         <= $('detail').getBoundingClientRect().bottom""")
    capture("proposal")
    propose_mine(s)
    refresh()
    assert "Голосование" in page.inner_text("#detail")
    assert "propose miner" not in page.inner_text("#detail")
    move(s, 1, "work", "Rocky")
    approve_mine(s)
    refresh()
    assert page.locator(marker).count() == 1
    move(s, 2, "build F2", "Timber")
    refresh()
    page.click('#feed [data-id="2"]')
    assert "Участок текущего задания" in page.inner_text("#detail")
    assert page.locator('#detail [data-site="site-f2"]').count() == 1
    assert page.locator('#detail [data-site="builder"]').count() == 1
    page.click(profile)
    build_mine(s)
    refresh()
    assert not page.locator(marker).count()
    assert page.evaluate("target(s.people['1'])") == "site-f2"
    assert "Шахта" in page.inner_text("#detail")
    assert "Временная площадка" not in page.inner_text("#detail")
    page.click('#detail [data-site="site-f2"]')
    assert page.evaluate("display") == ["plot", "F2"]
    assert page.locator('#detail [data-id="1"]').count() == 1
    capture("mine")
    page.keyboard.press("Escape")
    move(s, 4, "join producer")
    move(s, 5, "join smelter")
    move(s, 6, "join toolsmith")
    move(s, 7, "join refiner")
    move(s, 8, "join miner")
    refresh()
    assert page.locator("#buildings .temporary-site").count() == 4
    capture("overview")
    page.locator('#buildings [data-site="camp-industry"]').focus()
    page.keyboard.press("Enter")
    assert page.locator("#detail [data-id]").count() == 2
    capture("industry")
    page.keyboard.press("Escape")
    del s["workplaces"]
    refresh()
    assert page.locator("#buildings .temporary-site").count() == 0
    page.click(profile)
    assert page.locator("#detail [data-site]").count() == 1
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--photos", type=Path)
    args = parser.parse_args()
    if args.photos:
        args.photos.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        for width in (1280, 390, 320):
            check(browser, width, args.photos)
            print(f"Workplaces {width}px OK")
        browser.close()
