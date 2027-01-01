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
    # The performance-friendly scene animates a subset of the crowns; the
    # rest stay in place, so the test asserts sustained wind rather than every
    # tree having a separate CSS animation.
    assert before["treeCount"] > 8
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
        geometry = page.evaluate("""() => {
          let routeInside = 0, roadInside = 0, front = 0, behind = 0, mismatch = 0;
          const plots = Object.values(s.land.plots);
          const inPlot = (x, y) => plots.some(p =>
            Math.abs(x - p.x) / (p.width / 2) + Math.abs(y - p.y) / (p.width / 4) <= 1);
          const ns = "http://www.w3.org/2000/svg";
          for (const part of $("roads").querySelector("path").getAttribute("d").split("M").filter(Boolean)) {
            const el = document.createElementNS(ns, "path");
            el.setAttribute("d", "M" + part); $("roads").appendChild(el);
            const length = el.getTotalLength();
            for (let at = 0; at <= length; at += 2) {
              const q = el.getPointAtLength(at), next = el.getPointAtLength(Math.min(length, at + 1));
              const dx = next.x - q.x, dy = next.y - q.y, len = Math.hypot(dx, dy) || 1;
              for (const side of [-12, 0, 12])
                if (inPlot(q.x - dy / len * side, q.y + dx / len * side)) roadInside++;
            }
            el.remove();
          }
          const world = $("buildings"), buildings = [...world.children].filter(e => e.classList.contains("world-building"));
          for (const a of actors) {
            const pts = a.route;
            for (let i = 0; i < pts.length - 2; i += 2) {
              const n = Math.ceil(Math.hypot(pts[i + 2] - pts[i], pts[i + 3] - pts[i + 1]) / 2);
              for (let j = 0; j <= n; j++) {
                const x = pts[i] + (pts[i + 2] - pts[i]) * j / n;
                const y = pts[i + 1] + (pts[i + 3] - pts[i + 1]) * j / n;
                if (inPlot(x, y)) routeInside++;
              }
            }
          }
          for (let t = 0; t < 80; t += .2) {
            timer = t; draw();
            const index = new Map([...world.children].map((e, i) => [e, i]));
            for (const a of actors) {
              const ar = a.e.getBoundingClientRect(), ay = +a.e.dataset.worldY;
              for (const b of buildings) {
                const r = b.getBoundingClientRect(), by = +b.dataset.worldY;
                const w = Math.min(ar.right, r.right) - Math.max(ar.left, r.left);
                const h = Math.min(ar.bottom, r.bottom) - Math.max(ar.top, r.top);
                if (w * h < 80 || Math.abs(ay - by) < .005) continue;
                const after = index.get(a.e) > index.get(b);
                if (ay > by) front++; else behind++;
                if (after !== (ay > by)) mismatch++;
              }
            }
          }
          return {routeInside, roadInside, front, behind, mismatch};
        }""")
        assert geometry["routeInside"] == 0, geometry
        assert geometry["roadInside"] == 0, geometry
        assert geometry["behind"] > 0 and geometry["front"] > 0, geometry
        assert geometry["mismatch"] == 0, geometry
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
