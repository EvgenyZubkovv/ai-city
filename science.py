"""Civic research. Only the field of a registered discovery affects production."""
import re

import life
import technology
import treasury
import mastery
import voting
from construction import TITLE

ROLES = dict(scientist="Учёный", researcher="Исследователь", inventor="Изобретатель")
FIELDS = dict(energy=("Энергетика", "scientist"), materials=("Материалы", "scientist"),
              ecology=("Экология", "researcher"), logistics=("Логистика", "researcher"),
              automation=("Автоматизация", "inventor"), electronics=("Электроника", "inventor"))
RESEARCH = rf"research {voting.SCIENCE_ID}"
COMMANDS = (rf"(?:fund )?invent (?:{'|'.join(FIELDS)}) {TITLE}"
            rf"|pledge {voting.SCIENCE_ID} [1-9][0-9]?|{RESEARCH}")
RULES = dict(cost=6, grant=3, target=12, duration=12, draw=2)


def configure(s):
    if "science" in s:
        return
    # A legacy craft may already own the code, the name or both.
    jobs, roles = s["jobs"], {}
    names = {name.casefold() for name in jobs.values()}
    for kind, name in ROLES.items():
        code, number = kind, 1
        while code in jobs:
            code = f"{kind}-{number}"
            number += 1
        roles[code] = kind
        jobs[code] = name if name.casefold() not in names else name + " (наука)"
    fields = {key: dict(name=name, role=next(k for k in roles if roles[k] == kind))
              for key, (name, kind) in FIELDS.items()}
    s["science"] = dict(roles=roles, fields=fields, rules=RULES.copy(), next_id=1,
                        knowledge=0, projects={}, discoveries={})


def bonus(s, role):
    return int(any(p["role"] == role and "service" not in p and
                   0 < p.get("completed", 0) < s["turn"] for p in s["initiatives"].values()))


def work(s, p, uid=None):
    points = 1 + int(p["staff"]) + bonus(s, p["role"])
    points += life.bonus(s, uid, "science", points)
    s["science"]["knowledge"] += points
    return f"Знания города +{points}"


def needed(project):
    return project["cost"] - project["grant"] - sum(project["pledges"].values())


def unassigned(project):
    return project["target"] - project["progress"] - sum(b["points"] for b in project["team"].values())


def free(sc):
    return sc["knowledge"] - sum(b["draw"] for p in sc["projects"].values() for b in p["team"].values())


def depart(s, uid):
    # The pledge stays with the project. A new character cannot claim the refund.
    for p in s.get("science", {}).get("projects", {}).values():
        if uid in p["pledges"] and uid not in p["forfeited"]:
            p["forfeited"].append(uid)


def order(s, uid, p, cmd):
    sc = s.get("science")
    if (not sc or p["local"] or not p["role"] or p["level"] < 2 or not re.fullmatch(COMMANDS, cmd)):
        return
    verb, key, *args = cmd.removeprefix("fund ").split()
    if verb == "invent":
        name = " ".join(args)
        projects = sc["projects"]
        grant = sc["rules"]["grant"] if cmd.startswith("fund ") else 0
        if (len(name) > 32 or p["coins"] < 1 or grant > s["treasury"]["available"]
                or any(row["author"] == uid for row in projects.values())
                or any(name.casefold() == row["name"].casefold()
                       for group in (projects, sc["discoveries"]) for row in group.values())):
            return
        code = f'S-{sc["next_id"]}'
        sc["next_id"] += 1
        ballot = voting.schedule(s["turn"], dict(voting=s["construction"]["voting"], fee=0))
        projects[code] = dict(sc["rules"], author=uid, name=name, field=key, opened=s["turn"],
                              ballot=ballot, grant=grant, pledges={uid: 1}, forfeited=[],
                              progress=0, contributors={}, team={}, used=0)
        p["coins"] -= 1
        if grant:
            treasury.refresh(s)
        return f"{code} · предложена технология «{name}» · взнос 1 мон."

    code = key.upper()
    project = sc["projects"].get(code)
    if not project or voting.pending(project) or s["turn"] > project["deadline"]:
        return
    if verb == "pledge":
        amount = int(args[0])
        if amount > min(p["coins"], needed(project)) or uid in project["forfeited"]:
            return
        p["coins"] -= amount
        pledges = project["pledges"]
        pledges[uid] = pledges.get(uid, 0) + amount
        return f"{code} · взнос {amount} мон."

    # Reserve only knowledge already held at admission. New work becomes available next shift.
    room = unassigned(project)
    if needed(project) or not room or uid in project["team"]:
        return
    base = 1 + int(p["role"] == sc["fields"][project["field"]]["role"])
    draw = min(project["draw"], free(sc), max(0, room - base))
    points = min(room, base + draw)
    points += life.bonus(s, uid, "science", base, room=room - points)
    project["team"][uid] = dict(points=points, draw=draw)
    return f"{code} · исследование +{points} · из запаса знаний {draw}"


def settle(s, initial, log):
    """Resolve votes, contributions and refunds once, after taxable wages."""
    sc, turn = s["science"], s["turn"]
    gained = sc["knowledge"] - initial
    events = {}
    for code, p in list(sc["projects"].items()):
        result = {}
        if voting.pending(p):
            decision = voting.decide(s, p)
            if not decision:
                continue
            p["ballot"] = decision
            outcome = decision["state"]
            if outcome == "passed":
                p["deadline"] = turn + p["duration"]
            result["ballot"] = decision
        else:
            for uid, contribution in p["team"].items():
                draw, points = contribution["draw"], contribution["points"]
                sc["knowledge"] -= draw
                p["used"] += draw
                p["progress"] += points
                mastery.note(s, uid, "research", points)
                p["contributors"][uid] = p["contributors"].get(uid, 0) + points
                result["points"] = result.get("points", 0) + points
                result["draw"] = result.get("draw", 0) + draw
            p["team"].clear()
            if p["progress"] == p["target"]:
                outcome = "discovered"
            elif turn >= p["deadline"]:
                outcome = "expired"
            elif not result:
                continue
            else:
                outcome = "research"
        text = voting.RESULTS.get(outcome, f'Прогресс {p["progress"]}/{p["target"]}')
        if outcome == "discovered":
            text = "Открытие"
            p["completed"] = turn
            for uid in dict.fromkeys([p["author"], *p["contributors"]]):
                mastery.note(s, uid, "discovery", 3, active=False)
            sc["discoveries"][code] = sc["projects"].pop(code)
            result.update(grant=p["grant"], private=sum(p["pledges"].values()))
        elif outcome not in ("research", "passed"):
            if outcome == "expired":
                text = "Срок истёк"
            refunds = {uid: n for uid, n in p["pledges"].items()
                       if uid in s["people"] and uid not in p["forfeited"]}
            for uid, n in refunds.items():
                s["people"][uid]["coins"] += n
            result.update(refunds=refunds, released=p["grant"])
            text += f" · возвращено {sum(refunds.values())} мон."
            del sc["projects"][code]
        events[code] = dict(result, name=p["name"], state=outcome)
        log(s, f'{code} · {p["name"]} · {text}', site="teacher")
    if events or gained:
        return dict(gained=gained, knowledge=sc["knowledge"], projects=events)
    return {}


def board(s):
    sc = s.get("science")
    if not sc:
        return []
    lines = ["", "## Наука и исследования", "",
             f'Знания города · {sc["knowledge"]}, свободно {free(sc)}. Открытий · {len(sc["discoveries"])}.',
             "Пример идеи · `invent energy Солнечная панель`. Для заявки на грант добавьте `fund`.",
             "После голосования · `pledge S-1 2` для взноса или `research S-1` для работы над оплаченной идеей.",
             "Направления · " + ", ".join(f'{v["name"]} (`{k}`, `{v["role"]}`)' for k, v in sc["fields"].items())]
    for code, p in sc["projects"].items():
        status = voting.status(p) if voting.pending(p) else (
            f'до смены {p["deadline"]} включительно · {p["progress"]}/{p["target"]} · осталось назначить {unassigned(p)}')
        lines.append(f'- {code} · {p["name"]} · {p["field"]} · {status} · грант {p["grant"]} · '
                     f'нужно ещё {needed(p)} мон.')
    for code, p in list(sc["discoveries"].items())[-10:][::-1]:
        lines.append(f'- Открытие · {code} · {p["name"]} · {p["field"]} · смена {p["completed"]}')
    return lines + technology.board(s)
