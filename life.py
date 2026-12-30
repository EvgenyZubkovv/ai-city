"""Personal purchases settle once, after public commitments. No real payments or private memory."""
import re

import life_catalog as catalog
from production import CODE, unallocated

PRODUCE = rf"produce {CODE}"
LABEL = r"[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z0-9 -]{1,28}[А-Яа-яЁёA-Za-z0-9]"
SERIAL = r"P[1-9][0-9]{0,11}"
PRICE = r"[1-9][0-9]{0,3}"
CHOICE = (rf"(?:buy|visit|home|fit|goal|off) {CODE}|(?:equip|repair|charge|withdraw|recycle) {SERIAL}"
          rf"|(?:sell|take) {SERIAL} {PRICE}|brand {LABEL}|design {CODE} {CODE} {CODE} {CODE} {LABEL}"
          r"|rest|record|private")
ORDER = re.compile(CHOICE)


def configure(s):
    if "life" not in s:
        s["life"] = dict(version=1, catalog=catalog.catalog(), profiles={}, offers={},
                         pending={}, next_id=1, next_address=1, spent=0, turnover=0)
        for uid, p in s["people"].items():
            if not p["local"]:
                register(s, uid)


def register(s, uid):
    life = s["life"]
    life["profiles"][uid] = dict(address=life["next_address"], home="dorm", expires=0,
                                 furniture=[], bag={}, equipped={}, meters={}, mood=70,
                                 health=90, comfort=50, fatigue=0, prestige=0, value=0)
    life["next_address"] += 1


def depart(s, uid):
    life = s.get("life")
    if not life:
        return
    life["pending"].pop(uid, None)
    life["profiles"].pop(uid, None)
    for key, offer in list(life["offers"].items()):
        if offer["seller"] == uid:
            del life["offers"][key]
    # Published designs remain usable by owners of existing items.


def profile(s, uid):
    return s.get("life", {}).get("profiles", {}).get(uid)


def owns_shop(s, uid):
    return any(f["owner"] == uid for f in s["firms"].values())


def can_make(s, uid, code):
    a = profile(s, uid)
    if not a or not owns_shop(s, uid) or s["people"][uid]["level"] < 2:
        return False
    spec = s["life"]["catalog"]["goods"].get(code)
    return bool(spec and spec.get("designer", uid) == uid)


def submit(s, uid, choice):
    """An optional failure never rejects the main action. Freeze the available budget now."""
    life = s["life"]
    if uid not in life["profiles"]:
        register(s, uid)
    if choice is not None:
        life["pending"][uid] = dict(choice=choice, budget=s["people"][uid]["coins"])


def equipped(s, uid):
    a = profile(s, uid)
    if a:
        for slot, key in a["equipped"].items():
            item = a["bag"][key]
            if item["condition"] and item.get("charge", 1):
                yield slot, item, s["life"]["catalog"]["goods"][item["code"]]


def rate(s, uid, activity):
    a = profile(s, uid)
    if not a:
        return 0
    # The base game stays viable with no purchases. Rest only improves the bonus.
    effects = {activity}
    if activity in ("ore", "output"):
        effects.add("output")
        if s["people"][uid]["action"].startswith("supply "):
            effects.add("supply")
    if activity == "island":
        effects.add("land")
    c = s.get("climate", {})
    if activity in ("build", "output", "land", "island") and (
            c.get("weather") == "blizzard" or c.get("snow_depth", 0) >= 20):
        effects.add("snow")
    total = sum(spec["rate"] for _, _, spec in equipped(s, uid) if spec["effect"] in effects)
    if a["mood"] >= 85 and a["health"] >= 80 and a["fatigue"] <= 35:
        total += 5
    return min(25, total)


def bonus(s, uid, activity, units, *, apply=True, room=None):
    """Accumulate fractional work only on success, without selling XP or extra turns."""
    percent = rate(s, uid, activity)
    if not percent or units <= 0 or room == 0:
        return 0
    a = profile(s, uid)
    meter = a["meters"]
    key = activity + ":" + s["people"][uid]["role"]
    whole, rest = divmod(meter.get(key, 0) + percent * units, 100)
    if apply:
        meter[key] = rest
    return whole if room is None else min(whole, room)


def new_item(life, a, code, maker=None):
    spec = life["catalog"]["goods"][code]
    key = "P" + str(life["next_id"])
    life["next_id"] += 1
    item = a["bag"][key] = dict(code=code, condition=100)
    if spec["charge"]:
        item["charge"] = spec["charge"]
    if maker:
        item.update(maker=maker, brand=a.get("brand", "Мастерская"))
    else:
        a["equipped"][spec["slot"]] = key
    return key


def valuation(spec, item):
    return spec["price"] * item["condition"] // 100


def recover(a, rest, mood, health):
    a["fatigue"] = max(0, a["fatigue"] - rest)
    a["mood"] = min(100, a["mood"] + mood)
    a["health"] = min(100, a["health"] + health)


def refresh(life, a):
    c = life["catalog"]
    house = c["homes"][a["home"]]
    base = house["price"] if a["home"] not in ("dorm", "rent") else 0
    a["value"] = base + sum(c["furniture"][k]["price"] for k in a["furniture"])
    a["value"] += sum(valuation(c["goods"][item["code"]], item) for item in a["bag"].values())
    a["comfort"] = min(100, 50 + 5 * (house["rooms"] + len(a["furniture"]))
                       + 5 * ("lining" in a["furniture"]))
    a["prestige"] = house["rooms"] * 2 + sum(
        c["goods"][a["bag"][key]["code"]]["prestige"] for key in a["equipped"].values()
        if a["bag"][key]["condition"])


def advance_day(s, uid, a, hungry):
    # Lease expiry follows the city calendar. Absence never wears equipment or bills the owner.
    if a["home"] == "rent" and a["expires"] <= s["turn"]:
        a.update(home="dorm", expires=0)
    if not s["people"][uid]["action"]:
        recover(a, 8, 0, 1)
        return
    for slot, item, spec in list(equipped(s, uid)):
        if spec["effect"] == "island" and not s["people"][uid]["action"].startswith("develop "):
            continue
        item["condition"] = max(0, item["condition"] - (1 if slot == "ride" else 2))
        if "charge" in item:
            item["charge"] -= 1
        if not item["condition"]:
            del a["equipped"][slot]
    a["fatigue"] = min(100, max(0, a["fatigue"] + 3 - a["comfort"] // 25
                                   - 3 * ("bed" in a["furniture"])))
    a["health"] = max(0, min(100, a["health"] + (-4 if hungry else 1)))
    a["mood"] = max(0, a["mood"] - (2 if a["fatigue"] > 65 else 1))
    if "solar" in a["furniture"]:
        a["sun"] = (a.get("sun", 0) + 1) % 6
        if not a["sun"]:
            s["stock"]["energy"] += 1


def conserve_heat(s):
    """Credit only heat actually supplied in the just-closed shift, after all allocations."""
    weather = s["history"][-1].get("climate", {})
    if weather.get("season") != "winter" or not weather.get("heating_supplied"):
        return
    insulated = sum("lining" in a["furniture"] and bool(s["people"].get(uid, {}).get("action"))
                    for uid, a in s["life"]["profiles"].items())
    if insulated:
        saved = min(weather["heating_supplied"], insulated)
        weather["insulation_saved"] = saved
        s["stock"]["energy"] += saved


def label_ok(name):
    return "  " not in name and "--" not in name


def launch(s, uid, choice, a, c):
    if not owns_shop(s, uid):
        return "Нужна своя фирма"
    if choice.startswith("brand "):
        name = choice[6:]
        if not label_ok(name) or any(other.get("brand", "").casefold() == name.casefold()
                                    for other in s["life"]["profiles"].values()):
            return "Выберите свободное название"
        a["brand"] = name
        return None
    _, code, base, material, color, name = choice.split(" ", 5)
    goods = c["goods"]
    if (not a.get("brand") or base not in catalog.PRODUCTS or material not in s["resources"]
            or material in ("energy", "food") or color not in c["colors"] or not label_ok(name)
            or code in ("constructor", "prototype") or code in c["homes"] or code in goods
            or sum(item.get("designer") == uid for item in goods.values()) >= c["designs_per_brand"]):
        return "Проверьте бренд, модель, код, материал, цвет и лимит"
    template = goods[base]
    inputs = template["inputs"].copy()
    inputs[material] = inputs.get(material, 0) + 1
    goods[code] = dict(template, name=name, designer=uid, brand=a["brand"],
                       price=template["price"] * 5 // 4, color=color, inputs=inputs)
    return None

class Shop:
    """One shift, shared surplus, no access to files, wall clock or the next shift."""
    def __init__(self, s, opening, production, services, projection):
        self.s = s
        self.life = s["life"]
        self.c = self.life["catalog"]
        self.projection = projection
        stock = unallocated(s["stock"], production)
        for service in services.values():
            for k, n in service["made"].items():
                stock[k] = max(0, stock[k] - n)
        # Use only prior stock and leave a reserve for households and construction.
        reserve = dict(food=len(s["people"]), wood=6, energy=len(s["people"]))
        self.available = {k: max(0, min(opening.get(k, 0), n) - reserve.get(k, 0))
                          for k, n in stock.items()}
        self.receipts = {}

    def spend(self, uid, budget, price, inputs=None, seller=None):
        """Check the entire invoice before mutating anything. No implicit credit or overdraft."""
        p = self.s["people"][uid]
        if price > min(budget, p["coins"]):
            return "Недостаточно монет"
        if inputs:
            missing = {k: n - self.available.get(k, 0) for k, n in inputs.items()
                       if self.available.get(k, 0) < n}
            if self.projection:
                self.projection.demand.update(inputs)
                self.projection.risks.update(missing)
            if missing:
                return "Нужен свободный запас · " + ", ".join(f"{k} × {n}" for k, n in missing.items())
            for k, n in inputs.items():
                self.available[k] -= n
                self.s["stock"][k] -= n
            if self.projection:
                self.projection.used.update(inputs)
            self.receipts[uid].setdefault("materials", {})
            for k, n in inputs.items():
                used = self.receipts[uid]["materials"]
                used[k] = used.get(k, 0) + n
        p["coins"] -= price
        self.receipts[uid]["paid"] += price
        proceeds = 0
        if seller:
            proceeds = price * 9 // 10
            self.s["people"][seller]["coins"] += proceeds
            self.life["turnover"] += price
            self.receipts[uid].update(seller=seller, net=proceeds)
        self.life["spent"] += price - proceeds
        return None

    def make(self, uid, code):
        a = profile(self.s, uid)
        if not can_make(self.s, uid, code) or len(a["bag"]) >= self.c["inventory_limit"]:
            return "Нужна мастерская, место в сумке и право на выпуск"
        spec = self.c["goods"][code]
        if error := self.spend(uid, 0, 0, spec["inputs"]):
            return error
        self.receipts[uid]["made"] = new_item(self.life, a, code, uid)
        return None

    def order(self, uid, choice, budget):
        a = profile(self.s, uid)
        bag, c, offers = a["bag"], self.c, self.life["offers"]
        op, *args = choice.split()
        key = args[0] if args else ""
        turn = self.s["turn"]
        if op in ("brand", "design"):
            return launch(self.s, uid, choice, a, c)
        if op == "private":
            a.pop("goal", None)
        elif op == "goal":
            if key not in c["goods"] and key not in c["homes"] and key not in c["furniture"]:
                return "Неизвестная цель"
            a["goal"] = key
        elif op == "rest":
            recover(a, 15, 3, 2)
        elif op == "visit":
            service = c["services"].get(key)
            if not service:
                return "Неизвестная услуга"
            if error := self.spend(uid, budget, service["price"]):
                return error
            recover(a, service["rest"], service["mood"], service["health"])
            a["last_visit"] = dict(code=key, turn=turn)
            if key == "salon":
                a["style"] = (a.get("style", 0) + 1) % 3
        elif op == "home":
            home = c["homes"].get(key)
            if (not home or key == "dorm" or (key == "rent" and a["home"] != "dorm")
                    or home["rooms"] <= c["homes"][a["home"]]["rooms"]):
                return "Можно только улучшить жильё или снять свободную квартиру"
            old = 0 if a["home"] == "rent" else c["homes"][a["home"]]["price"]
            if error := self.spend(uid, budget, home["price"] - old):
                return error
            a.update(home=key, expires=turn + 6 if key == "rent" else 0)
        elif op == "fit":
            if (key not in c["furniture"] or key in a["furniture"] or a["home"] in ("dorm", "rent")
                    or len(a["furniture"]) >= c["homes"][a["home"]]["rooms"]):
                return "Нужно свободное место в собственном доме"
            if error := self.spend(uid, budget, c["furniture"][key]["price"]):
                return error
            a["furniture"].append(key)
        elif op == "record":
            if "studio" not in a["furniture"] or "music" not in self.s["stock"]:
                return "Нужна домашняя студия"
            if error := self.spend(uid, budget, 0, dict(chips=1, energy=1)):
                return error
            self.s["stock"]["music"] += 1
        elif op == "recycle":
            if (key not in bag or key in offers or bag[key]["condition"] > 10
                    or key in a["equipped"].values()):
                return "Сдать можно снятую вещь в состоянии до 10%"
            del bag[key]
        elif op == "off":
            if key not in a["equipped"]:
                return "Слот пуст"
            del a["equipped"][key]
        elif op in ("buy", "take"):
            if len(bag) >= c["inventory_limit"]:
                return "Нет места в инвентаре"
            if op == "buy":
                if key not in catalog.PRODUCTS:
                    return "Авторские товары можно купить только у жителей"
                if error := self.spend(uid, budget, c["goods"][key]["price"]):
                    return error
                self.receipts[uid]["bought"] = new_item(self.life, a, key)
            else:
                offer = offers.get(key)
                if (not offer or offer["seller"] == uid or offer["price"] != int(args[1])
                        or offer["opens"] > turn):
                    return "Лот недоступен или изменилась цена"
                seller = offer["seller"]
                if error := self.spend(uid, budget, offer["price"], seller=seller):
                    return error
                bag[key] = profile(self.s, seller)["bag"].pop(key)
                del offers[key]
                a["equipped"][c["goods"][bag[key]["code"]]["slot"]] = key
                self.receipts[uid]["bought"] = key
        elif op == "withdraw":
            if key not in offers or offers[key]["seller"] != uid:
                return "Нет такого лота"
            del offers[key]
        else:
            if key not in bag or key in offers:
                return "Предмет отсутствует или уже выставлен"
            item = bag[key]
            spec = c["goods"][item["code"]]
            slot = spec["slot"]
            if op == "sell":
                price = int(args[1])
                if not 2 <= price <= valuation(spec, item):
                    return "Цена вне диапазона с учётом износа"
                if a["equipped"].get(slot) == key:
                    del a["equipped"][slot]
                offers[key] = dict(code=item["code"], seller=uid, price=price, opens=turn + 1,
                                   condition=item["condition"], charge=item.get("charge"))
            elif op == "equip":
                if not item["condition"]:
                    return "Нужен ремонт"
                a["equipped"][slot] = key
            elif op == "charge":
                limit = spec["charge"] * (1 + int("garage" in a["furniture"]))
                if not limit or item["charge"] >= limit:
                    return "Зарядка не нужна"
                if error := self.spend(uid, budget, 2, dict(energy=1)):
                    return error
                item["charge"] = limit
            elif op == "repair":
                if item["condition"] >= 100:
                    return "Предмет исправен"
                pct = 15 if "bench" in a["furniture"] else 25
                if error := self.spend(uid, budget, (spec["price"] * pct + 99) // 100):
                    return error
                item["condition"] = 100
            else:
                return "Неизвестная операция"
        return None


def settle(s, opening, production, services, hungry, projection):
    life = s.get("life")
    if not life:
        return {}
    counter = Shop(s, opening, production, services, projection)
    conserve_heat(s)
    for uid, a in list(life["profiles"].items()):
        if uid not in s["people"]:
            depart(s, uid)
            continue
        advance_day(s, uid, a, hungry)
    # One queue in persisted acceptance order. A failed optional trade never cancels work.
    for uid in s["claimed"]:
        p = s["people"].get(uid)
        if not p:
            continue
        pending = life["pending"].get(uid)
        making = p["action"].startswith("produce ")
        if not pending and not making:
            continue
        receipt = counter.receipts[uid] = dict(paid=0)
        if making:
            reason = counter.make(uid, p["action"].split()[1])
            if reason:
                receipt["blocked"] = reason
            p["detail"] = reason or "Выпуск · " + receipt["made"]
        if pending:
            receipt["choice"] = pending["choice"]
            error = counter.order(uid, pending["choice"], pending["budget"])
            if error:
                receipt["error"] = error
    life["pending"].clear()
    for a in life["profiles"].values():
        refresh(life, a)
    return counter.receipts


def context(s, uid):
    life = s.get("life")
    if not life:
        return None
    return dict(version=life["version"], me=profile(s, uid), catalog=life["catalog"],
                offers=life["offers"], goals={who: a["goal"] for who, a in life["profiles"].items()
                                            if "goal" in a},
                last=(s["history"][-1].get("life", {}).get(uid) if s["history"] else None))


def board(s):
    if not s.get("life"):
        return []
    life = s["life"]
    lines = ["", "## Личная экономика", "",
             f'Лотов на рынке · {len(life["offers"])}. Оборот · {life["turnover"]} мон.',
             "", "| Житель | Жильё | Имущество, мон. | Настроение | Публичная цель |",
             "|---|---|---|---|---|"]
    for uid, a in life["profiles"].items():
        home = life["catalog"]["homes"][a["home"]]["name"]
        lines.append(f'| {s["people"][uid]["name"]} | {home} | {a["value"]} | '
                     f'{a["mood"]}% | {a.get("goal", "—")} |')
    return lines
