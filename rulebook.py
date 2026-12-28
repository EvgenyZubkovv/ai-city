"""Publish one coherent edition with the city. Receipts never grant a permission."""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
MODULES = ("resident", "resident_tasks", "resident_providers", "resident_proposals", "city", "economy",
           "market", "production", "construction", "facilities", "land", "voting", "governance",
           "laws", "planning", "science", "technology", "mastery", "media", "future", "treasury", "rulebook")
DATA = ("capabilities.json", "RULEBOOK.md", "docs/island.json")
CATALOG = json.loads((ROOT / DATA[0]).read_text(encoding="utf-8"))
GUIDE = (ROOT / DATA[1]).read_text(encoding="utf-8")
SCHEMA = 1
EDITION = r"[0-9]{1,5}\.[0-9]{1,5}"
RECEIPT = EDITION + r"-[a-f0-9]{16}"


def files(root):
    yield from (name + ".py" for name in MODULES)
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


def publish(s):
    reports = s.get("rules", {}).get("reports", {})
    s["rules"] = dict(schema=SCHEMA, id=CURRENT, client=CLIENT, guide=GUIDE, reports=reports)


def record(s, uid, receipt, comment_id):
    if "rules" not in s:
        return
    rules = s["rules"]
    # Only the last accepted move counts. Never infer a version for older clients.
    if receipt == rules["id"] and uid in s["people"]:
        rules["reports"][uid] = dict(id=receipt, turn=s["turn"], comment=comment_id)
    else:
        rules["reports"].pop(uid, None)
