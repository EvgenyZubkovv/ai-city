"""City-wide, bounded production effects of completed research."""
from collections import Counter

# Prerequisites precede their dependants. Thresholds count production points, not workers.
BRANCHES = {
    "energy": ("energy", 4, ()),
    "materials": ("wood", 4, ()),
    "ecology": ("food", 4, ()),
    "automation": ("tools", 8, ("energy", "materials")),
    "logistics": ("ore", 8, ("materials", "ecology")),
    "electronics": ("chips", 8, ("automation", "logistics")),
}
MAX_LEVEL = 2


def refresh(sc):
    """Derive levels from the permanent register. Keep only earned points across updates."""
    counts = Counter(p["field"] for p in sc["discoveries"].values())
    previous = sc.get("tree", {})
    tree, unlocked = {}, {}
    for key, (resource, threshold, parents) in BRANCHES.items():
        old = previous.get(key, {})
        level = min(MAX_LEVEL, counts[key], *(tree[k]["level"] for k in parents))
        if level > old.get("level", 0):
            unlocked[key] = level
        # A discovery may precede its prerequisites, including at the second level.
        needs = [] if level == MAX_LEVEL else [
            k for k in parents if tree[k]["level"] <= level]
        tree[key] = dict(resource=resource, threshold=threshold, requires=list(parents),
                         discoveries=counts[key], level=level, max_level=MAX_LEVEL,
                         missing=needs, progress=old.get("progress", 0))
    sc["tree"] = tree
    return unlocked


def produce(s, gathered, production, services):
    """Credit each product once, after all spending and deliveries, before new discoveries."""
    made = set(gathered)
    for row in production.values():
        made.update(row["made"])
    for row in services.values():
        if row["kind"] == "make":
            made.update(row["made"])

    effects = {}
    for key, node in s["science"]["tree"].items():
        resource, level = node["resource"], node["level"]
        if not level or resource not in made:
            continue
        bonus, node["progress"] = divmod(node["progress"] + level, node["threshold"])
        s["stock"][resource] += bonus
        effects[key] = dict(level=level, resource=resource, progress=node["progress"], bonus=bonus)
    return effects


def settle(s, effects, research, log):
    """Activate discoveries together, including any dependants already on the register."""
    sc = s["science"]
    unlocked = {}
    if any(row["state"] == "discovered" for row in research.get("projects", {}).values()):
        unlocked = refresh(sc)
    if effects or unlocked:
        s["history"][-1]["technology"] = dict(production=effects, unlocked=unlocked)
    for key, level in unlocked.items():
        log(s, f'{sc["fields"][key]["name"]} · уровень {level} со следующей смены', site="teacher")


def board(s):
    sc = s["science"]
    if not sc.get("tree"):
        return []
    lines = ["", "### Дерево технологий", "",
             "Одна производительная смена даёт по очку за уровень. За полный счётчик город получает +1 к запасу.",
             "", "| Направление | Уровень | Открытия | До следующего уровня | Ресурс | Очки |",
             "|---|---:|---:|---|---|---:|"]
    for key, node in sc["tree"].items():
        level = node["level"]
        needs = [f'{sc["fields"][k]["name"]} {level + 1}' for k in node["missing"]]
        if node["discoveries"] <= level < node["max_level"]:
            needs.insert(0, "Открытие")
        name = s["resources"].get(node["resource"], node["resource"])
        lines.append(f'| {sc["fields"][key]["name"]} | {level}/{node["max_level"]} | '
                     f'{node["discoveries"]} | {", ".join(needs) or "Максимум"} | {name} | '
                     f'{node["progress"]}/{node["threshold"]} |')
    last = s["history"][-1] if s["history"] else {}
    gains = [s["resources"][r["resource"]] + " +1"
             for r in last.get("technology", {}).get("production", {}).values() if r["bonus"]]
    if gains:
        lines += ["", "В прошлом расчёте · " + ", ".join(gains)]
    return lines
