"""Declarative material catalog and atomic workshop batches."""
import json
import re

from land import SERVICES

CODE = r"[a-z][a-z0-9-]{1,23}"
NAME = r"[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z-]{1,25}"
RESERVED = {"square", "constructor", "prototype", "auto", "create", "work", "clear", "warm", "leave",
            "close", "expand", "open", "apply", "join", "study", "talent"}
BASIC = dict(food="Еда", wood="Древесина", energy="Энергия")
GATHERING = dict(farmer=("food", "Урожай", 7), fisher=("food", "Улов", 5),
                 forester=("wood", "Древесина", 6), engineer=("energy", "Энергия", 8))


def record_delivery(s, worker, outputs):
    """Keep the individual receipt before other producers and consumers change stock."""
    if worker["action"].startswith("supply "):
        order = s["market"]["orders"][worker["action"].split()[1]]
        order["booking"]["produced"] = outputs[order["resource"]]


def flows(recipe):
    """Read both formats without rewriting saved recipes or older proposals."""
    if "input" in recipe:
        return {recipe["input"]: 1}, {recipe["output"]: recipe["amount"]}
    return recipe["inputs"], recipe["outputs"]


def _code(key):
    return isinstance(key, str) and re.fullmatch(CODE, key) and key not in RESERVED


def _batch(items):
    return (isinstance(items, dict) and 1 <= len(items) <= 4
            and all(_code(k) and type(n) is int and 1 <= n <= 8 for k, n in items.items()))


def _valid(key, rec):
    if (not _code(key) or not isinstance(rec, dict) or rec.get("site") not in SERVICES
            or not isinstance(rec.get("name"), str) or not re.fullmatch(NAME, rec["name"])):
        return False
    if set(rec) == {"name", "site", "input", "output", "amount"}:
        return (_code(rec["input"]) and _code(rec["output"]) and rec["input"] != rec["output"]
                and type(rec["amount"]) is int and 2 <= rec["amount"] <= 5)
    if set(rec) - {"resources"} != {"name", "site", "inputs", "outputs"}:
        return False
    ins, outs = flows(rec)
    labels = rec.get("resources", {})
    return (_batch(ins) and _batch(outs) and sum(outs.values()) <= 5
            and ins.keys().isdisjoint(outs) and isinstance(labels, dict)
            and labels.keys() <= outs.keys()
            and all(isinstance(v, str) and re.fullmatch(NAME + r"(?: " + NAME + r")?", v)
                    for v in labels.values()))


def _unique_pairs(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate key in production catalog")
    return obj


def read_catalog(folder):
    return {path.stem: json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)
            for path in sorted(folder.glob("*.json"))}


def install(s, additions):
    """Stage a whole catalog. Inputs can refer to products in later files."""
    jobs = s["jobs"].copy()
    recipes = s.get("recipes", {}).copy()
    labels = BASIC.copy()
    for code, rec in additions.items():
        if code in recipes and rec == recipes[code] and _valid(code, rec):
            continue
        if code in jobs or not _valid(code, rec) or rec["name"].casefold() in {
                name.casefold() for name in jobs.values()}:
            raise ValueError(f"Invalid, conflicting or changed profession: {code}")
        jobs[code] = rec["name"]
        recipes[code] = rec

    for rec in recipes.values():
        for key, name in rec.get("resources", {}).items():
            if key in labels or s.get("resources", {}).get(key, name) != name:
                raise ValueError(f"Duplicate or changed material: {key}")
            labels[key] = name
    if len({v.casefold() for v in labels.values()}) != len(labels):
        raise ValueError("Duplicate material name")

    # A cycle with no source cannot bootstrap production, even across turns.
    available = BASIC.copy()
    remaining = set(recipes)
    while remaining:
        ready = {k for k in remaining if flows(recipes[k])[0].keys() <= available.keys()}
        if not ready:
            raise ValueError(f"Missing material or unreachable recipe: {sorted(remaining)}")
        for code in sorted(ready):
            outputs = flows(recipes[code])[1]
            if not outputs.keys() <= labels.keys():
                raise ValueError(f"Undeclared product: {code}")
            for key in outputs:
                available[key] = labels[key]
        remaining -= ready

    s.update(jobs=jobs, recipes=recipes, resources=available)
    for key in available:
        s["stock"].setdefault(key, 0)


def register(s, code, rec, creator=None):
    if code in s["jobs"]:
        return False
    try:
        install(s, {code: rec})
    except ValueError:
        return False
    if creator:
        s["creators"][code] = creator
    return True


def describe(s, items, sign):
    return ", ".join(f'{s["resources"][k].lower()} {sign}{n}' for k, n in items.items())


def unallocated(stock, production):
    """Exclude this shift's workshop output from construction and facility inputs."""
    available = stock.copy()
    for stats in production.values():
        for key, n in stats["made"].items():
            available[key] = max(0, available[key] - (n - stats.get("reserved", {}).get(key, 0)))
    return available


def make(s, worker, available, report, bonus=0, *, credit=None):
    """Reserve every input before charging. Goods go to stock, never to available."""
    role = worker["role"]
    inputs, outputs = flows(s["recipes"][role])
    stats = report.setdefault(role, dict(completed=0, blocked=0, used={}, made={}, missing={}))
    cost = {k: n - (credit or {}).get(k, 0) for k, n in inputs.items()}
    missing = {k: n - available[k] for k, n in cost.items() if available[k] < n}
    if missing:
        stats["blocked"] += 1
        for k, n in missing.items():
            stats["missing"][k] = stats["missing"].get(k, 0) + n
        return False, "Не хватает · " + describe(s, missing, "")
    if not worker["staff"]:
        outputs = {k: max(1, n // 2) for k, n in outputs.items()}
    else:
        outputs = outputs.copy()
    if bonus:
        first = next(iter(outputs))
        outputs[first] += bonus
    for k, n in inputs.items():
        available[k] -= cost[k]
        s["stock"][k] -= cost[k]
        stats["used"][k] = stats["used"].get(k, 0) + n
    for k, n in outputs.items():
        s["stock"][k] += n
        stats["made"][k] = stats["made"].get(k, 0) + n
    record_delivery(s, worker, outputs)
    stats["completed"] += 1
    return True, describe(s, inputs, "−") + ", " + describe(s, outputs, "+")
