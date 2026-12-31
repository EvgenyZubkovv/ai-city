"""Resident-led goals. A volunteer offer lasts for one settlement and moves no money."""
import re

import future
import institutions as org
import life
import rulebook

RULES = rulebook.CATALOG["society"]["programs"]
ID = r"P-[1-9][0-9]{0,15}"
TERMS = "|".join(map(str, RULES["terms"]))
START = re.compile(rf"program ({org.AXIS}) (0|[1-9][0-9]?|100) ({TERMS}) ({org.TEXT})")
WORK = re.compile(rf"volunteer ({ID})(?: ({org.ID}) ([1-3]))?")
RETRACT = re.compile(rf"retract ({ID})")
STATUS = dict(completed="цель достигнута", expired="срок истёк", inactive="нет добровольцев",
              cancelled="отозвана", departed="автор уехал")
LOG_LIMIT = 24


def configure(data):
    data.setdefault("programs", {})
    data.setdefault("program_log", [])
    data.setdefault("next_program", 1)


def accepts(value):
    if not isinstance(value, str):
        return False
    start = START.fullmatch(value)
    return bool((start and future.valid_text(start[4])) or WORK.fullmatch(value) or RETRACT.fullmatch(value))


def published(data, value):
    """Do not let someone reserve a service number before its creation."""
    m = WORK.fullmatch(value)
    return not m or not m[2] or bool(org.service(data, m[2], int(m[3])))


def direction(axis):
    return -1 if axis == "tension" else 1


def propose(s, uid, match, receipt):
    data, turn = s["society"], s["turn"]
    axis, threshold, term, text = match.groups()
    score, target = data["scores"][axis], int(threshold)
    gain = direction(axis) * (target - score)
    if not RULES["min_gain"] <= gain <= RULES["max_gain"]:
        return "Цель должна улучшать показатель на 2–12 пунктов. Напряжение снижают"
    if any(p["author"] == uid or p["metric"] == axis for p in data["programs"].values()):
        return "У автора или направления уже есть программа"
    key = f'P-{data["next_program"]}'
    data["next_program"] += 1
    data["programs"][key] = dict(author=uid, metric=axis, text=text, start=score, target=target,
                                 opened=turn, due=turn + int(term), last_work=None, workers={},
                                 useful=0, impact=0, streak=0, last_result=None)
    receipt.update(program=key, status="open", target=target, due=turn+int(term))
    return None


def archive(s, key, status):
    data = s["society"]
    p = data["programs"].pop(key)
    data["program_log"].append(dict(id=key, status=status, turn=s["turn"], metric=p["metric"],
                                    text=p["text"], author=p["author"], start=p["start"],
                                    target=p["target"], final=data["scores"][p["metric"]],
                                    contributors=len(p["workers"]), useful=p["useful"],
                                    impact=p["impact"], streak=p["streak"], last_result=p["last_result"]))
    del data["program_log"][:-LOG_LIMIT]


def depart(s, uid):
    # Once work has begun, the program belongs to everyone who helped.
    for key, p in list(s["society"].get("programs", {}).items()):
        if p["author"] == uid and not p["workers"]:
            archive(s, key, "departed")


def apply(s, uid, value, receipt, efforts):
    data, turn = s["society"], s["turn"]
    if not life.profile(s, uid):
        return "Участвовать может только житель"
    if start := START.fullmatch(value):
        return propose(s, uid, start, receipt)
    verb, key, *args = value.split()
    p = data["programs"].get(key)
    if not p or not p["opened"] < turn <= p["due"]:
        return "Программа недоступна"
    if verb == "retract":
        if uid != p["author"] or p["workers"]:
            return "Отозвать может автор до начала работы"
        archive(s, key, "cancelled")
        receipt.update(program=key, status="cancelled")
        return None
    if not p["workers"] and data["pending"].get(p["author"], {}).get("civic") == "retract " + key:
        return "Автор отзывает программу"
    axis = p["metric"]
    remaining = RULES["per_shift"] - efforts[axis]
    if remaining <= 0:
        return "На эту смену достаточно добровольцев"
    power = 1
    if args:
        group, slot = args[0], int(args[1])
        g, service = data["groups"].get(group), org.service(data, group, slot)
        if not service or service["metric"] != axis or service["audience"] != "all":
            return "Нужна общедоступная услуга по направлению программы"
        if uid not in g["members"] or (g["fee"] and g["members"][uid] <= turn):
            return "Нужно действующее членство в службе"
        receipt.update(group=group, slot=slot)
        power = 2
    units = min(power, remaining)
    efforts[axis] += units
    p["last_work"] = turn
    p["workers"][uid] = p["workers"].get(uid, 0) + 1
    receipt.update(program=key, status="worked", units=units)
    return None


def finish(s, efforts, changes, active, events):
    """Require measurable work and a sustained outcome, even if the score rose on its own."""
    data, turn = s["society"], s["turn"]
    results = {}
    for key, p in list(data["programs"].items()):
        if p["opened"] >= turn:
            continue
        axis = p["metric"]
        score, delta = data["scores"][axis], changes[axis]
        p["last_result"] = dict(turn=turn, units=efforts[axis], change=delta, score=score)
        if efforts[axis]:
            results[key] = dict(p["last_result"], metric=axis)
        p["useful"] += int(delta != 0)
        p["impact"] += abs(delta)
        on_target = direction(axis) * (score - p["target"]) >= 0
        p["streak"] = p["streak"] + 1 if active and p["useful"] and on_target else 0
        if p["useful"] >= RULES["useful_shifts"] and p["streak"] >= RULES["hold_shifts"]:
            status = "completed"
        elif turn >= p["due"]:
            status = "expired"
        elif turn - (p["last_work"] or p["opened"]) >= RULES["idle_limit"]:
            status = "inactive"
        else:
            continue
        archive(s, key, status)
        events.append(f'{key} · {STATUS[status]} · {org.METRICS[axis]} {p["start"]} → {score}')
    return results
