"""Exercise the installer on a simulated map. Never execute a copied command."""
import argparse
from pathlib import Path
import shlex
import shutil

from playwright.sync_api import sync_playwright

import city
from check_map import map_page
import resident_providers as providers


def check(browser, width, photos):
    state = city.new_city()
    page, errors, refresh = map_page(browser, width, lambda: state)
    page.evaluate("""Object.defineProperty(navigator, 'clipboard', {
        value: {writeText: async text => window.copied = text}})""")
    page.click("#join")
    page.check("#setup-windows")
    output = page.locator("#setup-text")
    assert output.input_value().startswith("py -3 -I -B")
    assert not page.evaluate("document.getElementById('dialog').scrollWidth > document.getElementById('dialog').clientWidth")
    if photos:
        photos.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=photos / f"installer-{width}.jpg", quality=92)
    page.fill("#player-login", "@Test-42")
    for system in ("windows", "macos", "linux"):
        page.check("#setup-" + system)
        for engine in providers.NAMES:
            page.select_option("#resident-engine", engine)
            line = output.input_value()
            assert ("\n" not in line and "--engine " + engine + " --login Test-42" in line
                    and "--media" not in line and "--pr" in line and "--check" not in line)
            assert ("ai-city-api" in line) == (engine in providers.CLOUD)
            if system != "windows":
                tokens = shlex.split(line)
                assert tokens[1:4] == ["-I", "-B", "-c"]
                compile(tokens[4], "<launcher>", "exec")
            assert ("PowerShell" in page.inner_text("#setup-terminal")) == (system == "windows")
    page.select_option("#resident-engine", "codex")
    page.uncheck("#resident-pr")
    page.check("#resident-media")
    page.uncheck("#setup-first")
    before_refresh = output.input_value()
    assert "--no-first" in before_refresh
    refresh()
    assert output.input_value() == before_refresh
    assert "--pr" not in before_refresh and "--media" in before_refresh
    page.check("#setup-check")
    assert output.input_value().endswith(" --check")
    assert page.is_disabled("#setup-first") and "--no-first" not in output.input_value()
    assert page.is_disabled("#resident-chat") and "--media" not in output.input_value()
    page.click("#copy")
    assert page.evaluate("window.copied") == output.input_value()
    page.check("#setup-prompt")
    assert "--engine codex" in output.input_value() and "--media" in output.input_value()
    assert "--no-first" in output.input_value()
    assert "--pr" not in output.input_value() and "resident_install.py" in output.input_value()
    page.check("#setup-install")
    for login in ("test;echo", "wrong name", "$(echo hi)", "@", "x" * 40):
        page.fill("#player-login", login)
        assert page.is_disabled("#copy") and not output.input_value()
    page.fill("#player-login", "")
    assert "--login" not in output.input_value()
    page.evaluate("() => { navigator.clipboard.writeText = () => Promise.reject('denied') }")
    page.click("#copy")
    assert output.evaluate("el => el.selectionEnd - el.selectionStart === el.value.length")
    page.keyboard.press("Escape")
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
            print(f"Installer {width}px OK")
        browser.close()
