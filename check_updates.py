"""Exercise the release center with an isolated city and a mocked issue list."""
import argparse
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright
import city
from check_map import map_page
import rulebook
from test_city import post


def sample():
    s = city.new_city()
    names = ["Sailor", "Pine", "Sunny", "North", "Amber"]

    def move(uid, action, turn):
        note = post(uid, action, turn, turn * 100 + uid)
        note["user"]["login"] = names[uid - 1]
        return note

    for i, role in enumerate(["farmer", "miner", "builder", "fisher", "scientist"], 1):
        city.accept(s, [move(i, "join " + role, 1)])
    s["turn"] = 9
    for uid, p in s["people"].items():
        if not p["local"]:
            p.update(action="", last=8 if uid != "5" else 1)
    s["claimed"] = {}
    del s["rules"]["updates"]
    s["rules"]["id"] = "16.1-0000000000000000"
    s["rules"]["reports"]["2"] = dict(id=s["rules"]["id"], turn=8, comment=2)
    city.migrate(s)
    for t in range(9, 12):
        moves = [move(1, "work /rules " + rulebook.CURRENT, t), move(4, "work", t)]
        if t == 11:
            moves.append(move(3, "work", t))
        city.accept(s, moves)
        if t < 11:
            city.resolve(s, "2026-01-01T10:00:00Z")
    return s


def check(browser, width, height, photos):
    s = sample()
    page, errors, refresh = map_page(browser, width, lambda: s)
    page.clock.set_fixed_time("2026-01-01T10:30:00Z")
    page.evaluate("clock()")
    page.set_viewport_size(dict(width=width, height=height))
    page.route("**/issues?*", lambda r: r.fulfill(json=[
        dict(number=7, user=dict(id=18, type="User"), body="<!-- ai-city:updates:v1 -->"),
        dict(number=88, user=dict(id=41898282, type="Bot"), body="<!-- ai-city:updates:v1 -->")]))
    assert page.evaluate("""() => {
      const header = document.querySelector("header");
      const b = $("updates").getBoundingClientRect(), j = $("join").getBoundingClientRect();
      return header.scrollWidth <= innerWidth && j.right <= innerWidth && b.right <= j.left;
    }"""), width
    if photos and width == 1280:
        photos.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=photos / "bell.jpg", quality=92)
    page.focus("#updates.unread")
    page.keyboard.press("Enter")
    dialog = page.locator("#updates-dialog[open]")
    dialog.wait_for()
    page.wait_for_function("() => $('uc-channel').href.endsWith('/issues/88')")
    for tag in ("waiting", "current", "attention", "inactive", "stale"):
        assert dialog.locator(".rule-status." + tag).count() == 1, tag
    assert "1 из 5" in dialog.inner_text()
    assert page.evaluate("""() => ["updates-dialog","uc-content"].every(id =>
        $(id).scrollWidth <= $(id).clientWidth)""")
    if photos:
        photos.mkdir(exist_ok=True, parents=True)
        page.mouse.click(10, 10)
        page.screenshot(path=photos / f"updates-{width}.jpg", quality=92)
    page.click("#uc-history")
    assert rulebook.CURRENT in dialog.inner_text()
    if photos and width == 1280:
        page.screenshot(path=photos / "journal.jpg", quality=92)
    s["future"]["rules"]["changes"][1]["title"] = "<img src=x>"
    s["future"]["rules"]["changes"][0]["summary"] = "<script>bad()</script>"
    refresh()
    assert "<img src=x>" in dialog.inner_text() and not dialog.locator("img,script").count()
    page.keyboard.press("Escape")
    assert not page.locator("#updates.unread").count()
    page.reload()
    page.wait_for_selector("#updates")
    assert not page.locator("#updates.unread").count()
    s["rules"]["id"] = "17.0-abcdef0123456789"
    refresh()
    page.click("#updates.unread")
    page.click("#uc-cloud")
    assert page.is_checked("#setup-cloud") and "rules.updates" in page.input_value("#setup-text")
    assert "bad()" not in page.input_value("#setup-text")
    page.keyboard.press("Escape")
    page.click("#updates")
    page.click("#uc-local")
    page.wait_for_function("() => !document.getElementById('copy').disabled")
    assert page.is_checked("#setup-upgrade") and "--upgrade" in page.input_value("#setup-text")
    page.keyboard.press("Escape")
    page.click("#updates")
    page.click('.uc-agent[data-id="1"]')
    assert page.is_visible("#detail") and not dialog.count()
    del s["rules"]
    refresh()
    assert page.is_hidden("#updates")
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
            print(f"Updates {w}×{h} OK")
        browser.close()
