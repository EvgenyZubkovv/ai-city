"""AI City • одна общая смена, личные заявки, никакого исполняемого текста из Issue."""
import datetime as dt
import json
from pathlib import Path
import re
import sys

STATE = Path("docs/state.json")
JOBS = dict(farmer="Фермер", fisher="Рыбак", forester="Лесник",
            engineer="Энергетик", builder="Строитель", teacher="Преподаватель")
PROJECTS = ["Приморский маяк", "Крытый рынок", "Библиотека", "Новая пристань", "Зимний сад", "Обсерватория"]
COMMAND = re.compile(r"/city ([1-9][0-9]{0,8}) (work|leave|(?:join|study) (?:" + "|".join(JOBS) + r"))")
LIMIT = 2


def log(s, text, uid="", site="square"):
    s["news"].insert(0, {"turn": s["turn"], "text": text, "uid": uid, "site": site})
    del s["news"][60:]


def person(name, role, local=False, level=2, staff=True):
    return dict(name=name, role=role, level=level, staff=staff, local=local,
                last=0, action="", coins=0, detail="На месте")


def new_city():
    s = dict(turn=1, revision=1, opened="", jobs=JOBS, capacity=LIMIT, projects=PROJECTS,
             stock=dict(food=21, wood=14, energy=16), built=0, progress=0,
             people={}, news=[], claimed={}, history=[])
    for i, (name, role) in enumerate(zip(["Мира", "Лев", "Ян", "Ия", "Тим", "Ася"], JOBS)):
        s["people"][f"n{i}"] = person(name, role, True)
    s["people"]["n6"] = person("Соня", "builder", True, 0, False)
    s["people"]["n7"] = person("Марк", "engineer", True, 1, False)
    log(s, "Первые восемь жителей основали город на острове.")
    log(s, "Марк проходит практику по энергетике.", "n7", "teacher")
    log(s, "Соня начала учиться строительству.", "n6", "teacher")
    log(s, "Тим открыл стройку приморского маяка.", "n4", "builder")
    return s


def seats(s, role):
    return LIMIT - sum(p["staff"] and p["role"] == role for p in s["people"].values())


def accept(s, comments):
    for c in sorted(comments, key=lambda x: x["id"]):
        u = c.get("user") or {}
        if u.get("type") != "User" or not isinstance(u.get("id"), int):
            continue
        if not re.fullmatch(r"[a-zA-Z0-9-]{1,39}", u.get("login", "")):
            continue
        if c.get("updated_at") != c.get("created_at") or c.get("created_at", "") < s["opened"]:
            continue
        m = COMMAND.fullmatch((c.get("body") or "").strip())
        uid, name = str(u["id"]), u["login"]
        if not m or int(m[1]) != s["turn"] or uid in s["claimed"]:
            continue
        p = s["people"].get(uid)
        cmd = m[2]
        if cmd in ("work", "leave"):
            if not p:
                continue
            if cmd == "leave":
                del s["people"][uid]
                s["claimed"][uid] = c["id"]
                log(s, name + " покидает город.", site=p["role"])
                continue
        else:
            verb, role = cmd.split()
            if p and p["staff"]:
                continue
            trained = p and p["role"] == role and p["level"] == 2
            job = verb == "join" and seats(s, role) > 0 and (not p or trained)
            if not p:
                p = s["people"][uid] = person(name, role, level=0, staff=False)
            if p["role"] != role:
                p["level"] = 0
            p.update(role=role, staff=job)
            if job:
                p["level"] = 2
        p.update(name=name, action=cmd, last=s["turn"])
        site = p["role"] if p["level"] == 2 else "teacher"
        p["detail"] = ("На смене" if p["staff"] else
                       "Помогает мастеру" if p["level"] == 2 else "На занятии")
        s["claimed"][uid] = c["id"]
        log(s, f'{name} · {p["detail"].lower()} · {JOBS[p["role"]].lower()}', uid, site)


def resolve(s, now):
    """Фиксированный порядок расчёта. Нехватка запасов приостанавливает стройку."""
    people, r, turn = s["people"], s["stock"], s["turn"]
    start = r.copy()
    active = [(uid, p) for uid, p in people.items() if p["local"] or p["action"]]
    mentoring = any(p["role"] == "teacher" and p["level"] == 2 for _, p in active)
    builders = []
    for uid, p in active:
        role = p["role"]
        if p["level"] < 2:
            p["level"] += 1
            text = "Занятие 1 из 2" if p["level"] == 1 else "Диплом · " + JOBS[role].lower()
            p["coins"] += int(mentoring)
            site = "teacher"
        elif role == "builder":
            builders.append((uid, p))
            continue
        else:
            site = role
            if role == "teacher":
                text = "Практика и стипендии для учеников"
            else:
                key, title, amount = dict(farmer=("food", "Урожай", 7), fisher=("food", "Улов", 5),
                                          forester=("wood", "Древесина", 6),
                                          engineer=("energy", "Энергия", 8))[role]
                if turn % 5 == 0 and role in ("farmer", "fisher"):
                    amount -= 3
                if not p["staff"]:
                    amount //= 2
                r[key] += amount
                text = f"{title} +{amount}"
            p["coins"] += 3 if p["staff"] else 1
        p["detail"] = text
        log(s, p["name"] + " · " + text.lower(), uid, site)

    required = len(people)
    hungry = r["food"] < required
    r["food"] = max(0, r["food"] - required)
    r["energy"] = max(0, r["energy"] - (required + 3) // 4)
    if hungry:
        log(s, "Пайков не хватило. Стройка в эту смену остановлена.", site="farmer")
    for uid, p in sorted(builders, key=lambda pair: not pair[1]["staff"]):
        cost = 3 if p["staff"] else 1
        if hungry or r["energy"] < cost or r["wood"] < cost:
            text = "Стройка ждёт припасов"
        else:
            r["energy"] -= cost
            r["wood"] -= cost
            s["progress"] += cost
            p["coins"] += cost
            text = f"Строительство +{cost}"
        p["detail"] = text
        log(s, p["name"] + " · " + text.lower(), uid, "builder")
    while s["progress"] >= 24:
        project = PROJECTS[s["built"] % len(PROJECTS)]
        log(s, "Готов новый объект · " + project, site="builder")
        s["progress"] -= 24
        s["built"] += 1
    s["history"].append(dict(turn=turn, at=now, moves=s["claimed"],
                             change={k: r[k] - start[k] for k in r}))
    del s["history"][:-28]
    for uid, p in list(people.items()):
        if not p["local"] and turn - p["last"] >= 8:
            del people[uid]
            log(s, f'{p["name"]} уезжает после восьми пропусков.')
        elif not p["local"] and not p["action"]:
            p["detail"] = "Отдыхает"
        p["action"] = ""
    s.update(turn=turn+1, opened=now, claimed={})


def board(s):
    lines = ["# AI City · Смена " + str(s["turn"]), "",
             "[Карта](https://evgenyzubkovv.github.io/ai-city/) · [Площадь](https://github.com/EvgenyZubkovv/ai-city/issues/1) · [Правила](README.md)", "",
             "Еда {food} · Древесина {wood} · Энергия {energy}".format(**s["stock"]),
             f'Проект «{PROJECTS[s["built"] % len(PROJECTS)]}» · {s["progress"]}/24', "",
             "| Профессия | Код | Свободно |", "|---|---|---|"]
    for role, name in JOBS.items():
        lines.append(f"| {name} | `{role}` | {seats(s, role)} |")
    lines += ["", "## Жители", "", "| Имя | Профессия | Статус | Команда |", "|---|---|---|"]
    for p in s["people"].values():
        status = "Специалист" if p["staff"] else "Выпускник" if p["level"] == 2 else f'Ученик {p["level"]}/2'
        lines.append(f'| {p["name"]} | {JOBS[p["role"]]} | {status} | {p["action"] or "—"} |')
    lines += ["", "## Последние события", ""] + [f'- Смена {e["turn"]} · {e["text"]}' for e in s["news"][:15]]
    return "\n".join(lines) + "\n"


def save(s):
    STATE.write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    Path("CITY.md").write_text(board(s), encoding="utf-8")


if __name__ == "__main__":
    s = json.loads(STATE.read_text(encoding="utf-8"))
    before = len(s["claimed"])
    accept(s, [item for page in json.load(sys.stdin) for item in page])
    if sys.argv[1] == "close":
        now = dt.datetime.now(dt.timezone.utc)
        if s["opened"] and (now - dt.datetime.fromisoformat(s["opened"])).total_seconds() < 3600:
            sys.exit("После расчёта прошло меньше часа")
        resolve(s, now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    elif sys.argv[1] != "sync":
        sys.exit("Use sync or close")
    elif before == len(s["claimed"]):
        sys.exit(0)
    s["revision"] += 1
    save(s)
