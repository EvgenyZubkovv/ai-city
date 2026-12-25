"""Offline workspace for an authorized developer agent. No repository writes or PR credentials."""
import argparse
import difflib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import future

ROOT = Path(__file__).resolve().parent
MODULE = re.compile(r"[a-z][a-z0-9_]{0,62}\.py")
EXCLUDED = ("resident", "check_", "test_", "engine_lab")
DATA = ("capabilities.json", "docs/island.json")


def files():
    for pattern in ("*.py", "professions/*.json", *DATA):
        for p in ROOT.glob(pattern):
            if p.is_file() and not p.is_symlink():
                yield p.relative_to(ROOT)


def prepare(work, code, idea):
    work.mkdir(parents=True, exist_ok=False)
    for rel in files():
        dest = work / rel
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / rel, dest)
    (work / "TASK.md").write_text(future.brief(code, idea), encoding="utf-8")


def isolated(folder, args):
    """Run only the selected source copy in a read-only Linux sandbox, without inherited secrets."""
    exe = Path(sys.executable).resolve()
    cmd = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session",
           "--tmpfs", "/tmp", "--dev", "/dev", "--proc", "/proc"]
    mounts = [Path("/usr"), Path("/lib"), Path("/lib64"), Path("/etc/ld.so.cache")]
    if not exe.is_relative_to("/usr"):
        mounts.append(Path(sys.base_prefix))
    for path in mounts:
        if path.exists():
            cmd += ["--ro-bind", str(path), str(path)]
    cmd += ["--symlink", "usr/bin", "/bin", "--ro-bind", str(folder), "/review",
            "--chdir", "/review", str(exe), "-E", "-s", "-B", *args]
    env = dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME="/tmp")
    return subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=120)


def verify(work, code, idea):
    """Only copy engine modules and one new test. Never run code in the author's workspace."""
    slug = idea["goal"]["code"]
    test = "test_engine_" + slug.replace("-", "_") + ".py"
    if (ROOT / test).exists() or not (work / test).is_file():
        raise ValueError(f"Provide a new regression suite {test}")
    changed = {}
    for path in sorted(work.glob("*.py")):
        name = path.name
        if not MODULE.fullmatch(name) or path.is_symlink() or not path.is_file():
            raise ValueError("Invalid source file")
        base = ROOT / name
        before = base.read_text(encoding="utf-8") if base.exists() else ""
        after = path.read_text(encoding="utf-8")
        if after == before:
            continue
        if (name != test and name.startswith(EXCLUDED)) or not after.endswith("\n"):
            raise ValueError(f"Unexpected change in {name}")
        changed[name] = (before, after)
    if test not in changed or len(changed) < 2:
        raise ValueError("Both a new test and an engine change are required")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for rel in files():
            (folder / rel).parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / rel, folder / rel)
        (folder / test).write_text(changed[test][1], encoding="utf-8")
        baseline = isolated(folder, ["-m", "unittest", "-q", test])
        if baseline.returncode != 1 or "FAILED (failures=" not in baseline.stderr:
            raise ValueError("The new test must demonstrate an assertion failure on the baseline")
        for name, (_, after) in changed.items():
            (folder / name).write_text(after, encoding="utf-8")
        smoke = ("import city, future, copy\n"
                 f"assert future.IMPLEMENTED.get({code!r}) == {slug!r}\n"
                 "s=city.new_city()\n"
                 "city.advance(s, [], 'sync', '2026-01-01T01:00:00Z')\n"
                 "for i in range(500):\n"
                 "    at=s['clock']['next_boundary']\n"
                 "    city.advance(s, [], 'tick', at)\n"
                 "    saved=copy.deepcopy(s)\n"
                 "    city.advance(s, [], 'tick', at)\n"
                 "    assert saved==s and s['turn']==i+2 and min(s['stock'].values())>=0\n")
        for args in (["-m", "unittest", "-q", test], ["-m", "unittest", "-q"], ["-c", smoke]):
            result = isolated(folder, args)
            if result.returncode:
                raise RuntimeError(result.stderr[-1600:])
    return "".join(line for name, (before, after) in changed.items()
                   for line in difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                                   "a/" + name if before else "/dev/null", "b/" + name))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "verify"])
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("idea")
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    state = json.loads(args.snapshot.read_text(encoding="utf-8"))
    item = state["future"]["ideas"].get(args.idea)
    if (not re.fullmatch(future.ID, args.idea) or not item or item["state"] != "review"
            or item["goal"]["kind"] != "engine" or item["ballot"]["state"] != "passed"
            or not re.fullmatch("[a-z][a-z0-9-]{1,23}", item["goal"]["code"])):
        parser.error("Choose an approved engine proposal awaiting review")
    work = args.workspace.resolve()
    if work.is_relative_to(ROOT):
        parser.error("Use a separate workspace outside this repository")
    if args.mode == "prepare":
        prepare(work, args.idea, item)
    else:
        patch = verify(work, args.idea, item)
        # Issue a patch only after every check succeeds. Never push or merge here.
        with (work / "review.patch").open("x", encoding="utf-8") as file:
            file.write(patch)


if __name__ == "__main__":
    main()
