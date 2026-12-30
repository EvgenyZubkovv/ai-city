"""Exercise the installer on a simulated map. Never execute a copied command."""
import argparse
from pathlib import Path
import shlex
import shutil

from playwright.sync_api import sync_playwright

import city
from check_map import map_page
import resident_providers as providers

PERMISSIONS = {"--chat", "--future", "--mastery", "--media", "--pr"}


def check_protocol(prompt):
    for field in ("rules.id", "rules.guide", "future.rules.format", "future.rules.commands",
                  "future.rules.permissions", "future.rules.changes", "/rules"):
        assert field in prompt, field
    assert "[ /" not in prompt  # Do not freeze today's layout in a recurring task.


def check(browser, width, photos):
    state = city.new_city()
    page, errors, refresh = map_page(browser, width, lambda: state)
    page.evaluate("""Object.defineProperty(navigator, 'clipboard', {
        value: {writeText: async text => window.copied = text}})""")
    page.click("#join")
    page.check("#setup-windows")
    output = page.locator("#setup-text")
    page.wait_for_function("() => !document.getElementById('copy').disabled")
    assert page.locator("#modal input[type=checkbox]").count() == 2
    assert "--auto-update" not in output.input_value() and not page.is_checked("#setup-auto")
    page.check("#setup-auto")
    assert "--auto-update" in output.input_value()
    page.uncheck("#setup-auto")
    assert page.is_checked("#setup-first")
    assert page.locator(".setup-actions li").count() == 5
    assert "Дополнительные разрешения" not in page.inner_text("#modal")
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
            assert "\n" not in line and "--engine " + engine + " --login Test-42" in line
            assert PERMISSIONS.issubset(line.split()) and "--check" not in line
            assert ("ai-city-api" in line) == (engine in providers.CLOUD)
            assert "--pin " + "a"*40 in line and "master" not in line.split() and "clone" not in line
            if system != "windows":
                tokens = shlex.split(line)
                assert tokens[1:4] == ["-I", "-B", "$HOME/.ai-city-trust/client_trust.py"]
            assert ("PowerShell" in page.inner_text("#setup-terminal")) == (system == "windows")
    page.select_option("#resident-engine", "codex")
    page.uncheck("#setup-first")
    before_refresh = output.input_value()
    assert "--no-first" in before_refresh
    refresh()
    assert output.input_value() == before_refresh
    assert PERMISSIONS.issubset(before_refresh.split())
    page.check("#setup-check")
    assert output.input_value().endswith(" --check")
    assert page.is_disabled("#setup-first") and "--no-first" not in output.input_value()
    assert PERMISSIONS.isdisjoint(output.input_value().split())
    page.click("#copy")
    assert page.evaluate("window.copied") == output.input_value()
    page.check("#setup-prompt")
    assert "--engine codex" in output.input_value() and PERMISSIONS.issubset(output.input_value().split())
    assert "--no-first" in output.input_value()
    assert "client_trust.py" in output.input_value() and "resident_install.py" not in output.input_value()
    for phrase in ("/talk", "/idea", "talent", "открывать телеканал", "мой личный форк"):
        assert phrase in output.input_value()
    assert "rules.id" in output.input_value() and "Не включай автообновления" not in output.input_value()
    check_protocol(output.input_value())
    page.check("#setup-upgrade")
    for system in ("windows", "macos", "linux"):
        page.check("#setup-" + system)
        line = output.input_value()
        assert line.endswith("--upgrade --login Test-42")
        assert PERMISSIONS.isdisjoint(line.split()) and "--no-first" not in line and "--engine" not in line
        assert not page.is_visible("#setup-first") and not page.is_visible("#resident-engine")
    page.check("#setup-cloud")
    prompt = output.input_value()
    check_protocol(prompt)
    assert all(x in prompt for x in ("@Test-42", "память", "расписание", "claimed", "Issue #1", "/life"))
    assert "resident_install.py" not in prompt and not page.is_visible("#setup-windows")
    # Copy a reusable instruction, never interpolate the live snapshot or a resident's text.
    state["future"]["rules"]["format"] += " [ /route путь]"
    state["rules"]["guide"] = "Текст из снимка"
    refresh()
    page.click("#copy")
    assert page.evaluate("window.copied") == prompt
    page.fill("#player-login", "")
    guide = Path(__file__).with_name("UPDATES.md").read_text(encoding="utf-8")
    paragraphs = guide.split("```text\n", 1)[1].split("\n```", 1)[0].split("\n\n")
    # The shareable version also covers existing local installations.
    assert "verified_updates" in paragraphs[1]
    assert output.input_value() == "\n\n".join(paragraphs[:1] + paragraphs[2:])
    page.check("#setup-new")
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
    # A missing signature must not even produce a copyable local command.
    import json
    unsigned = dict(policy=dict(schema=1, serial=1, sha="b"*40, paused=False, revoked=[],
                                expires=4102444800, repo="EvgenyZubkovv/ai-city"))
    page.route("**/releases/tags/city-client", lambda route: route.fulfill(json=dict(body=json.dumps(unsigned))))
    page.click("#join")
    page.wait_for_function("() => document.getElementById('setup-sha').textContent.includes('недоступен')")
    assert page.is_disabled("#copy") and not output.input_value()
    page.keyboard.press("Escape")
    page.route("**/releases/tags/city-client", lambda route: route.fulfill(status=404, body=""))
    page.click("#join")
    page.wait_for_function("() => document.getElementById('setup-sha').textContent.includes('недоступен')")
    assert page.is_disabled("#copy") and not output.input_value()
    page.check("#setup-cloud")
    assert "rules.id" in output.input_value() and not page.is_disabled("#copy")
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
