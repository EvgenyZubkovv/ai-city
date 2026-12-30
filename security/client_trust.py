"""Standalone trust anchor. Keep this reviewed file and release.pub outside the checkout.

Only stdlib, Git, gh and OpenSSH. Never import code from an unsigned tree.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

REPO = "EvgenyZubkovv/ai-city"
API = "repos/" + REPO
TRUST = Path.home()/".ai-city-trust"
HOME = Path.home()/".ai-city"
SHA = re.compile("[0-9a-f]{40}")
HASH = re.compile("[0-9a-f]{64}")
NAMESPACE = "ai-city-client-v1"
EXTRA = {"resident_loader.py", "resident_install.py"}
DATA = {"client.json", "docs/island.json", "capabilities.json", "RULEBOOK.md"}
PROFESSION = re.compile(r"professions/[a-z][a-z0-9-]{1,23}\.json")


def ensure(ok, text):
    if not ok:
        raise RuntimeError(text)


def run(*cmd, data=b"", cwd=None):
    return subprocess.run(cmd, input=data, capture_output=True, check=True, timeout=90, cwd=cwd,
                          env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1")).stdout


def api(path):
    return json.loads(run("gh", "api", "--hostname", "github.com", API + path))


def provenance(sha):
    """Check the exact merged commit and PR head. A later master must still contain the release."""
    ensure(SHA.fullmatch(sha), "Invalid revision")
    branch = api("/branches/master")
    ensure(branch["protected"] is True, "Unprotected master")
    if branch["commit"]["sha"] != sha:
        ensure(api("/compare/" + sha + "...master")["merge_base_commit"]["sha"] == sha,
               "Release outside master")
    commit = api("/commits/" + sha)
    ensure(commit["sha"] == sha and commit["commit"]["verification"]["verified"] is True,
           "Missing verified commit signature")
    prs = api("/commits/" + sha + "/pulls")
    head = next((p["head"]["sha"] for p in prs if p["merged_at"] and p["merge_commit_sha"] == sha
                 and p["base"]["ref"] == "master" and p["base"]["repo"]["full_name"] == REPO), "")
    ensure(SHA.fullmatch(head), "No merged PR")
    runs = api("/commits/" + head + "/check-runs?check_name=verify")
    ensure(any(c["head_sha"] == head and c["app"]["slug"] == "github-actions" and
               c["name"] == "verify" and c["conclusion"] == "success" for c in runs["check_runs"]),
           "Required verify did not pass")


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def modules(raw):
    names = json.loads(raw)["modules"]
    ensure(isinstance(names, list) and len(set(names)) == len(names) <= 80 and
           all(re.fullmatch("[a-z][a-z0-9_]{0,50}", n) for n in names)
           and {"resident", "city", "resident_update", "rulebook"} <= set(names), "Invalid modules")
    return {n+".py" for n in names} | DATA | EXTRA


def package(repo, sha):
    """Read immutable regular blobs only. No checkout, filters, project imports or hooks."""
    ensure(SHA.fullmatch(sha), "Expected full SHA")
    tree = {}
    for entry in run("git", "--no-replace-objects", "ls-tree", "-rlz", sha, cwd=repo).split(b"\0"):
        if entry:
            head, path = entry.split(b"\t", 1)
            tree[path.decode("utf8")] = head.decode().split()

    def blob(name):
        mode, kind, oid, size = tree[name]
        ensure(mode == "100644" and kind == "blob" and 0 < int(size) <= 512000, "Invalid release file")
        data = run("git", "--no-replace-objects", "cat-file", "blob", oid, cwd=repo)
        ensure(len(data) == int(size), "Incomplete release")
        return data

    names = modules(blob("client.json")) | {n for n in tree if PROFESSION.fullmatch(n)}
    ensure(len(names) <= 130 and len({n.casefold() for n in names}) == len(names), "Invalid package size")
    return {n: blob(n) for n in sorted(names)}


def manifest(repo, sha, serial, revoked, paused, days):
    ensure(1 <= days <= 90 and serial > 0 and all(SHA.fullmatch(x) for x in revoked), "Invalid policy")
    return dict(schema=1, repo=REPO, sha=sha, serial=serial, revoked=sorted(set(revoked)),
                paused=paused, expires=int(time.time())+days*86400,
                files={n: digest(data) for n, data in package(repo, sha).items()})


def sign(policy, key):
    # A maintainer signs one immutable artifact outside the CI environment.
    sig = run("ssh-keygen", "-Y", "sign", "-f", str(key), "-n", NAMESPACE, data=canonical(policy))
    return dict(policy=policy, signature=base64.b64encode(sig).decode())


def authenticate(envelope, trust):
    p = envelope["policy"]
    ensure(len(canonical(envelope)) < 60000, "Oversized release")
    key = (trust/"release.pub").read_text(encoding="utf-8").split()
    ensure(key[0] == "ssh-ed25519" and re.fullmatch("[A-Za-z0-9+/=]+", key[1]), "Invalid public key")
    with tempfile.TemporaryDirectory() as tmp:
        allowed, sig = Path(tmp)/"allowed", Path(tmp)/"signature"
        allowed.write_bytes(("publisher ssh-ed25519 " + key[1] + "\n").encode())
        sig.write_bytes(base64.b64decode(envelope["signature"], validate=True))
        run("ssh-keygen", "-Y", "verify", "-I", "publisher", "-n", NAMESPACE,
            "-f", str(allowed), "-s", str(sig), data=canonical(p))
    ensure(p["schema"] == 1 and p["repo"] == REPO and SHA.fullmatch(p["sha"]) and
           type(p["serial"]) is int and p["serial"] > 0 and type(p["paused"]) is bool and
           type(p["expires"]) is int and time.time() < p["expires"] <= time.time()+91*86400 and
           isinstance(p["revoked"], list) and all(SHA.fullmatch(x) for x in p["revoked"]) and
           set(p["files"]) >= DATA | EXTRA and all(HASH.fullmatch(x) for x in p["files"].values()),
           "Invalid or expired release policy")
    return p


def channel(trust):
    release = api("/releases/tags/city-client")
    ensure(not release["draft"] and not release["prerelease"], "Release not published")
    # JSON inside a fenced block can be read in both the API and GitHub's UI.
    body = release["body"].strip()
    if body.startswith("```json") and body.endswith("```"):
        body = body[7:-3]
    policy = authenticate(json.loads(body), trust)
    # One immutable receipt per serial. Never forget a revocation, even on a manual rollback.
    for path in trust.glob("seen-*.json"):
        old = json.loads(path.read_bytes())
        ensure(old["serial"] < policy["serial"] or old == policy, "Stale or conflicting release")
        ensure(set(old["revoked"]) <= set(policy["revoked"]), "Revocation list shrank")
    saved = trust/("seen-%d.json" % policy["serial"])
    if not saved.exists():
        with saved.open("xb") as f:
            f.write(canonical(policy))
    return policy


def allowed(p, sha):
    ensure(not p["paused"] and p["sha"] == sha and sha not in p["revoked"],
           "Distribution paused, revoked or SHA changed. Check the release.")


def fetch(p, root):
    sha = p["sha"]
    allowed(p, sha)
    provenance(sha)
    objects = Path(root)/"objects"
    run("git", "init", "-q", "--bare", str(objects))
    run("git", "fetch", "-q", "--no-tags", "--depth=1", "https://github.com/"+REPO+".git", sha, cwd=objects)
    files = package(objects, sha)
    ensure({k: digest(v) for k, v in files.items()} == p["files"], "Release manifest mismatch")
    stage = Path(root).resolve()/"verified"
    for name, data in files.items():
        dest = stage/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    return stage


def verify_files(root, files):
    ensure(root.resolve() == root and root.is_dir(), "Bad package directory")
    actual = {}
    for path in root.rglob("*"):
        ensure(not path.is_symlink() and path.resolve() == path, "Unexpected link in installed version")
        if not path.is_dir():
            ensure(path.is_file() and path.stat().st_size <= 512000, "Unexpected installed file")
            actual[path.relative_to(root).as_posix()] = digest(path.read_bytes())
    ensure(actual == files, "Installed files differ from the approved version")


def launch(p, args, automatic=False):
    with tempfile.TemporaryDirectory() as tmp:
        stage = fetch(p, tmp)
        verify_files(stage, p["files"])
        # First project import is AFTER signature, GitHub evidence, allow-list and all file digests.
        sys.path.insert(0, str(stage))
        import resident_install
        resident_install.main(args, approved=p, automatic=automatic)


def check_active(cfg, p):
    ensure(not cfg.get("verified_updates"), "Legacy updater cannot run in a signed installation")
    sha = cfg["revision"]
    ensure(SHA.fullmatch(sha) and sha not in p["revoked"], "Installed release revoked")
    ensure(re.fullmatch("[a-f0-9]{32}", cfg["release"]), "Invalid release path")
    path = HOME/"releases"/cfg["release"]/"client"
    # Bind an older installed version to a policy independently recorded on this device.
    if sha == p["sha"]:
        original = p
    else:
        saved = (json.loads(f.read_bytes()) for f in TRUST.glob("seen-*.json"))
        original = next((x for x in saved if x["sha"] == sha and not x["paused"] and sha not in x["revoked"]), None)
        ensure(original, "No trusted receipt for installed version")
    approved = {name: h for name, h in original["files"].items() if name not in EXTRA}
    ensure(cfg["approved_files"] == approved, "Changed package receipt")
    verify_files(path, approved)


def scheduled(automatic):
    config = HOME/"config.json"
    cfg = json.loads(config.read_bytes())
    os.environ["PATH"] = cfg["path"]
    p = channel(TRUST)
    if automatic and cfg.get("signed_updates") is True and not p["paused"] and p["sha"] != cfg["revision"]:
        launch(p, ["--upgrade", "--auto-update"], automatic=True)
        cfg = json.loads(config.read_bytes())
    check_active(cfg, p)


def main(args):
    if args and args[0] == "sign":
        parser = argparse.ArgumentParser()
        parser.add_argument("sha")
        parser.add_argument("--key", type=Path, required=True)
        parser.add_argument("--serial", type=int, required=True)
        parser.add_argument("--out", type=Path, required=True)
        parser.add_argument("--days", type=int, default=60)
        parser.add_argument("--pause", action="store_true")
        parser.add_argument("--revoke", action="append", default=[])
        a = parser.parse_args(args[1:])
        ensure(not os.environ.get("GITHUB_ACTIONS"), "Sign outside Actions")
        provenance(a.sha)
        p = manifest(Path.cwd(), a.sha, a.serial, a.revoke, a.pause, a.days)
        envelope = sign(p, a.key)
        with a.out.open("xb") as out:
            out.write(b"```json\n"+canonical(envelope)+b"\n```\n")
        return
    if args in (["scheduled"], ["inspect"]):
        return scheduled(args == ["scheduled"])
    p = channel(TRUST)
    print("AI City", p["sha"], "release", p["serial"], "paused", p["paused"], "revoked", p["sha"] in p["revoked"])
    if args == ["info"]:
        return
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--pin", required=True)
    opt, rest = parser.parse_known_args(args)
    allowed(p, opt.pin)
    launch(p, rest)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main(sys.argv[1:])
    except (ValueError, KeyError, TypeError, IndexError, OSError, RuntimeError, subprocess.SubprocessError) as err:
        sys.exit(str(err) if isinstance(err, RuntimeError) else "Release verification failed · " + type(err).__name__)
