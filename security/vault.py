"""Append individual verified world commits to an external archive. No network or push."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import guard
else:
    from . import guard

# Last known compatible engine before the writer included an Engine-SHA trailer.
BASE = "e89932d0d8ba2f149f3c010f1e8e2705e40b2948"
ENGINE = "26317f83d4ff96bd94768b11b0c74d36b51a2931"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "--no-replace-objects", *args],
                          check=True, stdout=subprocess.PIPE, timeout=60).stdout


def identity(path):
    raw = (path/"manifest.json").read_bytes()
    meta = guard.decode(raw)
    guard.require(meta["state"] == path.name and guard.SHA.fullmatch(path.name)
                  and guard.SHA.fullmatch(meta["engine"]) and meta["sha256"] == guard.digest(path/"world"),
                  "Snapshot metadata or checksum mismatch")
    state = guard.read(path/"world")
    guard.require(all(state[k] == meta[k] for k in ("revision", "turn", "clock", "claimed"))
                  and state["rules"]["id"] == meta["rules"], "Snapshot index mismatch")
    return state, meta, hashlib.sha256(raw).hexdigest()


def verified(root, wanted=None):
    """Start at the independently stored tip. Never trust a checksum from the live world."""
    pointer = guard.decode((root/"latest.json").read_bytes())
    while True:
        key = pointer["state"]
        guard.require(guard.SHA.fullmatch(key), "Invalid pointer")
        s, meta, sha = identity(root/key)
        guard.require(pointer["digest"] == sha, "Broken archive chain")
        if not wanted or key == wanted:
            return s, meta, pointer
        pointer = meta["previous"]
        guard.require(pointer, "No such archived revision")


def backup(repo, root, tip, *, start=BASE, engine=ENGINE):
    guard.require(all(guard.SHA.fullmatch(key) for key in (tip, start, engine)), "Use full commit IDs")
    root.mkdir(exist_ok=True, parents=True)
    latest = root/"latest.json"
    previous = old = None
    if latest.exists():
        old, _, previous = verified(root)
        start = previous["state"]
    else:
        guard.require(not list(root.iterdir()), "Unindexed vault")
    # Walk back to the exact previous SHA. Reject gaps, forks, merges or forced rewrites.
    todo = []
    sha = tip
    while sha != start:
        guard.require(len(todo) < 2048, "Unexpected gap. Review intermediate commits first.")
        todo.append(sha)
        sha = git(repo, "show", "-s", "--format=%P", sha).decode().strip()
        guard.require(guard.SHA.fullmatch(sha), "Archive diverged or history incomplete")
    if not previous:
        todo.append(start)
    for sha in reversed(todo):
        files = {}
        for line in git(repo, "ls-tree", "-l", sha).decode().splitlines():
            mode, kind, oid, size, name = line.split()
            guard.require(mode == "100644" and kind == "blob" and name in guard.FILES
                          and 0 < int(size) <= guard.FILES[name], "Invalid snapshot tree")
            files[name] = git(repo, "cat-file", "blob", oid)
        trailer = git(repo, "show", "-s", "--format=%B", sha).decode()
        match = re.findall(r"^Engine-SHA: ([0-9a-f]{40})$", trailer, re.M)
        guard.require(len(match) <= 1, "Ambiguous engine")
        if match:
            engine = match[0]
        elif previous:
            _, last_meta, _ = identity(root/previous["state"])
            guard.require(last_meta["engine"] == ENGINE and engine == ENGINE,
                          "Missing Engine-SHA after migration")
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            path = Path(tmp)/"snapshot"
            state = guard.pair(files, path/"world")
            if old:
                guard.transition(old, state)
            meta = {k: state[k] for k in ("revision", "turn", "clock", "claimed")}
            meta.update(state=sha, engine=engine, rules=state["rules"]["id"], previous=previous,
                        sha256=guard.digest(path/"world"),
                        archived=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            raw = (json.dumps(meta, indent=2, sort_keys=True)+"\n").encode()
            (path/"manifest.json").write_bytes(raw)
            guard.require(not (root/sha).exists(), "Existing snapshot")
            path.rename(root/sha)
            old, previous = state, dict(state=sha, digest=hashlib.sha256(raw).hexdigest())
            pointer = Path(tmp)/"next"
            pointer.write_bytes((json.dumps(previous)+"\n").encode())
            os.replace(pointer, latest)
    print("Archived", len(todo), "revisions. Latest", tip)


def restore(root, key, output):
    _, meta, _ = verified(root, key)
    # No overwrite, live checkout, restore-in-place, fetch, execution or remote publication.
    guard.require(not output.exists() and output.name != ".world", "Use a fresh offline directory")
    folder = root/key/"world"
    guard.pair({n: (folder/n).read_bytes() for n in guard.FILES}, output)
    guard.require(guard.digest(output) == meta["sha256"], "Restore mismatch")
    print("Verified", key, "engine", meta["engine"], "turn", meta["turn"], "claims", len(meta["claimed"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["capture", "verify", "restore"])
    parser.add_argument("vault", type=Path)
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.command == "capture" and args.repo:
        backup(args.repo, args.vault, args.sha)
    elif args.command == "restore" and args.out:
        restore(args.vault, args.sha, args.out)
    elif args.command == "verify":
        print(verified(args.vault, args.sha)[1])
    else:
        parser.error("capture needs --repo and restore needs --out")
