"""Member-run services. Charters are prose. Only these finite operations change the world."""
from collections import Counter
import re

import future
import life
from land import PLOT_CODE

METRICS = dict(health="Здоровье", safety="Безопасность", education="Образование",
               ecology="Экология", trust="Доверие", quality="Качество жизни", tension="Напряжение")
AXIS = "(?:" + "|".join(METRICS) + ")"
ID = r"O-[1-9][0-9]{0,11}"
PERSON = r"[1-9][0-9]{0,19}"
LABEL = r"[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z0-9 «»-]{1,39}"
TEXT = r"[А-Яа-яЁёA-Za-z0-9 ,.!?«»()—–-]{2,120}"
COMMAND = re.compile(
    rf"found {AXIS} (?:open|diploma) [0-3] [0-2] (?:6|12|24) {LABEL} \| {TEXT}"
    rf"|(?:join|quit|dues|equip) {ID}|give {ID} [1-5]|seat {ID} {PLOT_CODE}"
    rf"|target {ID} (?:[1-9][0-9]|100)|elect {ID} {PERSON}|service {ID} {AXIS} (?:all|members) {LABEL}"
    rf"|serve {ID} [1-3] {PERSON}|aid {ID} {PERSON} [1-5]")
LIMIT = 24
DURATION = 12
INACTIVE = 42


def accepts(value):
    if not isinstance(value, str) or not COMMAND.fullmatch(value):
        return False
    if value.startswith("found "):
        name, charter = value.split(" ", 6)[6].split(" | ")
        return future.valid_text(name) and future.valid_text(charter)
    if value.startswith("service "):
        return bool(future.valid_text(value.split(" ", 4)[4]))
    return True


def sites(s):
    """A desk in a completed public building. No title transfer, new parcel or vacancy."""
    land = s["land"]
    return {b["plot"]: b["name"] for b in land["buildings"].values()
            if b.get("level", 1) and land["plots"][b["plot"]]["zone"] == "public"}


def service(data, group, slot):
    services = data["groups"].get(group, {}).get("services", [])
    return services[slot - 1] if 1 <= slot <= len(services) else None


def memberships(groups, uid):
    return sum(uid in g["members"] for g in groups.values())


def found(s, uid, value, receipt):
    _, axis, access, fee, wage, term, description = value.split(" ", 6)
    name, charter = description.split(" | ")
    data, turn = s["society"], s["turn"]
    groups = data["groups"]
    if len(groups) >= LIMIT or memberships(groups, uid) >= 3:
        return "Лимит организаций"
    if access == "diploma" and s["people"][uid]["level"] < 2:
        return "Нужен диплом"
    if any(g["name"].casefold() == name.casefold() or g["founder"] == uid for g in groups.values()):
        return "Занято название или уже есть организация основателя"
    key = f'O-{data["next_id"]}'
    data["next_id"] += 1
    groups[key] = dict(name=name, charter=charter, founder=uid, leader=uid, access=access,
                       fee=int(fee), wage=int(wage), term=int(term), ends=turn + int(term),
                       members={uid: turn + DURATION}, votes={}, opened=turn, last=turn,
                       services=[dict(metric=axis, audience="all", name=METRICS[axis], count=0)],
                       balance=0, income=0, costs=0, payroll=0, grants=0, equipment=0,
                       served=0, target=70 if axis != "tension" else 30)
    receipt.update(group=key, name=name)
    return None


def remove_member(g, uid):
    g["members"].pop(uid, None)
    if uid == g["leader"]:
        g["leader"] = None
    g["votes"] = {u: v for u, v in g["votes"].items() if uid not in (u, v)}


def deposit(s, g, uid, amount, budget, receipt):
    wallet = s["people"][uid]
    if amount > min(wallet["coins"], budget):
        return "Недостаточно свободных монет"
    wallet["coins"] -= amount
    g["balance"] += amount
    g["income"] += amount
    receipt["paid"] = amount
    return None


def management(s, g, verb, args, value, receipt):
    groups = s["society"]["groups"]
    if verb == "target":
        g["target"] = int(args[0])
        return None
    if verb == "service":
        axis, audience = args[:2]
        name = value.split(" ", 4)[4]
        if len(g["services"]) >= 3 or any(v["name"].casefold() == name.casefold() for v in g["services"]):
            return "Лимит услуг или занято название"
        g["services"].append(dict(name=name, metric=axis, audience=audience, count=0))
        return None
    if verb == "seat":
        plot = args[0].upper()
        if plot not in sites(s) or any(row.get("plot") == plot for row in groups.values()):
            return "Нужно свободное помещение в готовом общественном здании"
        cost = 2
    else:
        if not g.get("plot") or g["equipment"] >= 2:
            return "Нужно помещение или уже достигнут предел оснащения"
        cost = 3
    if g["balance"] < cost:
        return "Не хватает средств фонда"
    g["balance"] -= cost
    g["costs"] += cost
    receipt["cost"] = cost
    if verb == "seat":
        g["plot"] = plot
    else:
        g["equipment"] += 1
    return None


def needs_aid(profile):
    return profile["health"] < 80 or profile["fatigue"] >= 70


def recover(profile, axis, strength, response):
    """Apply one service, returning only the actual change after personal limits."""
    rest = strength if axis in ("health", "safety", "tension") else 0
    mood = strength if axis != "health" else 0
    health = strength if axis == "health" else 0
    if response:
        if axis == "health":
            rest, health = 0, 2 * strength
        elif axis == "education":
            mood = 2 * strength
        elif axis == "quality":
            rest, mood = 2 * strength, 0
    before = {k: profile[k] for k in ("health", "mood", "fatigue")}
    life.recover(profile, rest, mood, health)
    return {k: profile[k] - old for k, old in before.items() if old != profile[k]}


def deliver(s, g, uid, verb, args, receipt, shift, response=None):
    """One benefit per recipient across the island. No transfers to oneself or absent players."""
    who = args[1] if verb == "serve" else args[0]
    target = s["people"].get(who)
    profile = life.profile(s, who)
    if not target or not profile or who == uid or not target["action"] or who in shift.reached:
        return "Нужен другой активный получатель без услуги в этой смене"
    if verb == "aid":
        amount = int(args[1])
        if who not in g["members"] or not needs_aid(profile):
            return "Нет нуждающегося участника"
        if amount > g["balance"]:
            return "Не хватает средств фонда"
        g["balance"] -= amount
        g["grants"] += amount
        target["coins"] += amount
        receipt.update(recipient=who, aid=amount)
    else:
        index = int(args[0]) - 1
        if index >= len(g["services"]):
            return "Услуга не открыта"
        service = g["services"][index]
        if service["audience"] == "members" and who not in g["members"]:
            return "Услуга для участников"
        free = response == "free"
        cost, wage = (0, 0) if free else (1, g["wage"])
        if g["balance"] < cost + wage:
            return "Нужны расходные материалы и оплата труда"
        g["balance"] -= cost + wage
        g["payroll"] += wage
        g["costs"] += cost
        s["people"][uid]["coins"] += wage
        axis = service["metric"]
        strength = 1 if free else 2 + int(bool(g.get("plot"))) + g["equipment"]
        changes = recover(profile, axis, strength, response)
        if response:
            receipt.update(mode=response, changes=changes)
        shift.effects[axis] += strength
        service["count"] += 1
        g["served"] += 1
        receipt.update(recipient=who, cost=cost, wage=wage, metric=axis, effect=strength)
    shift.reached.add(who)
    return None


class Shift:
    def __init__(self):
        self.reached = set()
        self.effects = Counter()

    def apply(self, s, uid, value, budget, receipt, *, response=None):
        if value.startswith("found "):
            return found(s, uid, value, receipt)
        verb, key, *args = value.split()
        groups, turn = s["society"]["groups"], s["turn"]
        g = groups.get(key)
        receipt["group"] = key
        if not g or not g["members"] or turn <= g["opened"]:
            return "Организация недоступна"
        member = uid in g["members"]
        if verb == "give":
            return deposit(s, g, uid, int(args[0]), budget, receipt)
        if verb == "join":
            if member or memberships(groups, uid) >= 3:
                return "Проверьте членство и лимит"
            if g["access"] == "diploma" and s["people"][uid]["level"] < 2:
                return "Нужен диплом"
            if error := deposit(s, g, uid, g["fee"], budget, receipt):
                return error
            g["members"][uid] = turn + DURATION
            return None
        if not member:
            return "Нужно членство"
        if verb == "quit":
            remove_member(g, uid)
            return None
        if verb == "dues":
            if not g["fee"] or g["members"][uid] > turn:
                return "Взнос не требуется"
            if error := deposit(s, g, uid, g["fee"], budget, receipt):
                return error
            g["members"][uid] = turn + DURATION
            return None
        if verb == "elect":
            if (args[0] == uid or args[0] not in g["members"] or uid in g["votes"]
                    or turn <= g["ends"] - 3):
                return "Проверьте кандидата, голос и срок выборов"
            g["votes"][uid] = args[0]
            return None
        if g["fee"] and g["members"][uid] <= turn:
            return "Для работы нужно продлить взнос"
        if verb == "serve":
            return deliver(s, g, uid, verb, args, receipt, self, response)
        if uid != g["leader"]:
            return "Нужен руководитель"
        if verb == "aid":
            return deliver(s, g, uid, verb, args, receipt, self)
        return management(s, g, verb, args, value, receipt)


def finish(s, events):
    data, turn = s["society"], s["turn"]
    places = sites(s)
    for key, g in list(data["groups"].items()):
        if "plot" in g and g["plot"] not in places:
            del g["plot"]
        if not g["members"] or turn - g["last"] >= INACTIVE:
            # Wind-down is an explicit sink. No last-member jackpot or access to city taxes.
            data["retired"] += g["balance"]
            events.append(f'{key} · {g["name"]} закрыта, списано {g["balance"]} мон.')
            del data["groups"][key]
            continue
        if turn >= g["ends"]:
            tally = Counter(g["votes"].values()).most_common()
            if tally and (len(tally) == 1 or tally[0][1] > tally[1][1]):
                g["leader"] = tally[0][0]
            elif g["leader"] is None:
                g["leader"] = min(g["members"], key=int)
            g["ends"] = turn + g["term"]
            leader = s["people"][g["leader"]]["name"]
            events.append(f'{key} · руководитель {leader} до смены {g["ends"]} · голосов {len(g["votes"])}')
            g["votes"] = {}
