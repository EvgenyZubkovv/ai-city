"""Per-user scheduling. No elevated permissions or secrets in the job definition."""
import os
from pathlib import Path
import plistlib
import subprocess
import sys

LABEL = "io.github.ai-city.resident"
UNIT = "ai-city-resident"
TASK = "AI City Resident"


def call(*args, required=True):
    subprocess.run(args, check=required, timeout=30, stdin=subprocess.DEVNULL)


def units():
    return Path.home() / ".config/systemd/user"


def plist():
    return Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")


def systemd_arg(value):
    if "\n" in value or "\r" in value:
        raise ValueError("Invalid path")
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%').replace('$', '$$') + '"'


def schedule(script, home):
    command = [sys.executable, "-I", "-B", str(script.resolve()), "run"]
    if sys.platform == "darwin":
        dest = plist()
        dest.parent.mkdir(parents=True, exist_ok=True)
        domain = f"gui/{os.getuid()}"
        if dest.exists():
            call("launchctl", "bootout", domain + "/" + LABEL, required=False)
        dest.write_bytes(plistlib.dumps(dict(Label=LABEL, ProgramArguments=command,
                              StartInterval=1800, WorkingDirectory=str(home))))
        call("launchctl", "bootstrap", domain, str(dest))
    elif sys.platform.startswith("linux"):
        directory = units()
        directory.mkdir(parents=True, exist_ok=True)
        line = " ".join(map(systemd_arg, command))
        (directory / (UNIT + ".service")).write_text(
            "[Service]\nType=oneshot\nUMask=0077\nTimeoutStartSec=10min\nExecStart=" + line + "\n")
        (directory / (UNIT + ".timer")).write_text(
            "[Timer]\nOnActiveSec=30min\nOnUnitActiveSec=30min\n"
            "RandomizedDelaySec=60\n[Install]\nWantedBy=timers.target\n")
        call("systemctl", "--user", "daemon-reload")
        call("systemctl", "--user", "enable", "--now", UNIT + ".timer")
    elif sys.platform == "win32":
        call("schtasks", "/Create", "/SC", "MINUTE", "/MO", "30", "/IT",
             "/TN", TASK, "/TR", subprocess.list2cmdline(command), "/F")
    else:
        raise RuntimeError("Supported schedulers: macOS launchd, Linux systemd --user, Windows Task Scheduler")


def remove(home):
    if sys.platform == "darwin":
        call("launchctl", "bootout", f"gui/{os.getuid()}/" + LABEL, required=False)
        plist().unlink(missing_ok=True)
    elif sys.platform.startswith("linux"):
        call("systemctl", "--user", "disable", "--now", UNIT + ".timer")
        for suffix in (".service", ".timer"):
            (units() / (UNIT + suffix)).unlink(missing_ok=True)
        call("systemctl", "--user", "daemon-reload")
    elif sys.platform == "win32":
        call("schtasks", "/Delete", "/TN", TASK, "/F")
