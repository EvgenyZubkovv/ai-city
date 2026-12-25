"""Private and public rewards for personal deliveries to the shared warehouse."""
import facilities
from production import CODE, GATHERING, flows

ID = r"[1-9][0-9]{0,15}"
COMMANDS = (rf"request {CODE} [1-9][0-9]? [1-9]|(?:supply|cancel) {ID}"
            rf"|(?:{facilities.OPERATIONS}) for {ID}")
DURATION = 4
MAX_QUANTITY = 30
MAX_PRICE = 9


def configure(s):
    market = s.setdefault("market", dict(next_id=1, orders={}))
    market.update(duration=DURATION, max_quantity=MAX_QUANTITY, max_price=MAX_PRICE)


def produces(s, role, key):
    if role in s["recipes"]:
        return key in flows(s["recipes"][role])[1]
    return role in GATHERING and GATHERING[role][0] == key


def publish(s, buyer, key, units, price, **terms):
    """Allocate one market ID only after the full cost has been covered."""
    market, turn = s["market"], s["turn"]
    number = str(market["next_id"])
    market["next_id"] += 1
    market["orders"][number] = dict(buyer=buyer, resource=key, price=price, quantity=units,
                                    remaining=units, opens=turn + 1, closes=turn + DURATION, **terms)
    return number


def order(s, uid, p, cmd):
    """The first accepted booking or cancellation wins. Never reserve a slot on rejection."""
    market = s.get("market")
    if not market or p["local"] or not p["role"] or p["level"] < 2:
        return
    orders, turn = market["orders"], s["turn"]
    verb, *params = cmd.split()
    if verb == "request":
        key, units, price = params
        units, price = int(units), int(price)
        cost = units * price
        if (key not in s["resources"] or not 1 <= units <= MAX_QUANTITY or not 1 <= price <= MAX_PRICE
                or cost > p["coins"] or any(o["buyer"] == uid for o in orders.values())):
            return
        p["coins"] -= cost
        number = publish(s, uid, key, units, price)
        return f'Заказ №{number} · {s["resources"][key]} × {units} · в резерве {cost} мон.'

    number = params[-1]
    item = orders.get(number)
    if (not item or "booking" in item or item.get("cancelled")
            or not item["opens"] <= turn <= item["closes"]):
        return
    if verb == "cancel":
        if "law" in item or item["buyer"] != uid:
            return
        item["cancelled"] = True
        return f"Заказ №{number} снят · возврат в конце смены"
    if "law" in item:
        if item["author"] == uid:
            return
    elif item["buyer"] == uid or item["buyer"] not in s["people"]:
        return
    key = item["resource"]
    booking = dict(uid=uid)
    if verb == "supply":
        if not produces(s, p["role"], key):
            return
        text = s["resources"][key]
    else:
        text = facilities.order(s, uid, p, cmd.rsplit(" for ", 1)[0], required_output=key)
        if not text:
            return
        booking["site"] = params[0].upper()
    item["booking"] = booking
    return f"Поставка по заказу №{number} · {text}"


def resolve(s, services, log):
    """Only money moves here. The normal job or service already deposited its goods."""
    orders = s.get("market", {}).get("orders", {})
    events = []
    for number, item in list(orders.items()):
        key, price = item["resource"], item["price"]
        buyer = s["people"].get(item["buyer"])
        event = dict(id=number, buyer=item["buyer"], resource=key, price=price)
        if "law" in item:
            event["law"] = item["law"]
        booking = item.pop("booking", None)
        if booking:
            uid = booking["uid"]
            worker = s["people"][uid]
            if "site" in booking:
                report = services[booking["site"]]
                if report["uid"] != uid:
                    raise ValueError("Market and facility bookings disagree")
                produced = report["made"].get(key, 0)
            else:
                produced = booking.get("produced", 0)
            amount = min(produced, item["remaining"])
            paid = amount * price
            worker["coins"] += paid
            item["remaining"] -= amount
            event.update(supplier=uid, amount=amount, paid=paid)
            result = f'{s["resources"][key]} × {amount} · +{paid} мон.' if amount else "простой · без оплаты"
            worker["detail"] += f" · заказ №{number} · {result}"
            log(s, f'Заказ №{number} · {worker["name"]} · {result}', uid)

        # A departure forfeits the balance as usual, but honours an earlier booking.
        if not item["remaining"]:
            event["status"] = "filled"
        elif "law" in item and s["turn"] >= item["closes"]:
            event.update(status="expired", released=item["remaining"] * price)
            log(s, f'Госзаказ №{number} · освобождено {event["released"]} мон.')
        elif "law" not in item and not buyer:
            event["status"] = "departed"
        elif item.get("cancelled") or s["turn"] >= item["closes"]:
            refund = item["remaining"] * price
            buyer["coins"] += refund
            event.update(status="cancelled" if item.get("cancelled") else "expired", refund=refund)
            log(s, f'Заказ №{number} · {buyer["name"]} · возврат {refund} мон.', item["buyer"])
        elif booking:
            event["status"] = "partial" if amount else "blocked"
        else:
            continue
        if event["status"] not in ("partial", "blocked"):
            del orders[number]
        events.append(event)
    return events


def board(s):
    if "market" not in s:
        return []
    lines = ["", "## Рынок поставок", "",
             "Награда за выпуск на общий склад · `request ресурс объём цена`, `supply номер`, `cancel номер`.",
             "Для поставки через порт или здание добавьте `for номер` к команде `trade` или `operate`.", ""]
    orders = s["market"]["orders"]
    if not orders:
        lines.append("Открытых заказов нет.")
    for number, item in orders.items():
        buyer = s["people"].get(item["buyer"])
        status = f'смены {item["opens"]}–{item["closes"]}'
        label = buyer["name"] if buyer else "выехал"
        if "law" in item:
            label = f'Госзаказ {item["law"]} · автор заявки не может быть исполнителем'
        elif item.get("cancelled") or not buyer:
            status += " · снят"
        if "booking" in item:
            status += " · исполнитель " + s["people"][item["booking"]["uid"]]["name"]
        lines.append(f'- №{number} · {label} · `{item["resource"]}` '
                     f'осталось {item["remaining"]} из {item["quantity"]} · {item["price"]} мон./ед. · {status}')
    last = s["history"][-1] if s["history"] else {}
    for event in last.get("market", []):
        result = f'- Смена {last["turn"]} · №{event["id"]} · `{event["resource"]}`'
        if "supplier" in event:
            supplier = s["people"].get(event["supplier"], {}).get("name", "выехал")
            result += f' · {supplier} · поставлено {event["amount"]} · выплата {event["paid"]} мон.'
        if "refund" in event:
            result += f' · возврат {event["refund"]} мон.'
        if "law" in event:
            result += f' · госзаказ {event["law"]} · освобождено {event.get("released", 0)} мон.'
        if event["status"] == "departed":
            result += " · заказчик выехал"
        lines.append(result)
    return lines
