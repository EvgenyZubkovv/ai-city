"""Voluntary, prepaid deliveries. Only new output moves into a destination's store."""
from collections import Counter

import facilities
import labor
from land import PLOT_CODE
import market
from production import CODE, flows
from voting import pending

ID = r"D-[1-9][0-9]{0,8}"
AS = rf"(?: as {CODE})?"
TO = rf"(?: to (?:[1-9][0-9]{{0,19}}|{CODE}))?"
LOT = rf"{CODE} (?:[1-9]|1[0-2]) [1-9]"
PLAN = rf"deliver {ID}"
COMMANDS = (rf"commission {PLOT_CODE} {LOT} (?:6|12){TO}{AS}|suborder {ID} {LOT}{TO}{AS}"
            rf"|sign {ID} (?:{CODE}|{facilities.OPERATIONS}){AS}"
            rf"|{PLAN}|(?:withdraw|dispute|settle) {ID}")
ADMIN = ("commission ", "suborder ", "sign ", "withdraw ", "dispute ", "settle ")
LIMIT, WAIT, DEPTH, COOLDOWN = 48, 3, 2, 3


def configure(s):
    s.setdefault("contracts", dict(version=1, next_id=1, orders={}, stores={}, archive=[], reputation={}))


def requirements(site):
    """Only uncharged stages. The first contribution pays for the entire stage."""
    cost = Counter()
    if site and not site.get("completed"):
        index, partial = divmod(site["progress"], site["work"])
        for stage in site["stages"][index + bool(partial):]:
            cost.update(stage["cost"])
    return cost


def demand(s, dest):
    if not dest.startswith("D-"):
        return requirements(s["initiatives"].get(dest))
    parent = s["contracts"]["orders"].get(dest)
    if not parent or "inputs" not in parent:
        return {}
    batches = (parent["remaining"] + parent["batch"] - 1) // parent["batch"]
    return {k: n * batches for k, n in parent["inputs"].items()}


def split(s, dest, cost):
    """Return free-stock cost and private credit. No changes until the whole batch succeeds."""
    held = s.get("contracts", {}).get("stores", {}).get(dest, {})
    credit = {k: min(n, held[k]) for k, n in cost.items() if k in held}
    return {k: n - credit.get(k, 0) for k, n in cost.items() if n > credit.get(k, 0)}, credit


def use(s, dest, credit, *, released=False):
    if credit:
        data = s["contracts"]
        store = data["stores"][dest]
        for k, n in credit.items():
            store[k] -= n
            if not store[k]:
                del store[k]
        if not store:
            del data["stores"][dest]
        if not released:
            data.setdefault("used", {})[dest] = credit


def publish(s, uid, firm, verb, args):
    data, turn = s["contracts"], s["turn"]
    orders = data["orders"]
    dest, key, units, price, *tail = args
    dest, units, price = dest.upper(), int(units), int(price)
    buyer, amount = s["people"][uid], units * price
    if (key in ("food", "energy") or amount > buyer["coins"] or len(orders) >= LIMIT
            or sum(o["buyer"] == uid for o in orders.values()) >= 2):
        return
    if verb == "commission":
        site = s["initiatives"].get(dest)
        if not site or pending(site):
            return
        closes, site_code, path = turn + int(tail.pop(0)), dest, []
    else:
        parent = orders.get(dest)
        if (not parent or parent.get("supplier") != uid or parent.get("ending")
                or len(parent["path"]) >= DEPTH or key in parent["path"] or key == parent["resource"]):
            return
        closes, site_code = parent["closes"] - 1, parent["site"]
        path = parent["path"] + [parent["resource"]]
    held = data["stores"].get(dest, {}).get(key, 0)
    if (closes < turn + 2 or units + held > demand(s, dest).get(key, 0)
            or any(o["dest"] == dest and o["resource"] == key for o in orders.values())):
        return
    target = {}
    if tail:
        who = tail[1]
        if not who.isdigit():
            target["target_firm"] = who
            who = s["firms"].get(who, {}).get("owner")
        if who == uid or who not in s["people"] or s["people"][who]["local"]:
            return
        target["target"] = who
    code = f'D-{data["next_id"]}'
    data["next_id"] += 1
    buyer["coins"] -= amount
    orders[code] = dict(id=code, buyer=uid, buyer_firm=firm, dest=dest, site=site_code, path=path,
                        resource=key, price=price, quantity=units, remaining=units, escrow=amount,
                        posted=turn, accept_by=min(turn + WAIT, closes - 1), closes=closes, **target)
    return f"{code} → {dest} · {key} × {units} · в резерве {amount} мон."


def route(s, source, key):
    """Lock a real recipe or facility at signing. Trading cannot reserve export goods."""
    if " " not in source:
        if not market.produces(s, source, key):
            return
        if source in s["recipes"]:
            inputs, outputs = flows(s["recipes"][source])
            return dict(inputs=inputs.copy(), batch=max(1, outputs[key] // 2))
        return {}
    verb, plot, *goods = source.split()
    site = s["initiatives"].get(plot.upper(), {})
    service = site.get("service", {})
    if not site.get("completed"):
        return
    if verb == "operate" and service.get("kind") == "make" and key in service["outputs"]:
        return dict(inputs=service["inputs"].copy(), batch=service["outputs"][key])
    if (verb == "trade" and service.get("kind") == "trade" and goods[0] in service["exports"]
            and goods[0] != goods[1] == key and key in service["imports"]):
        return {}


def sign(s, item, uid, firm, source):
    turn, data = s["turn"], s["contracts"]
    if (uid == item["buyer"] or "supplier" in item or uid != item.get("target", uid)
            or firm != item.get("target_firm", firm) or not item["posted"] < turn <= item["accept_by"]
            or any(o.get("supplier") == uid for o in data["orders"].values())
            or data["reputation"].get(uid, {}).get("pause_until", 0) >= turn):
        return
    recipe = route(s, source, item["resource"])
    if recipe is None:
        return
    item.update(supplier=uid, supplier_firm=firm, source=source, signed=turn, **recipe)
    return f'{item["id"]} · принят до смены {item["closes"]} · {source}'


def book(s, uid, p, item):
    if item.get("supplier") != uid or not item["signed"] < s["turn"] <= item["closes"]:
        return
    source, code = item["source"], item["id"]
    booking = {}
    if " " in source:
        if not facilities.order(s, uid, p, source, required_output=item["resource"]):
            return
        plot = booking["plot"] = source.split()[1].upper()
        job = s["initiatives"][plot]["booking"]
        job["inputs"], booking["credit"] = split(s, code, job["inputs"])
    elif source != p["role"] and not labor.order(s, uid, p, "practice " + source, ""):
        return
    item["booking"] = booking
    return f'{code} · поставка {item["resource"]} → {item["dest"]}'


def order(s, uid, p, cmd, owner):
    if p["local"] or not p["role"] or "contracts" not in s:
        return
    verb, *args = cmd.split()
    firm = ""
    if len(args) > 2 and args[-2] == "as":
        firm = args[-1]
        args = args[:-2]
    if (firm and firm != owner) or (p["level"] < 2 and verb not in ("withdraw", "dispute", "settle")):
        return
    if verb in ("commission", "suborder"):
        return publish(s, uid, firm, verb, args)
    item = s["contracts"]["orders"].get(args[0])
    if not item or item.get("ending"):
        return
    if verb == "sign":
        return sign(s, item, uid, firm, " ".join(args[1:]))
    if verb == "deliver":
        return book(s, uid, p, item)
    if uid not in (item["buyer"], item.get("supplier")) or "booking" in item:
        return
    dispute = item.get("dispute")
    if verb == "withdraw":
        if uid == item["buyer"] and "supplier" in item:
            return
        item["ending"] = "default" if "supplier" in item else "withdrawn"
        return f'{item["id"]} · отказ от договора'
    if verb == "dispute" and "supplier" in item and not dispute:
        item["dispute"] = dict(by=uid, turn=s["turn"])
        return f'{item["id"]} · предложено расторжение по согласию'
    if verb == "settle" and dispute and dispute["by"] != uid and dispute["turn"] < s["turn"]:
        item["ending"] = "mutual"
        return f'{item["id"]} · согласие на расторжение'


def assignment(s, p):
    if p["action"].startswith("deliver "):
        return s["contracts"]["orders"][p["action"].split()[1]]


def divert(s, item, made, stats=None):
    """Isolate a booked lot before anyone can spend it. Credit it only after this shift."""
    key = item["resource"]
    n = min(item["remaining"], made.get(key, 0))
    if n:
        s["stock"][key] -= n
        item["booking"]["units"] = n
        if stats is not None:
            reserved = stats.setdefault("reserved", {})
            reserved[key] = reserved.get(key, 0) + n


def receive(s, item, services, log):
    booking = item["booking"]
    uid, code, dest, key = item["supplier"], item["id"], item["dest"], item["resource"]
    if "plot" in booking:
        result = services[booking["plot"]]
        if result["uid"] != uid:
            raise ValueError("Contract and facility bookings disagree")
        # New service output stays unavailable to all other consumers through life.settle.
        divert(s, item, result["made"])
        if result["made"] and booking["credit"]:
            use(s, code, booking["credit"])
            result.update(reserved=booking["credit"], used=item["inputs"].copy())
    del item["booking"]
    n = booking.get("units", 0)
    paid = n * item["price"]
    worker = s["people"][uid]
    if n:
        store = s["contracts"]["stores"].setdefault(dest, {})
        store[key] = store.get(key, 0) + n
        item["remaining"] -= n
        item["escrow"] -= paid
        worker["coins"] += paid
    text = f'{code} → {dest} · {key} × {n} · +{paid} мон.' if n else f"{code} · простой без оплаты"
    worker["detail"] += " · " + text
    log(s, text, uid, "builder", item["site"])
    return dict(id=code, dest=dest, resource=key, supplier=uid, amount=n, paid=paid)


def outcome(s, item, blocked):
    if not item["remaining"]:
        return "filled"
    if item.get("ending"):
        return item["ending"]
    if item["buyer"] not in s["people"]:
        return "departed"
    if "supplier" in item and item["supplier"] not in s["people"]:
        return "default"
    for role in ("buyer", "supplier", "target"):
        firm = item.get(role + "_firm")
        if firm and s["firms"].get(firm, {}).get("owner") != item[role]:
            return "default" if role == "supplier" else "closed"
    if item.get("target", item["buyer"]) not in s["people"]:
        return "closed"
    dest, key = item["dest"], item["resource"]
    held = s["contracts"]["stores"].get(dest, {}).get(key, 0)
    if held + item["remaining"] > demand(s, dest).get(key, 0):
        return "surplus"
    if "supplier" not in item and s["turn"] >= item["accept_by"]:
        return "unclaimed"
    if s["turn"] >= item["closes"]:
        return "blocked" if blocked else "default"


def resolve(s, services, log):
    """Honor all accepted deliveries first. Unwind parents before children, even after JSON sorting."""
    data = s.get("contracts")
    if not data or not (data["orders"] or data["stores"] or data.get("used")):
        return {}
    events, drops, ended = {}, {}, {}
    orders = data["orders"]
    for code, item in orders.items():
        if "booking" in item:
            events[code] = receive(s, item, services, log)
    for code in sorted(orders, key=lambda k: int(k[2:])):
        item = orders[code]
        reason = outcome(s, item, code in events and not events[code]["amount"])
        if not reason:
            continue
        uid, refund = item["buyer"], item.pop("escrow")
        if uid in s["people"]:
            s["people"][uid]["coins"] += refund
        supplier = item.get("supplier")
        if supplier:
            rep = data["reputation"].setdefault(supplier, dict(filled=0, default=0, neutral=0, units=0))
            rep[reason if reason in ("filled", "default") else "neutral"] += 1
            rep["units"] += item["quantity"] - item["remaining"]
            if reason == "default":
                rep["pause_until"] = s["turn"] + COOLDOWN
        row = orders.pop(code)
        row.pop("ending", None)
        row.update(ended=s["turn"], reason=reason, paid=(item["quantity"] - item["remaining"]) * item["price"],
                   refund=refund if uid in s["people"] else 0)
        if uid not in s["people"]:
            row["forfeit"] = refund
        data["archive"].append(row)
        del data["archive"][:-48]
        ended[code] = dict(reason=reason, refund=row["refund"], buyer=uid)
        log(s, f'{code} · {LABELS[reason]} · возврат {row["refund"]} мон.', uid)
    for dest, store in list(data["stores"].items()):
        cost = demand(s, dest)
        for key, n in list(store.items()):
            extra = n - cost.get(key, 0)
            if extra > 0:
                drops.setdefault(dest, {})[key] = extra
                s["stock"][key] += extra
                use(s, dest, {key: extra}, released=True)
    return dict(deliveries=events, ended=ended, released=drops, used=data.pop("used", {}))


LABELS = dict(filled="исполнен", default="срыв", withdrawn="снят", mutual="по согласию", closed="фирма закрыта",
              departed="выезд", unclaimed="без отклика", surplus="заказ больше не нужен", blocked="простой")


def board(s):
    if "contracts" not in s:
        return []
    data = s["contracts"]
    lines = ["", "## Контракты и снабжение", "",
             "Указанный в stock запас свободен. Заказ и подзаказ оплачиваются из личных монет.",
             "`commission F2 chips 1 8 12` · `sign D-1 chipmaker` · `deliver D-1`. Номера и участки из снимка.", ""]
    for code, item in data["orders"].items():
        status = "исполнитель " + item["supplier"] if "supplier" in item else f'приём до {item["accept_by"]}'
        if "dispute" in item:
            status += " · спор"
        lines.append(f'- {code} → {item["dest"]} · {item["resource"]} × {item["remaining"]} · '
                     f'{item["price"]} мон./ед. · до {item["closes"]} · {status} · резерв {item["escrow"]} мон.')
    for dest, store in data["stores"].items():
        lines.append(f'- Отложено для {dest} · ' + ", ".join(f"{k} × {n}" for k, n in store.items()))
    if data["archive"]:
        row = data["archive"][-1]
        lines.append(f'- Последний итог · {row["id"]} · {LABELS[row["reason"]]} · '
                     f'оплачено {row["paid"]} мон. · возврат {row["refund"]} мон.')
    return lines
