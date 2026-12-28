"""Offline TV map checks. Optional screenshots go only to the directory supplied by the caller."""
import argparse
import shutil
from pathlib import Path
from playwright.sync_api import sync_playwright

import city
from check_map import map_page
from test_city import post


def check(browser, width, photos):
    state = city.new_city()
    state["stock"].update(food=130, energy=50, wood=35, metal=6, tools=4, chips=5)
    for uid, role in enumerate(("producer", "baker", "producer", "luthier", "soundproducer"), 1):
        state["people"][str(uid)] = dict(city.person(f"Tester-{uid}", role), coins=20)
    page, errors, refresh = map_page(browser, width, lambda: state)

    def shot(name):
        assert page.evaluate('["media-dialog","media-body","directions"].every(id => $(id).scrollWidth <= $(id).clientWidth)'), name
        if photos:
            page.screenshot(path=str(photos / f"{name}-{width}.png"))

    def play(*orders):
        turn = state["turn"]
        city.accept(state, [post(uid, action, turn, turn * 100 + uid) for uid, action in enumerate(orders, 1) if action])
        assert len(state["claimed"]) == sum(bool(action) for action in orders)
        city.resolve(state, "2026-01-01T10:00:00Z")

    page.click("#media")
    assert "Кто откроет первый канал" in page.inner_text("#media-body")
    assert page.locator(".tv-channel").count() == 0
    shot("start")
    page.click("#media-dialog [data-role]")
    assert "Подготовка редакции" in page.inner_text("#detail")
    page.click("#detail .close")
    play("open budni C4 title Будни Ганзольки", "open bakery", "open wave title Волна",
         "open lut", "open studio")
    play("air news", "work", "air music", "work", "work")
    play("air travel C3", "work", "air talk 2 vote")
    play("ad offer bakery 3", "guest yes wave", "air news")
    play("air music", "ad accept budni", "air talk 2 vote")
    state["planning"]["forecast"] = city.forecast(state)
    refresh()
    page.click("#media")
    assert page.locator(".tv-channel").count() == 2
    assert "В резерве" in page.inner_text(".tv-desk")
    assert "Песня смены" in page.inner_text(".tv-desk")
    assert "undefined" not in page.inner_text("#media-body")
    shot("tv")
    page.select_option("#tv-channel", "budni")
    page.select_option("#tv-format", "travel")
    assert page.locator(".tv-row").count() == 1
    refresh()
    assert page.input_value("#tv-channel") == "budni"
    assert page.input_value("#tv-format") == "travel"
    page.click("#tv-rows [data-plot]")
    assert "Снимали здесь" in page.inner_text("#detail")
    page.click("#detail [data-media]")
    assert page.input_value("#tv-channel") == "budni"
    page.click("#media-body [data-material=music]")
    assert page.is_visible("#industry") and not page.is_visible("#media-dialog")
    page.keyboard.press("Escape")
    page.click("#media")
    page.click("#media-body [data-firm=budni]")
    assert "Доход от эфиров" in page.inner_text("#detail")
    page.click("#detail .close")
    assert page.locator("#buildings .tv-waves").count() == 2
    assert page.evaluate("getComputedStyle(document.querySelector('.tv-waves')).animationName") == "none"
    if photos:
        page.screenshot(path=str(photos / f"map-{width}.png"))
    play("air news")
    refresh()
    page.click("#market")
    page.click("[data-quote=food]")
    assert "bakery" in page.inner_text(".tv-spot")
    page.click(".tv-spot [data-firm]")
    assert page.is_hidden("#market-dialog")
    page.click("#detail .close")
    play("air news")
    refresh()
    page.click("#market")
    page.click("[data-quote=food]")
    assert not page.locator(".tv-spot").count()
    page.keyboard.press("Escape")
    state["media"]["archive"][-1]["title"] = "<img src=x onerror=alert(1)>"
    refresh()
    page.click("#media")
    assert not page.locator("#media-body img").count()
    assert "<img" in page.inner_text("#tv-rows")
    revision = state["revision"]
    state.clear()
    state.update(city.new_city(), revision=revision)
    del state["media"]
    del state["jobs"]["producer"], state["limits"]["producer"]
    refresh()
    assert page.is_hidden("#media-dialog") and page.is_hidden("#media")
    page.click("#join")
    assert page.locator("#resident-media").count() == 0
    assert "--media" in page.input_value("#setup-text")
    assert "до 3 монет за договор" in page.inner_text("#modal")
    assert "--media" in page.evaluate("residentPrompt('')")
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--photos", type=Path)
    opts = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        for width in (1280, 390, 320):
            check(browser, width, opts.photos)
            print(f"Television {width}px OK")
        browser.close()
