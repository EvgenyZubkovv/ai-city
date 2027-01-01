"""Public works commissioned by residents, independent of the municipal queue."""
from copy import deepcopy
import re

import life
import contracts
import facilities
import treasury
import land
import mastery
import voting
import workplaces
import climate
from production import CODE, describe, unallocated

# No markup, links, mentions or multiline titles in public commands.
WORD = r"[А-Яа-яЁёA-Za-z0-9-]+"
TITLE = rf"[А-Яа-яЁёA-Za-z]{WORD}(?: {WORD}){{0,3}}"
PROPOSAL = (rf"propose {CODE} {land.PLOT_CODE}(?: {TITLE})?"
            rf"|design {land.PLOT_CODE} (?:port(?: {TITLE})?|"
            rf"make {CODE} {facilities.INPUTS} {facilities.OUTPUTS} {TITLE})")
COMMANDS = rf"(?:fund )?(?:{PROPOSAL})|build {land.PLOT_CODE}"
FEE = 6
IDLE_LIMIT = 12
WORK = 3


def design(role, name, specialty=None):
    """Provide a usable workshop for any profession, including resident-created ones."""
    label, art, equipment = {
        "fisher": ("Рыбный порт", "harbor", {"wood": 4, "energy": 2}),
        "engineer": ("ИТ-парк", "tech", {"metal": 1, "chips": 2, "energy": 2}),
        "chipmaker": ("Завод микрочипов", "fab", {"metal": 3, "tools": 2, "energy": 2}),
        "farmer": ("Тепличный комплекс", "garden", {"wood": 2, "energy": 2}),
        "teacher": ("Учебный центр", "library", {"wood": 3, "energy": 1}),
    }.get(role, (f"Мастерская «{name}»", "workshop", {"wood": 2, "energy": 2}))
    if role in workplaces.PROFILES:
        label, art, _ = workplaces.PROFILES[role]
    if specialty:
        label, art, equipment = {
            "scientist": ("Университет", "university", {"wood": 4, "energy": 2}),
            "researcher": ("Лаборатория", "lab", {"wood": 2, "energy": 3}),
            "inventor": ("Исследовательский центр", "institute", {"metal": 1, "energy": 3}),
            "producer": ("Телецентр", "television", {"metal": 2, "chips": 1, "energy": 2}),
            "luthier": ("Мастерская инструментов", "instruments", {"wood": 3, "tools": 1, "energy": 1}),
            "soundproducer": ("Студия звукозаписи", "studio", {"metal": 1, "chips": 1, "energy": 2}),
        }[specialty]
    return dict(name=label, template=art, coastal=role == "fisher", stages=[
        dict(name="Фундамент", cost={"wood": 3, "energy": 1}),
        dict(name="Каркас", cost={"wood": 2, "energy": 2}),
        dict(name="Оснащение", cost=equipment),
    ])


def configure(s):
    s.setdefault("initiatives", {})
    roles = {**s.get("science", {}).get("roles", {}), **s.get("media", {}).get("roles", {})}
    plans = {k: design(k, v, roles.get(k)) for k, v in s["jobs"].items()}
    stoker = (s.get("builtins") or {}).get("stoker", "stoker")
    if stoker in plans:
        label, art, _ = workplaces.STOKER
        plans[stoker].update(name=label, template=art)
    for role, kind in roles.items():
        if role in plans and kind in ("soundproducer", "luthier"):
            rec = s["recipes"][role]
            plans[role]["service"] = dict(kind="make", inputs=rec["inputs"].copy(),
                                          outputs=rec["outputs"].copy(), pay=facilities.PAY)
    s["construction"] = dict(fee=FEE, idle=IDLE_LIMIT, work=WORK, voting=voting.RULES.copy(),
                             sites=land.project_sites(s), plans=plans, services=facilities.catalog(s, plans))


def contribution(p, snow=False):
    base = 3 if p["role"] == "builder" and p["staff"] else 1
    return max(0, base - int(snow and p["role"] == "builder" and p["staff"]))


def remaining(s, code, snow=None):
    project = s["initiatives"][code]
    if project.get("completed") or voting.pending(project):
        return 0
    snow = climate.obstructed(s) if snow is None else snow
    pending = sum(contribution(p, snow) + mastery.construction_bonus(p) for p in s["people"].values()
                  if p["action"].lower() == "build " + code.lower())
    return max(0, project["work"] - project["progress"] % project["work"] - pending)


def order(s, uid, p, cmd):
    rules = s.get("construction")
    if not rules or p["level"] < 2 or not p["role"]:
        return
    projects = s["initiatives"]
    funded = cmd.startswith("fund ")
    if funded and (not s.get("treasury") or p["local"] or not re.fullmatch(COMMANDS, cmd)):
        return
    verb, *params = cmd.removeprefix("fund ").split()
    if verb == "build":
        code = params[0].upper()
        if code in projects and remaining(s, code):
            return f"Заявка на стройку {code}"
        return

    if "voting" not in rules:
        return
    if verb == "design":
        proposal = facilities.design(rules, params)
        if not proposal:
            return
        role, address, plan, words = proposal
    else:
        role, address, *words = params
        plan = rules["plans"].get(role)
    code = address.upper()
    if funded:
        # Freeze the smaller bond in this ballot without changing the city rules.
        rules = dict(rules, fee=s["treasury"]["deposit"])
    if (not plan or code not in rules["sites"] or code in projects or p["coins"] < rules["fee"]
            or (plan["coastal"] and rules["sites"][code] != "coast")
            or any(b["author"] == uid and not b.get("completed") for b in projects.values())):
        return
    title = " ".join(words) if words else plan["name"]
    taken = {b["name"].casefold() for b in s["land"]["buildings"].values()}
    if not words and title.casefold() in taken:
        title += " " + code
    if (title.casefold() in taken or (words and (len(title) > 32 or not re.fullmatch(TITLE, title)))):
        return

    budget = len(plan["stages"]) * rules["work"]
    if funded and budget > s["treasury"]["available"]:
        return
    # Freeze the budget and terms so catalog additions cannot change a running job.
    projects[code] = dict(deepcopy(plan), name=title, role=role, author=uid, login=p["name"],
                          opened=s["turn"], last=s["turn"], progress=0, work=rules["work"],
                          idle=rules["idle"], contributors={}, stage_contributors={},
                          ballot=voting.schedule(s["turn"], rules))
    p["coins"] -= rules["fee"]
    if funded:
        projects[code]["funding"] = dict(budget=budget, paid=0)
        treasury.refresh(s)
    land.refresh(s)
    return f"Предложен проект «{title}» на {code}" + (f" · из казны до {budget} мон." if funded else "")


def resolve(s, crews, hungry, production, log, *, projection=None, snow_slow=False, evidence=None):
    """Existing city services have priority. Charge once, before the first work on a stage."""
    if not s.get("initiatives"):
        return {}
    report = {}
    stock = s["stock"]
    available = unallocated(stock, production)
    # Keep acceptance order across syncs, even if an older comment arrived late.
    rank = {uid: i for i, uid in enumerate(s["claimed"])}
    priority = (s.get("governance", {}).get("mayor") or {}).get("priority")

    def crew_order(pair):
        uid, worker = pair
        site = worker["action"].split()[1].upper()
        return site != priority, rank.get(uid, len(rank))

    for uid, p in sorted(crews, key=crew_order):
        wallet = p["coins"]
        code = p["action"].split()[1].upper()
        project = s["initiatives"][code]
        work = project["work"]
        index, partial = divmod(project["progress"], work)
        stage = project["stages"][index]
        bill = {} if partial else stage["cost"]
        cost, credit = contracts.split(s, code, bill)
        missing = {k: n - available[k] for k, n in cost.items() if available[k] < n}
        if projection:
            # A crew shares a single kit even when the entire stage is blocked.
            projection.charge(uid, {} if code in report else cost, missing, hungry)
        report.setdefault(code, dict(work=0, spent={}))
        if code == priority:
            report[code]["priority"] = True
        if hungry or missing:
            reason = "не хватило пайков" if hungry else "дефицит · " + describe(s, missing, "×")
            p["detail"] = f"Стройка {code} ждёт · {reason}"
            report[code]["blocked"] = reason
            if missing:
                report[code]["missing"] = missing
        else:
            for k, n in cost.items():
                stock[k] -= n
                available[k] -= n
            if credit:
                contracts.use(s, code, credit)
                report[code]["reserved"] = credit
            if bill:
                report[code]["spent"] = bill.copy()
            base_points = min(contribution(p, snow_slow), work - partial)
            room = work - partial - base_points
            bonus = min(mastery.bonus(p, "back", apply=True), room) if room else 0
            bonus += life.bonus(s, uid, "build", base_points, room=room - bonus)
            points = base_points + bonus
            p["coins"] += base_points
            project["progress"] += points
            project["last"] = s["turn"]
            if "funding" in project:
                report[code]["payroll"] = report[code].get("payroll", 0) + p["coins"] - wallet
            team = project["contributors"]
            team[uid] = team.get(uid, 0) + points
            if evidence is not None:
                evidence[uid] = dict(build={code: points})
            stage_team = project.setdefault("stage_contributors", {})
            if points:
                stage_team[uid] = stage_team.get(uid, 0) + points
                mastery.note(s, uid, "construction", points, active=True)
            report[code]["work"] += points
            p["detail"] = f'{code} · {stage["name"]} +{points}'
            if project["progress"] // work > index:
                for member in stage_team:
                    mastery.note(s, member, "stage_complete", 2, active=False)
                project["stage_contributors"] = {}
            if project["progress"] == work * len(project["stages"]):
                project["completed"] = s["turn"]
                report[code]["completed"] = True
                p["detail"] += f' · открыт объект «{project["name"]}», +1 место · {s["jobs"][project["role"]]}'
                for member in dict.fromkeys([project["author"], *project["contributors"]]):
                    mastery.note(s, member, "object_complete", 5, active=False,
                                 first=["object"] if member == uid else None)
        log(s, p["name"] + " · " + p["detail"], uid, "builder", code)

    for code, project in list(s["initiatives"].items()):
        if (not project.get("completed") and not voting.pending(project)
                and s["turn"] - project["last"] >= project["idle"]):
            del s["initiatives"][code]
            report.setdefault(code, {})["expired"] = True
            log(s, f'«{project["name"]}» · срок без работ истёк, участок {code} освобождён.', plot=code)
    return report


def board(s):
    rules = s["construction"]
    sites = [code + (" (берег)" if zone == "coast" else "") for code, zone in rules["sites"].items()
             if code not in s["initiatives"]]
    lines = ["", "## Инициативы жителей", "", "Свободные площадки · " + (", ".join(sites) or "нет"),
             f'Проект за {rules["fee"]} монет · `propose ПРОФЕССИЯ УЧАСТОК Название`. '
             'Помощь на стройке · `build УЧАСТОК`.', "",
             'Торговый порт на берегу · `design УЧАСТОК port`. '
             'Свой рецепт · `design УЧАСТОК make ПРОФЕССИЯ СЫРЬЁ ВЫПУСК Название`.', ""]
    for code, b in s["initiatives"].items():
        status = "готово · +1 место"
        if voting.pending(b):
            status = "на рассмотрении · строить пока нельзя"
        elif not b.get("completed"):
            i, partial = divmod(b["progress"], b["work"])
            stage = b["stages"][i]
            materials = "оплачено" if partial else describe(s, stage["cost"], "−")
            status = (f'{stage["name"]} {partial}/{b["work"]} · {materials} · '
                      f'свободно очков работы {remaining(s, code)} · срок до конца смены {b["last"] + b["idle"]}')
        lines.append(f'- {code} · {b["name"]} · {b["login"]} · {s["jobs"][b["role"]]} · {status}')
        lines += facilities.board(s, code, b)
    return lines
