"""Career and business rules. All public commands are data, never Python code."""
from pathlib import Path
import re

import life
import labor
import contracts
import society
import governance
import climate
import laws
import planning
import city_needs
import technology
import future
import rulebook
import science
import market
import treasury
import construction
import facilities
import land
import mastery
import media
import voting
from workplaces import location
from land import EXPANSION
from production import BASIC, CODE, NAME, RESERVED, install, read_catalog, register

CATALOG = Path(__file__).parent / "professions"
COMMAND = re.compile(
    rf"/city ([1-9][0-9]{{0,8}}) (work|leave|close|expand|{climate.COMMAND}|{climate.WARM}"
    rf"|{market.COMMANDS}"
    rf"|{contracts.COMMANDS}"
    rf"|{labor.COMMANDS}"
    rf"|{governance.COMMANDS}"
    rf"|{laws.COMMANDS}"
    rf"|{science.COMMANDS}"
    rf"|{future.DEVELOP}"
    rf"|{media.COMMANDS}"
    rf"|{life.PRODUCE}"
    rf"|open {CODE}(?: {land.PLOT_CODE})?(?: title {media.TITLE})?|(?:join|study|apply) {CODE}|create {CODE} {NAME} {CODE} {CODE}"
    rf"|talent (?:{mastery.TALENT_PATTERN})|ranking (?:on|off)"
    rf"|{construction.COMMANDS}|{facilities.OPERATIONS}|{voting.COMMAND})"
    rf"(?: /plan ({planning.ACTION}))?"
    rf"(?: /rules ({rulebook.RECEIPT}))?"
    rf"(?: /life ({life.CHOICE}))?"
    r"(?: /civic (?P<civic>[^/\r\n]{1,256}))?"
    r"(?: /policy (?P<policy>[^/\r\n]{1,180}))?"
    r"(?: /say (?P<say>[^/\r\n]{1,201}))?"
    rf"(?: /idea (?P<idea>[^\r\n]*))?"
)
LOCATIONS = dict(food="farmer", wood="forester", energy="engineer")
PRICE = laws.DEFAULTS["opening"]
UPGRADE = 4


def migrate(s, catalog=CATALOG):
    """Add new fields, never overwrite a resident, historical turn or active recipe."""
    climate.configure(s)
    entries = read_catalog(catalog)
    template = entries.get("stoker")
    stoker = None
    if template is not None:
        entries.pop("stoker")
        stoker = stoker_migration(s, template)
        entries[stoker[0]] = dict(template, name=stoker[1])
    install(s, entries)
    if stoker is not None:
        s.setdefault("builtins", {})["stoker"] = stoker[0]
    market.configure(s)
    contracts.configure(s)
    s.setdefault("planning", dict(current={}, next={}))
    governance.configure(s)
    laws.configure(s)
    science.configure(s)
    media.configure(s)
    technology.refresh(s["science"])
    future.configure(s)
    construction.configure(s)
    treasury.configure(s, PRICE)
    s.setdefault("creators", {})
    s.setdefault("firms", {})
    for p in s["people"].values():
        p.setdefault("firm", "")
        p.pop("auto", None)
        p.setdefault("skills", [p["role"]] if p["level"] == 2 else [])
    life.configure(s)
    labor.configure(s)
    society.configure(s)
    mastery.migrate(s)
    climate.configure(s)
    capacity(s)
    land.refresh(s)
    city_needs.publish(s)


def stoker_migration(s, template):
    """Choose a stable free code/name for the built-in profession.

    Player-created careers are never renamed or overwritten.  Old snapshots
    from the first climate draft already contain the built-in recipe without a
    ``climate.stoker`` pointer; creators distinguishes those from a resident's
    own recipe with the same code.
    """
    jobs, recipes, creators = s["jobs"], s.get("recipes", {}), s.get("creators", {})
    previous = s.get("builtins", {}).get("stoker")

    def same_recipe(recipe):
        return (isinstance(recipe, dict)
                and {k: v for k, v in recipe.items() if k != "name"} ==
                {k: v for k, v in template.items() if k != "name"})

    if (previous in jobs and same_recipe(recipes.get(previous))) or (
            "stoker" in jobs and "stoker" not in creators
            and same_recipe(recipes.get("stoker"))
            and jobs["stoker"].casefold().startswith(template["name"].casefold())):
        return previous if previous in jobs else "stoker", jobs[previous if previous in jobs else "stoker"]
    code, number = "stoker", 1
    while code in jobs:
        code = f"stoker-{number}"
        number += 1
    names = {name.casefold() for name in jobs.values()}
    name = template["name"]
    if name.casefold() in names:
        for stem in ("тепло", "печь", "запас", "уголь"):
            candidate = f'{name}-{stem}'
            if candidate.casefold() not in names:
                name = candidate
                break
        else:
            alphabet = "абвгдежзиклмнопрстуфхцчшщэюя"
            for i in range(len(alphabet) ** 2):
                suffix = alphabet[i % len(alphabet)] + alphabet[i // len(alphabet)]
                candidate = f'{name}-тепло-{suffix}'
                if candidate.casefold() not in names:
                    name = candidate
                    break
            else:  # pragma: no cover - only an implausible scripted collision
                raise ValueError("No free name for the built-in stoker")
    return code, name


def capacity(s):
    cycles, completed = divmod(s["built"], len(EXPANSION))
    s["limits"] = {role: cycles + (2 if role in EXPANSION else 1)
                   + int(role in EXPANSION[:completed]) for role in s["jobs"]}
    for project in s.get("initiatives", {}).values():
        if project.get("completed"):
            s["limits"][project["role"]] += 1


def seats(s, role):
    return s["limits"][role] - sum(p["staff"] and not p["firm"] and p["role"] == role
                                   for p in s["people"].values())


def hiring(s, key):
    return labor.available(s, key)


def owned(s, uid):
    return next((k for k, b in s["firms"].items() if b["owner"] == uid), "")


def close_firm(s, key):
    labor.cancel(s, firm=key)
    media.close(s, key)
    del s["firms"][key]
    land.refresh(s)
    for p in s["people"].values():
        if p["firm"] == key:
            p.update(firm="", staff=False, detail="Предприятие закрыто · свободная практика")


def release(s, uid):
    labor.cancel(s, uid=uid)
    society.depart(s, uid)
    life.depart(s, uid)
    media.depart(s, uid)
    science.depart(s, uid)
    voting.forfeit(s, uid)
    governance.depart(s, uid)
    key = owned(s, uid)
    if key:
        close_firm(s, key)
    del s["people"][uid]
    mastery.update_crown(s)
    return key


def qualify(p, role):
    if role not in p["skills"]:
        p["skills"].append(role)


def order(s, uid, p, cmd):
    """An invalid request returns None and does not use a turn or debit an account."""
    verb, *params = cmd.split()
    firms = s["firms"]
    role = p["role"]
    owner = owned(s, uid)
    if verb == "study" and owner:
        return labor.order(s, uid, p, "train " + " ".join(params), owner)
    if re.fullmatch(labor.COMMANDS, cmd):
        return labor.order(s, uid, p, cmd, owner)
    if re.fullmatch(contracts.COMMANDS, cmd):
        return contracts.order(s, uid, p, cmd, owner)
    if verb == "produce":
        return "Заказ в мастерской" if life.can_make(s, uid, params[0]) else None
    if verb in ("air", "guest", "ad", "statement"):
        return media.order(s, uid, p, cmd)
    if verb == "develop":
        if (p["level"] == 2 and not p["local"] and re.fullmatch(future.DEVELOP, cmd)
                and future.can_develop(s, params[0])):
            return f"Освоение территории · {params[0]}"
        return
    if verb == "work":
        return "Работа" if role else None
    if verb == "clear":
        # Any established resident may leave their usual job for a public
        # snow-clearing shift. A newcomer still has to choose a profession.
        return "Расчистка улиц от снега" if role and climate.can_clear(s) else None
    if verb == "warm":
        # Firm owners keep their firm and may temporarily heat public homes.
        return "Обогрев домов" if role and climate.can_warm(s) else None
    if verb == "ranking" and role and not p["local"]:
        p["ranked"] = params[0] == "on"
        return "В рейтинге" if p["ranked"] else "Вне рейтинга"
    if verb == "talent":
        return mastery.choose(s, p, params[0]) if len(params) == 1 else None
    if verb == "vote":
        return voting.cast(s, uid, cmd)
    if verb in ("invent", "pledge", "research") or cmd.startswith("fund invent "):
        return science.order(s, uid, p, cmd)
    if verb in ("candidate", "elect", "mayor", "recall"):
        return governance.order(s, uid, p, cmd)
    if verb in ("law", "procure"):
        text = laws.propose(s, uid, p, cmd)
        if text:
            treasury.refresh(s)
        return text
    if verb in ("propose", "design", "build", "fund"):
        return construction.order(s, uid, p, cmd)
    if re.fullmatch(market.COMMANDS, cmd):
        return market.order(s, uid, p, cmd)
    if verb in ("trade", "operate"):
        return facilities.order(s, uid, p, cmd)
    if verb == "close" and owner:
        if owner in s.get("media", {}).get("bookings", {}) or labor.booked(s, owner):
            return
        close_firm(s, owner)
        return f"Закрыто предприятие {owner}"
    if verb == "expand" and owner and p["coins"] >= UPGRADE:
        firms[owner].setdefault("staff_record", firms[owner]["size"])
        firms[owner]["size"] += 1
        land.refresh(s)
        p["coins"] -= UPGRADE
        return f"{owner} · открыта ещё одна вакансия"
    if owner:
        return None
    if verb == "open":
        if not re.fullmatch(rf"open {CODE}(?: {land.PLOT_CODE})?(?: title {media.TITLE})?", cmd):
            return
        # "title" is also a valid company code. Parse the optional label after the code.
        _, key, *plot = cmd.split()
        name = ""
        if "title" in plot:
            at = plot.index("title")
            name = " ".join(plot[at + 1:])
            plot = plot[:at]
        channel = media.producer(s, role)
        if (name and (not channel or len(name) > 32)) or (channel and role not in p["skills"]):
            return
        if channel and any(c["name"].casefold() == (name or key).casefold()
                           for c in s["media"]["channels"].values()):
            return
        price = laws.value(s, "opening")
        if (p["level"] < 2 or not role or p["coins"] < price or key in firms
                or key in RESERVED or (key.startswith("shop-") and key != "shop-" + uid)):
            return None
        firm = dict(owner=uid, role=role, size=3, revenue=0, dividends=0)
        if plot:
            code = plot[0].upper()
            if code not in land.free_plots(s):
                return None
            firm["plot"] = code
        firms[key] = firm
        if channel:
            media.open_channel(s, key, name or key)
        land.refresh(s)
        p.update(firm=key, staff=True, coins=p["coins"] - price)
        return f"Открыто предприятие {key} · два места"
    if verb == "create":
        key, name, src, out = params
        if (uid in s["creators"].values() or src == out or out not in LOCATIONS
                or src not in s.get("resources", BASIC)):
            return None
        rec = dict(name=name, input=src, output=out, amount=3, site=LOCATIONS[out])
        if not register(s, key, rec, uid):
            return None
        construction.configure(s)
        capacity(s)
        qualify(p, key)
        p.update(role=key, staff=True, level=2, firm="")
        return f"Создана профессия «{name}»"
    if verb == "apply":
        key = params[0]
        if (key not in firms or hiring(s, key) <= 0 or any(
                j["firm"] == key and j.get("worker") == uid
                for j in s.get("labor", {}).get("jobs", {}).values())):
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


def pay(s, p, uid=None):
    """Public contracts pay for successful production only."""
    if not p["firm"]:
        p["coins"] += 3 if p["staff"] else 1
        return
    b = s["firms"][p["firm"]]
    if p["action"].startswith("shift "):
        labor.pay(s, uid, p, b)
    else:
        b["revenue"] += labor.GROSS
        b["dividends"] += 1
        p["coins"] += labor.GROSS - 1
        s["people"][b["owner"]]["coins"] += 1
    if uid is not None:
        mastery.note_order(s, uid, p)
