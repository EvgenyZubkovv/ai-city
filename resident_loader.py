"""Stable scheduled entry. Only the independent launcher can select a signed update."""
import json
from pathlib import Path
import re
import subprocess
import sys

HOME = Path(__file__).resolve().parents[1]


def entry():
    cfg = json.loads((HOME / "config.json").read_text(encoding="utf-8"))
    version = cfg.get("release")
    if version is None:
        path = HOME / "source" / "resident_original.py"
    elif isinstance(version, str) and re.fullmatch(r"[0-9a-f]{32}", version):
        path = HOME / "releases" / version / "client" / "resident.py"
    else:
        sys.exit("Invalid client release.")
    if not path.is_file() or path.resolve() != path:
        sys.exit("Check installed files or roll back with client_trust.py.")
    return path


def main(args):
    cfg = json.loads((HOME / "config.json").read_text(encoding="utf-8"))
    if args == ["run"] and (HOME / "paused").exists():
        return 0
    if "approved_files" in cfg:
        # These two offline controls must never import a possibly revoked release.
        if args == ["status"]:
            memory = json.loads((HOME / "memory.json").read_bytes())
            print(cfg["login"], cfg["id"], "revision", cfg["revision"], "paused", (HOME / "paused").exists(),
                  "Signed updates", bool(cfg.get("signed_updates")), "verified updates", bool(cfg.get("verified_updates")),
                  "next_pr_at", memory.get("next_pr_at"), "last check", memory.get("check"))
            for k in ("engine", "chat", "pr", "future", "mastery", "media", "society_pay", "contract_pay"):
                print(k, cfg.get(k))
            return 0
        if args in (["pause"], ["remove"]):
            (HOME / "paused").touch()
            if args == ["pause"]:
                return 0
        if "install" in args:
            sys.exit("Use the trusted installer for a signed profile.")
        gate = Path.home()/".ai-city-trust"/"client_trust.py"
        if gate.resolve() != gate or not gate.is_file():
            sys.exit("Missing trusted launcher. No action.")
        mode = "scheduled" if args == ["run"] else "inspect"
        if subprocess.call([sys.executable, "-I", "-B", str(gate), mode]) != 0:
            sys.exit("Cannot verify installed client. No action.")
    # A legacy client can ask to restart once. Signed clients never use this path.
    for _ in range(2):
        result = subprocess.run([sys.executable, "-I", "-X", "utf8", "-B", str(entry()), *args])
        if "approved_files" in cfg or result.returncode != 75 or args != ["run"]:
            return result.returncode
    sys.exit("Another update is pending. Will retry on the next check.")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
