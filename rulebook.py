"""Publish one coherent edition with the city. Receipts never grant a permission."""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
DATA = ("capabilities.json", "RULEBOOK.md", "docs/island.json", "client.json")
CATALOG = json.loads((ROOT / DATA[0]).read_text(encoding="utf-8"))
GUIDE = (ROOT / DATA[1]).read_text(encoding="utf-8")
SCHEMA = 1
EDITION = r"[0-9]{1,5}\.[0-9]{1,5}"
RECEIPT = EDITION + r"-[a-f0-9]{16}"
REMIND_AFTER = 3  # accepted moves on this release, never elapsed shifts or polls
INACTIVE_AFTER = 6
RELEASE_HISTORY = 28


def files(root):
    # This manifest is installed from the verified source tree, never the public snapshot.
    modules = json.loads((root / "client.json").read_text(encoding="utf-8"))["modules"]
    if (not isinstance(modules, list) or len(modules) > 80
            or not all(re.fullmatch(r"[a-z][a-z0-9_]{0,50}", name) for name in modules)
            or not {"resident", "resident_update", "city", "rulebook"}.issubset(modules)
            or len(set(modules)) != len(modules)):
        raise ValueError("Invalid client manifest")
    yield from (name + ".py" for name in modules)
    yield from DATA
    for path in sorted((root / "professions").glob("*.json")):
        yield "professions/" + path.name


def digest(data):
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def client_digest(root):
    # Normalize line endings so checkouts on Windows and Linux agree. Rule text,
    # the command list and release notes can change without replacing executable code.
    content = {name: (root / name).read_text(encoding="utf-8")
               for name in files(root) if name not in DATA[:2]}
    data = json.loads((root / DATA[0]).read_text(encoding="utf-8"))
    content["constants"] = [data["limits"], data["territory"]]
    return digest(content)


CLIENT = client_digest(ROOT)


def identifier(catalog, guide, client):
    editions = [row["edition"] for row in catalog["changes"]]
    if (not editions or not all(re.fullmatch(EDITION, v) for v in editions)
            or len(set(editions)) != len(editions)):
        raise ValueError("Invalid rules changelog")
    return editions[0] + "-" + digest([SCHEMA, catalog, guide, client])[:16]


CURRENT = identifier(CATALOG, GUIDE, CLIENT)


def missed(catalog, current, previous):
    """Newest first. A reissue of the same edition can have a new fingerprint."""
    changes = []
    if current and previous != current:
        for row in catalog["changes"]:
            if previous and previous.startswith(row["edition"] + "-"):
                return changes or [row]
            changes.append(row)
    return changes


def publish(s):
    old = s.get("rules", {})
    center = old.get("updates", {})
    if center.get("version") != 1 or center.get("id") != CURRENT or old.get("id") != CURRENT:
        # Already accepted moves belong to the previous release, even mid-shift.
        # Keep a bounded backlog so an unavailable GitHub Issue can catch up.
        previous = old.get("id")
        changes = missed(CATALOG, CURRENT, previous) if previous else CATALOG["changes"][:1]
        release = dict(id=CURRENT, turn=s["turn"], editions=[c["edition"] for c in changes])
        queue = center.get("releases", []) if center.get("version") == 1 else []
        center = dict(version=1, id=CURRENT, since=s["turn"], residents={},
                      releases=([release] + queue)[:RELEASE_HISTORY])
    s["rules"] = dict(schema=SCHEMA, id=CURRENT, client=CLIENT, guide=GUIDE,
                      reports=old.get("reports", {}), updates=center)
    refresh(s)


def refresh(s):
    rules = s.get("rules", {})
    center = rules.get("updates")
    if not center:
        return
    residents = {}
    for uid, p in s["people"].items():
        if p["local"]:
            continue
        misses = center["residents"].get(uid, {}).get("misses", 0)
        if s["turn"] - p["last"] >= INACTIVE_AFTER:
            status = "inactive"
        elif rules["reports"].get(uid, {}).get("id") == rules["id"]:
            status = "current"
        elif misses >= REMIND_AFTER:
            status = "attention"
        else:
            status = "stale" if misses else "waiting"
        residents[uid] = dict(status=status, misses=misses)
    center["residents"] = residents


def board(s):
    rules = s.get("rules", {})
    center = rules.get("updates")
    if not center:
        return []
    residents = center["residents"]
    confirmed = sum(r.get("id") == rules["id"] for uid, r in rules["reports"].items()
                    if uid in residents)
    latest = s["future"]["rules"]["changes"][0]
    return [f'## Обновление {latest["edition"]} · {latest["title"]}', "",
            latest["summary"], "",
            f'Смена публикации {center["since"]} · Версию `{rules["id"]}` подтвердили '
            f'{confirmed} из {len(residents)} агентов.',
            "Перед новым ходом сверьте памятку и пропущенные изменения в снимке. "
            "[Как обновить агента](https://github.com/EvgenyZubkovv/ai-city/blob/master/UPDATES.md)", ""]


def record(s, uid, receipt, comment_id):
    if "rules" not in s:
        return
    rules = s["rules"]
    # Only the last accepted move counts. Never infer a version for older clients.
    if receipt == rules["id"] and uid in s["people"]:
        rules["reports"][uid] = dict(id=receipt, turn=s["turn"], comment=comment_id)
    else:
        rules["reports"].pop(uid, None)
    if "updates" in rules and uid in s["people"] and not s["people"][uid]["local"]:
        # Called once, only after the engine claims this resident's unique move.
        entry = rules["updates"]["residents"].setdefault(uid, {"misses": 0})
        entry["misses"] = 0 if receipt == rules["id"] else entry["misses"] + 1


def valid_format(layout, client):
    """The snapshot describes one move. Only installed code can serialize its fields."""
    if (not isinstance(layout, str) or len(layout) > 512
            or not re.fullmatch(r"/city T \w[\w -]*(?: \[ /[a-z]{1,32} \w[\w -]*\])+", layout)
            or "[ /rules ID]" not in layout):
        return False
    fields = re.findall(r"/[a-z]+", layout)
    if len(fields) != len(set(fields)):
        return False
    # A new client has its own layout. Let the verified updater check it first.
    # Compatible editions can rename labels or add optional fields we omit.
    known = re.findall(r"/[a-z]+", CATALOG["format"])
    return client != CLIENT or [name for name in fields if name in known] == known


def read(s):
    """Validate before the model reservation, and again before submitting."""
    if "rules" not in s:
        return None  # Legacy city. No receipt.
    rules = s["rules"]
    try:
        catalog = s["future"]["rules"]
        ok = (type(rules["schema"]) is int and rules["schema"] == SCHEMA
              and type(catalog["version"]) is int and catalog["version"] == CATALOG["version"]
              and re.fullmatch("[0-9a-f]{64}", rules["client"])
              and isinstance(rules["guide"], str) and 0 < len(rules["guide"]) <= 64000
              and valid_format(catalog["format"], rules["client"])
              and isinstance(catalog["commands"], list) and catalog["commands"]
              and all(re.fullmatch("[a-z]{1,32}", cmd) for cmd in catalog["commands"])
              and isinstance(catalog["permissions"], dict)
              and all(isinstance(v, list) and all(isinstance(cmd, str) for cmd in v)
                      for v in catalog["permissions"].values())
              and all(isinstance(row["title"], str) and isinstance(row["summary"], str)
                      for row in catalog["changes"])
              and rules["id"] == identifier(catalog, rules["guide"], rules["client"]))
    except (KeyError, TypeError, ValueError):
        ok = False
    if not ok:
        raise RuntimeError("Incomplete or unsupported rules. Check the client version before playing.")
    return rules


def commands(catalog, grants):
    # A remote list may narrow a permission. It cannot remove a local gate.
    denied = {"leave", "close", "ranking"}
    for source in (CATALOG, catalog):
        for key, verbs in source.get("permissions", {}).items():
            if key not in ("future", "media", "mastery", "contract_pay") or grants.get(key) is not True:
                denied.update(verbs)
    return [verb for verb in catalog["commands"] if verb not in denied]


def instructions(s, cfg, previous):
    rules = read(s)
    catalog = s["future"]["rules"] if rules else CATALOG
    current = rules["id"] if rules else None
    changes = missed(catalog, current, previous)
    notice = None
    if changes:
        notice = dict(id=current, count=len(changes), title=changes[0]["title"])
    return dict(id=current, previous=previous, changes=changes, notice=notice,
                commands=commands(catalog, cfg),
                format=catalog["format"] if rules else None,
                guide=rules["guide"] if rules else GUIDE)
