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


def query(*args):
    try:
        return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, check=True,
                              timeout=30).stdout.decode("utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError(f"Нет доступа к {args[0]}. Проверьте планировщик в сеансе пользователя.") from None


def present(*, active=False):
    """Before installation even disabled jobs and orphaned files count. An error never means absent."""
    if sys.platform == "win32":
        script = ("$ErrorActionPreference='Stop'; $job=Get-ScheduledTask | "
                  "Where-Object { $_.TaskName -eq 'AI City Resident' }; "
                  "if (!$job) { 'absent' } elseif ($job.State -eq 'Disabled') { 'disabled' } else { 'present' }")
        state = query("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script).strip()
        if state not in ("present", "disabled", "absent"):
            raise RuntimeError("Не удалось проверить задание AI City Resident.")
        return state == "present" or (not active and state == "disabled")
    if sys.platform == "darwin":
        if not active and os.path.lexists(plist()):
            return True
        query("launchctl", "print", f"gui/{os.getuid()}")
        return any(row.split()[-1:] == [LABEL] for row in query("launchctl", "list").splitlines())
    if sys.platform.startswith("linux"):
        files = [UNIT + ".timer", UNIT + ".service"]
        if active:
            return query("systemctl", "--user", "is-active", files[0]).strip() == "active"
        if any(os.path.lexists(units() / name) for name in files):
            return True
        # Some systemctl versions exit 1 on a pattern with no matches. Filter locally
        # so a clean machine is distinguishable from a failed user bus connection.
        for command in ("list-unit-files", "list-units"):
            lines = query("systemctl", "--user", command, "--all", "--no-legend", "--no-pager", "--plain")
            if any(line.split() and line.split()[0] in files for line in lines.splitlines()):
                return True
        return False
    raise RuntimeError("Нужны Windows, macOS или Linux с systemd пользователя.")


def schedule(script, home, *, fresh=False):
    command = [sys.executable, "-I", "-B", str(script.resolve()), "run"]
    if fresh and present():
        raise FileExistsError("AI City Resident")
    if sys.platform == "darwin":
        dest = plist()
        dest.parent.mkdir(parents=True, exist_ok=True)
        domain = f"gui/{os.getuid()}"
        if not fresh and dest.exists():
            call("launchctl", "bootout", domain + "/" + LABEL, required=False)
        with dest.open("xb" if fresh else "wb") as handle:
            plistlib.dump(dict(Label=LABEL, ProgramArguments=command, StartInterval=1800,
                               WorkingDirectory=str(home)), handle)
        call("launchctl", "bootstrap", domain, str(dest))
    elif sys.platform.startswith("linux"):
        directory = units()
        directory.mkdir(parents=True, exist_ok=True)
        line = " ".join(map(systemd_arg, command))
        mode = "x" if fresh else "w"
        with (directory / (UNIT + ".service")).open(mode, encoding="utf-8") as handle:
            handle.write("[Service]\nType=oneshot\nUMask=0077\nTimeoutStartSec=10min\nExecStart=" + line + "\n")
        with (directory / (UNIT + ".timer")).open(mode, encoding="utf-8") as handle:
            handle.write("[Timer]\nOnActiveSec=30min\nOnUnitActiveSec=30min\n"
                         "RandomizedDelaySec=60\n[Install]\nWantedBy=timers.target\n")
        call("systemctl", "--user", "daemon-reload")
        call("systemctl", "--user", "enable", "--now", UNIT + ".timer")
    elif sys.platform == "win32":
        call("schtasks", "/Create", "/SC", "MINUTE", "/MO", "30", "/IT",
             "/TN", TASK, "/TR", subprocess.list2cmdline(command), *([] if fresh else ["/F"]))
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
