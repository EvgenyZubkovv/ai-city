"""Trusted local updater. No remote URLs, shell commands or paths from game data."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid

import rulebook
from resident_proposals import UPSTREAM

API = "repos/" + UPSTREAM
SHA = re.compile("[a-f0-9]{40}")
RESTART = "Client updated. Recheck the shift."
PROFESSION = re.compile(r"professions/[a-z][a-z0-9-]{1,23}\.json")


def verified_master(gh):
    """Trust GitHub's protected master and CI, never a PR ref or state-provided URL."""
    branch = gh.api(API + "/branches/master")
    commit = branch["commit"]
    sha = commit["sha"]
    if (not SHA.fullmatch(sha) or branch["protected"] is not True
            or commit["commit"]["verification"]["verified"] is not True):
        raise RuntimeError("Expected a signed commit on protected master.")
    prs = gh.api(f"{API}/commits/{sha}/pulls")
    head = next((p["head"]["sha"] for p in prs if p["merged_at"] and p["merge_commit_sha"] == sha
                 and p["base"]["ref"] == "master" and p["base"]["repo"]["full_name"] == UPSTREAM), "")
    if not SHA.fullmatch(head):
        raise RuntimeError("No merged pull request for the current master.")
    checks = gh.api(f"{API}/commits/{head}/check-runs?check_name=verify")
    if not any(c["name"] == "verify" and c["app"]["slug"] == "github-actions"
               and c["head_sha"] == head and c["conclusion"] == "success" for c in checks["check_runs"]):
        raise RuntimeError("Missing successful GitHub Actions verify check.")
    return sha


def download(gh, sha, stage):
    tree = gh.api(f"{API}/git/trees/{sha}?recursive=1")
    if tree["truncated"]:
        raise RuntimeError("Incomplete GitHub tree.")
    entries = {item["path"]: item for item in tree["tree"]}

    def fetch(name):
        item = entries.get(name, {})
        if (item.get("mode") != "100644" or item.get("type") != "blob"
                or not SHA.fullmatch(item["sha"]) or not 0 < item["size"] <= 512_000):
            raise RuntimeError("Missing or unsafe client file.")
        blob = gh.api(f'{API}/git/blobs/{item["sha"]}')
        data = base64.b64decode(blob["content"])
        oid = hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
        if len(data) != item["size"] or oid != item["sha"]:
            raise RuntimeError("Unexpected GitHub file content.")
        path = stage / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)

    fetch("client.json")
    paths = list(rulebook.files(stage)) + [name for name in entries if PROFESSION.fullmatch(name)]
    if len(paths) > 128:
        raise RuntimeError("Unexpected client size.")
    for name in paths:
        if name != "client.json":
            fetch(name)


def check(stage, client, expected_id):
    digest = rulebook.client_digest(stage)
    catalog = json.loads((stage / "capabilities.json").read_text(encoding="utf-8"))
    guide = (stage / "RULEBOOK.md").read_text(encoding="utf-8")
    if digest != client or rulebook.identifier(catalog, guide, digest) != expected_id:
        raise RuntimeError("City and verified master differ. Will retry on the next check.")
    # Test a fresh city with the *staged* interpreter imports before touching the selector.
    smoke = ("import sys; sys.path.insert(0, sys.argv[1]); import resident, city, rulebook; "
             "state = city.new_city(); "
             "sys.exit(0 if rulebook.read(state)['id'] == sys.argv[2] else 1)")
    # Path.home() has no fallback on Windows without USERPROFILE. Use a disposable
    # home on all systems instead of exposing the participant's actual profile.
    with tempfile.TemporaryDirectory() as isolated:
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
        env.update(HOME=isolated, USERPROFILE=isolated)
        subprocess.run([sys.executable, "-I", "-B", "-c", smoke, str(stage), expected_id],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=20, check=True,
                       cwd=stage, env=env)


def activate(home, cfg, stage, sha, save):
    """Keep the old tree. A single atomic config replace selects the new entry point."""
    dest = home / "releases"
    if dest.is_symlink():
        raise RuntimeError("Unsafe release directory.")
    dest.mkdir(mode=0o700, exist_ok=True)
    version = dest / uuid.uuid4().hex
    version.mkdir(mode=0o700)
    try:
        stage.rename(version / "client")
        previous = dict(release=cfg.get("release"), revision=cfg.get("revision"))
        save(dict(cfg, revision=sha, release=version.name, previous=previous, verified_updates=True))
    except OSError:
        if (version / "client").exists():
            (version / "client").rename(stage)
        version.rmdir()
        raise


def update(gh, home, cfg, rules, save):
    # Compatibility helper for legacy packages. Signed profiles must never fall back.
    if "approved_files" in cfg or "signed_updates" in cfg:
        raise RuntimeError("Legacy updater disabled for signed clients.")
    sha = verified_master(gh)
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        stage = Path(tmp) / "client"
        stage.mkdir()
        download(gh, sha, stage)
        check(stage, rules["client"], rules["id"])
        gh.check()
        activate(home, cfg, stage, sha, save)
    return RESTART
