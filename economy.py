"""Career and business rules. All public commands are data, never Python code."""
import json
from pathlib import Path
import re

CATALOG = Path(__file__).parent / "professions"
CODE = r"[a-z][a-z0-9-]{1,23}"
NAME = r"[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z-]{1,25}"
RES = r"(?:energy|wood|food)"
COMMAND = re.compile(
    rf"/city ([1-9][0-9]{{0,8}}) (work|leave|close|expand|auto (?:city|income|founder)"
    rf"|(?:join|study|open|apply) {CODE}|create {CODE} {NAME} {RES} {RES})"
)
RESOURCES = dict(food="еда", wood="древесина", energy="энергия")
LOCATIONS = dict(food="farmer", wood="forester", energy="engineer")
SITES = ("farmer", "fisher", "forester", "engineer", "builder", "teacher")
# Each complete project expands one municipal service, in project order.
EXPANSION = ("fisher", "farmer", "teacher", "builder", "forester", "engineer")
RESERVED = {"square", "constructor", "prototype", "auto", "create", "work", "leave",
            "close", "expand", "open", "apply", "join", "study"}
PRICE = 6
UPGRADE = 4


def recipe_ok(key, rec):
    return (re.fullmatch(CODE, key) and key not in RESERVED and
            isinstance(rec, dict) and set(rec) == {"name", "input", "output", "amount", "site"}
            and isinstance(rec["name"], str) and re.fullmatch(NAME, rec["name"])
            and rec["input"] in RESOURCES and rec["output"] in RESOURCES
            and rec["input"] != rec["output"] and rec["site"] in SITES
            and type(rec["amount"]) is int and 2 <= rec["amount"] <= 5)


def register(s, code, rec, creator=None):
    if (not recipe_ok(code, rec) or code in s["jobs"] or
            rec["name"].casefold() in {v.casefold() for v in s["jobs"].values()}):
        return False
    s["jobs"][code] = rec["name"]
    s["recipes"][code] = rec
    if creator:
        s["creators"][code] = creator
    return True


def migrate(s, catalog=CATALOG):
    """Add new fields, never overwrite a resident, historical turn or active recipe."""
    s.setdefault("recipes", {})
    s.setdefault("creators", {})
    s.setdefault("firms", {})
    for p in s["people"].values():
        p.setdefault("firm", "")
        p.setdefault("auto", "")
        p.setdefault("skills", [p["role"]] if p["level"] == 2 else [])
    for path in sorted(catalog.glob("*.json")):
        key = path.stem
        rec = json.loads(path.read_text(encoding="utf-8"))
        if key in s["recipes"] and s["recipes"][key] == rec:
            continue
        if not register(s, key, rec):
            raise ValueError(f"Invalid, conflicting or changed profession: {key}")
    capacity(s)


def capacity(s):
    s["limits"] = {role: (2 + (s["built"] + 5 - EXPANSION.index(role)) // 6
                           if role in EXPANSION else 1 + s["built"] // 6)
                   for role in s["jobs"]}


def location(s, role):
    return s["recipes"][role]["site"] if role in s["recipes"] else role


def seats(s, role):
    return s["limits"][role] - sum(p["staff"] and not p["firm"] and p["role"] == role
                                   for p in s["people"].values())


def hiring(s, key):
    return s["firms"][key]["size"] - sum(p["firm"] == key for p in s["people"].values())


def owned(s, uid):
    return next((k for k, b in s["firms"].items() if b["owner"] == uid), "")


def close_firm(s, key):
    del s["firms"][key]
    for p in s["people"].values():
        if p["firm"] == key:
            p.update(firm="", staff=False, detail="Предприятие закрыто · свободная практика")


def release(s, uid):
    key = owned(s, uid)
    if key:
        close_firm(s, key)
    del s["people"][uid]
    return key


def qualify(p, role):
    if role not in p["skills"]:
        p["skills"].append(role)


def choose(s, uid, p):
    """Opt-in local policy. An external model may always override it with one order."""
    policy = p["auto"]
    role = p["role"]
    if owned(s, uid):
        return "work"
    if policy == "founder" and p["level"] == 2 and p["coins"] >= PRICE:
        key = "shop-" + uid
        if key not in s["firms"]:
            return "open " + key
    if p["level"] == 1:
        return "work"
    jobs = list(s["jobs"])
    r = s["stock"]
    need = min(r, key=lambda k: r[k] / {"food": max(1, len(s["people"])), "wood": 3, "energy": 6}[k])

    def score(job, firm):
        output = s["recipes"].get(job, {}).get("output",
                {"farmer": "food", "fisher": "food", "forester": "wood", "engineer": "energy"}.get(job))
        recipe = s["recipes"].get(job)
        if recipe and not r[recipe["input"]]:
            return -10
        value = (6 if policy == "city" else 2) * (output == need)
        value += (5 if policy == "income" else 1) * bool(firm)
        value += 3 * (job in p["skills"]) + (role == job) + (p["firm"] == firm and job == role)
        return value

    choices = [(score(role, p["firm"]), "work")] if p["staff"] else []
    for job in jobs:
        if seats(s, job) > 0 and not (p["staff"] and role == job and not p["firm"]):
            choices.append((score(job, ""), "join " + job))
    for k, b in s["firms"].items():
        if hiring(s, k) and p["firm"] != k and (not role or b["role"] in p["skills"]):
            choices.append((score(b["role"], k), "apply " + k))
    if choices:
        return max(choices, key=lambda pair: pair[0])[1]
    return "work" if role else "study " + LOCATIONS[need]


def order(s, uid, p, cmd):
    """An invalid request returns None and does not use a turn or debit an account."""
    verb, *params = cmd.split()
    firms = s["firms"]
    role = p["role"]
    owner = owned(s, uid)
    if verb == "work":
        return "Работа" if role else None
    if verb == "close" and owner:
        close_firm(s, owner)
        return f"Закрыто предприятие {owner}"
    if verb == "expand" and owner and p["coins"] >= UPGRADE:
        firms[owner]["size"] += 1
        p["coins"] -= UPGRADE
        return f"{owner} · открыта ещё одна вакансия"
    if owner:
        return None
    if verb == "open":
        key = params[0]
        if (p["level"] < 2 or not role or p["coins"] < PRICE or key in firms
                or key in RESERVED or (key.startswith("shop-") and key != "shop-" + uid)):
            return None
        firms[key] = dict(owner=uid, role=role, size=3, revenue=0, dividends=0)
        p.update(firm=key, staff=True, coins=p["coins"] - PRICE)
        return f"Открыто предприятие {key} · два места"
    if verb == "create":
        key, name, src, out = params
        if uid in s["creators"].values() or src == out:
            return None
        rec = dict(name=name, input=src, output=out, amount=3, site=LOCATIONS[out])
        if not register(s, key, rec, uid):
            return None
        capacity(s)
        qualify(p, key)
        p.update(role=key, staff=True, level=2, firm="")
        return f"Создана профессия «{name}»"
    if verb == "apply":
        key = params[0]
        if key not in firms or not hiring(s, key):
            return None
        job = firms[key]["role"]
        if role and job not in p["skills"]:
            return None
        qualify(p, job)
        p.update(role=job, firm=key, staff=True, level=2)
        return f"Работа в {key}"
    if verb not in ("join", "study") or params[0] not in s["jobs"]:
        return None
    job = params[0]
    if p["staff"] and job == role and not p["firm"]:
        return None
    if verb == "study" and job in p["skills"]:
        return None
    staff = verb == "join" and seats(s, job) > 0 and (not role or job in p["skills"])
    if staff:
        qualify(p, job)
    level = 2 if job in p["skills"] else p["level"] if job == role else 0
    p.update(role=job, staff=staff, level=level, firm="")
    return "Специалист" if staff else "Свободная практика" if level == 2 else "Учёба"


def pay(s, p):
    """Public contracts pay for successful production only."""
    if not p["firm"]:
        p["coins"] += 3 if p["staff"] else 1
        return
    b = s["firms"][p["firm"]]
    b["revenue"] += 5
    b["dividends"] += 1
    p["coins"] += 4
    s["people"][b["owner"]]["coins"] += 1
