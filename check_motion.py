"""Optional browser check for the island's render-only motion layer. No live requests."""
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

import city

DOCS = Path(__file__).parent / "docs"


def page_for(browser, state, reduced=False):
    page = browser.new_page(
        viewport={"width": 1280, "height": 900},
        reduced_motion="reduce" if reduced else "no-preference",
        timezone_id="Asia/Tbilisi",
    )
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def serve(route):
        name = route.request.url.partition("?")[0].split("/")[-1] or "index.html"
        if name == "state.json":
            route.fulfill(json=state)
        elif (DOCS / name).is_file():
            route.fulfill(path=DOCS / name)
        else:
            route.abort()

    page.route("**/*", serve)
    page.set_default_timeout(6000)
    page.goto("http://localhost/")
    page.wait_for_selector("#buildings .poi")
    return page, errors


SNAPSHOT = """() => {
  const tree = document.querySelector('.tree-sway');
  const boat = document.querySelector('.boat-bob');
  const actor = actors.find(a => a.active).e;
  const limb = name => actor.querySelector(`[data-limb="${name}"]`).getAttribute('transform');
  return {
    treeCount: document.querySelectorAll('.tree-sway').length,
    treeAnimation: getComputedStyle(tree).animationName,
    treeTransform: getComputedStyle(tree).transform,
    boatAnimation: getComputedStyle(boat).animationName,
    actor: actor.getAttribute('transform'),
    limbs: ['leg-left','shin-left','leg-right','shin-right','arm-left','arm-right'].map(limb),
  };
}"""


def check(browser, reduced=False):
    state = city.new_city()
    page, errors = page_for(browser, state, reduced)
    snapshot = page.evaluate
    page.wait_for_timeout(250)
    if not reduced:
        # Headless Chrome may start requestAnimationFrame and CSS timelines a
        # little later than the first paint. Wait for the clock to actually
        # start instead of making a timing assertion about the warm-up gap.
        start = snapshot(SNAPSHOT)
        page.wait_for_function(
            """previous => {
              const actor = actors.find(a => a.active).e;
              const animation = document.querySelector('.tree-sway').getAnimations()[0];
              return actor.getAttribute('transform') !== previous.actor &&
                animation && Number(animation.currentTime) > 20;
            }""",
            arg=start,
            timeout=5000,
        )
    before = snapshot(SNAPSHOT)
    page.wait_for_timeout(450)
    after = snapshot(SNAPSHOT)
    assert not errors, errors
    assert before["treeCount"] > 20
    if reduced:
        assert before["treeAnimation"] == "none"
        page.wait_for_timeout(350)
        assert snapshot(SNAPSHOT) == after
    else:
        assert before["treeAnimation"] == "tree-sway"
        assert before["boatAnimation"] == "boat-bob"
        assert before["treeTransform"] != after["treeTransform"]
        assert before["actor"] != after["actor"]
        assert before["limbs"] != after["limbs"]
        page.click("#pause")
        page.wait_for_timeout(100)
        paused = snapshot(SNAPSHOT)
        page.wait_for_timeout(400)
        assert snapshot(SNAPSHOT) == paused
        assert page.locator("#pause").get_attribute("aria-label") == "Продолжить анимацию"
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        check(browser)
        print("Motion OK")
        check(browser, reduced=True)
        print("Motion reduced-motion OK")
        browser.close()
