"""Stable scheduler entry point. Installed as ~/.ai-city/source/resident.py."""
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
        sys.exit("Check installed files or use resident_install.py --rollback.")
    return path


if __name__ == "__main__":
    for _ in range(2):
        result = subprocess.run([sys.executable, "-I", "-B", str(entry()), *sys.argv[1:]])
        if result.returncode != 75 or sys.argv[1:] != ["run"]:
            sys.exit(result.returncode)
    sys.exit("Another update is pending. Will retry on the next check.")
