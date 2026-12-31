"""Where people work. This view never hires, spends, grants seats or runs a recipe."""

# A shared temporary station has no cadastral address, build cost or economic bonus.
# Coordinates are in island units. They do not consume a project or business plot.
CAMPS = {
    "camp-mine": dict(name="Горный лагерь", x=830, y=334, width=64, template="prospecting"),
    "camp-bakery": dict(name="Походная пекарня", x=171, y=331, width=64, template="oven"),
    "camp-industry": dict(name="Промплощадка", x=592, y=176, width=64, template="industrial"),
    "camp-media": dict(name="Выездная студия", x=747, y=508, width=64, template="fieldstudio"),
    "camp-craft": dict(name="Ремесленный двор", x=412, y=189, width=64, template="craft"),
}

# Existing recipes keep their historical site field for compatibility with older clients.
PROFILES = {
    "miner": ("Шахта", "mine", "camp-mine"),
    "baker": ("Пекарня", "bakery", "camp-bakery"),
    "smelter": ("Металлургический завод", "foundry", "camp-industry"),
    "refiner": ("Завод кремния", "silicon", "camp-industry"),
    "chipmaker": ("Завод микрочипов", "fab", "camp-industry"),
    "toolsmith": ("Кузница", "forge", "camp-craft"),
}
STOKER = ("Котельная", "workshop", "camp-industry")


def base(s, role):
    if role in s.get("science", {}).get("roles", {}):
        return "teacher"
    if role in s.get("media", {}).get("roles", {}):
        return "camp-media"
    if role == (s.get("builtins") or {}).get("stoker", "stoker"):
        return STOKER[2]
    if role in s.get("recipes", {}):
        return PROFILES[role][2] if role in PROFILES else "camp-craft"
    return role


def profile(s, role):
    """Display profile of the actual role code, including a migrated stoker."""
    if role == (s.get("builtins") or {}).get("stoker", "stoker"):
        return STOKER
    return PROFILES.get(role)


def publish(s):
    """Derive stable home addresses from completed buildings and the current roster."""
    if "land" not in s:
        return
    buildings = s["land"]["buildings"]
    roles = {}
    for role in s["jobs"]:
        home = base(s, role)
        roles[role] = dict(site=home, ready=[], pending=[])
    for code, project in s.get("initiatives", {}).items():
        role = project.get("role")
        if role not in roles:
            continue
        info = roles[role]
        info["ready" if project.get("completed") else "pending"].append(code)

    sites = s.get("construction", {}).get("sites", {})
    free = sorted(sites.keys() - s.get("initiatives", {}).keys(),
                  key=lambda code: (sites[code] == "coast", code))
    for role, info in roles.items():
        ready = info["ready"]
        ready.sort(key=lambda code: (s["initiatives"][code]["completed"], code))
        if ready and info["site"] != role:
            info["site"] = "site-" + ready[0].lower()
        info["temporary"] = info["site"] in CAMPS
        if info["temporary"] and free and not info["pending"]:
            info["proposal"] = f"propose {role} {free[0]}"

    assignments = {}
    teams = {}
    for uid, person in s["people"].items():
        role = person["role"]
        firm = "firm-" + person.get("firm", "")
        if person.get("level", 0) < 2:
            assignments[uid] = "teacher"
        elif firm in buildings:
            assignments[uid] = firm
        elif role in roles:
            assignments[uid] = roles[role]["site"]
            if person.get("staff") and not person.get("firm"):
                teams.setdefault(role, []).append(uid)

    for role, workers in teams.items():
        ready = roles[role]["ready"]
        if not ready:
            continue
        # Keep original municipal seats in their own buildings. A specialist's
        # first dedicated building also takes over the temporary workplace.
        workers.sort(key=lambda uid: (not s["people"][uid].get("local"), uid))
        if base(s, role) == role:
            workers = workers[max(0, s["limits"][role] - len(ready)):]
        for i, uid in enumerate(workers):
            assignments[uid] = "site-" + ready[i % len(ready)].lower()

    home = {}
    for uid, duty in s.get("labor", {}).get("duties", {}).items():
        home[uid] = assignments[uid]
        if duty["kind"] == "train":
            assignments[uid] = "teacher"
        elif "firm" in duty and "firm-" + duty["firm"] in buildings:
            assignments[uid] = "firm-" + duty["firm"]
        else:
            assignments[uid] = roles[duty["role"]]["site"]

    s["workplaces"] = dict(version=1, roles=roles, assignments=assignments,
                           temporary={key: v.copy() for key, v in CAMPS.items()})
    if home:
        s["workplaces"]["home"] = home


def location(s, role, uid=None):
    sites = s.get("workplaces", {})
    if uid is not None and uid in sites.get("assignments", {}):
        return sites["assignments"][uid]
    info = sites.get("roles", {}).get(role)
    return info["site"] if info else base(s, role)


def address(s, site):
    b = s["land"]["buildings"].get(site)
    if b:
        return f'{b["name"]} · {b["plot"]}'
    return CAMPS[site]["name"] + " · временно" if site in CAMPS else "—"


def board(s):
    data = s.get("workplaces")
    if not data:
        return []
    lines = ["", "## Рабочие места", "",
             "Временные площадки не занимают участки. Профильный объект можно предложить через "
             "`propose ПРОФЕССИЯ УЧАСТОК`. Стройка начинается по решению жителей.", ""]
    for role, info in data["roles"].items():
        if not (info["temporary"] or info["ready"] or info["pending"]):
            continue
        sites = ["site-" + code.lower() for code in info["ready"]]
        if info["site"] not in sites:
            sites.insert(0, info["site"])
        titles = [address(s, site) for site in sites]
        if info["pending"]:
            titles.append("проект на " + ", ".join(info["pending"]))
        elif info.get("proposal"):
            titles.append(f'вариант `{info["proposal"]}`')
        lines.append(f'- {s["jobs"][role]} (`{role}`) · ' + " / ".join(titles))
    return lines
