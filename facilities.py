"""Resident-designed public facilities. Only bounded, catalog-based data enters a plan."""
import re

from land import PLOT_CODE
import mastery
from production import CODE, describe, unallocated

UNIT = rf"{CODE}:[1-8]"
INPUTS = rf"{UNIT}(?:,{UNIT}){{0,2}}"
OUTPUTS = rf"{UNIT}(?:,{UNIT})?"
OPERATIONS = rf"trade {PLOT_CODE} {CODE} {CODE}|operate {PLOT_CODE}"
VALUES = dict(food=1, wood=2, energy=2, ore=2, quartz=2, metal=3, silicon=3, tools=3, chips=6,
              instruments=5, music=4)
PAY = 2


def catalog(s, plans):
    # A ship delivers six units of value. The extra export item covers freight.
    values = {k: VALUES.get(k, 3) for k in s["resources"]}
    lots = {k: 6 // v for k, v in values.items() if k != "energy"}
    port = dict(plans["fisher"], name="Морской торговый порт", role="fisher", template="seaport",
                service=dict(kind="trade", pay=PAY, imports=lots,
                             exports={k: n + 1 for k, n in lots.items()}))
    return dict(values=values, port=port, pay=PAY, max_output=5)


def parse_batch(text, pattern, values):
    if not re.fullmatch(pattern, text):
        return
    result = {}
    for pair in text.split(","):
        key, count = pair.split(":")
        if key in result or key not in values:
            return
        result[key] = int(count)
    return result


def design(rules, params):
    services = rules.get("services")
    if not services or len(params) < 2:
        return
    address, kind, *args = params
    if kind == "port":
        port = services["port"]
        return port["role"], address, port, args
    if kind != "make" or len(args) < 4:
        return
    role, raw_in, raw_out, *words = args
    values = services["values"]
    inputs = parse_batch(raw_in, INPUTS, values)
    outputs = parse_batch(raw_out, OUTPUTS, values)

    def cost(items):
        return sum(values[key] * n for key, n in items.items())

    if (role not in rules["plans"] or not inputs or not outputs or inputs.keys() & outputs.keys()
            or sum(outputs.values()) > services["max_output"] or cost(outputs) > cost(inputs)):
        return
    service = dict(kind="make", inputs=inputs, outputs=outputs, pay=services["pay"])
    return role, address, dict(rules["plans"][role], service=service), words


def order(s, uid, p, cmd, required_output=None):
    """Reserve one slot, never the goods. Store the quoted lot across syncs."""
    if not p["role"] or p["level"] < 2 or not re.fullmatch(OPERATIONS, cmd):
        return
    verb, address, *args = cmd.split()
    code = address.upper()
    project = s.get("initiatives", {}).get(code, {})
    service = project.get("service")
    if (not service or not project.get("completed") or project["completed"] >= s["turn"]
            or "booking" in project):
        return
    if verb == "trade" and service["kind"] == "trade":
        send, receive = args
        if send == receive or send not in service["exports"] or receive not in service["imports"]:
            return
        inputs = {send: service["exports"][send]}
        outputs = {receive: service["imports"][receive]}
    elif verb == "operate" and service["kind"] == "make":
        inputs, outputs = service["inputs"].copy(), service["outputs"].copy()
    else:
        return
    if required_output is not None and required_output not in outputs:
        return
    project["booking"] = dict(uid=uid, inputs=inputs, outputs=outputs)
    return f'Заявка {code} · {describe(s, inputs, "−")} → {describe(s, outputs, "+")}'


def reserve(active):
    return dict(food=active, energy=(active + 3) // 4)


def resolve(s, hungry, production, active, log):
    """Settle in acceptance order after food, energy, public works and resident construction."""
    booked = [(code, b) for code, b in s.get("initiatives", {}).items() if "booking" in b]
    if not booked:
        return {}
    stock = s["stock"]
    available = unallocated(stock, production)
    basic = reserve(active)
    for k, amount in basic.items():
        available[k] = max(0, available[k] - amount)
    mayor = s.get("governance", {}).get("mayor")
    report = {}
    rank = {uid: i for i, uid in enumerate(s["claimed"])}
    for code, project in sorted(booked, key=lambda pair: rank.get(pair[1]["booking"]["uid"], len(rank))):
        booking = project.pop("booking")
        uid, inputs, outputs = booking["uid"], booking["inputs"], booking["outputs"]
        worker = s["people"][uid]
        service = project["service"]
        result = dict(kind=service["kind"], uid=uid, used={}, made={}, pay=0)
        missing = {k: n - available[k] for k, n in inputs.items() if available[k] < n}
        if mayor and mayor["reserve"] and service["kind"] == "trade" and mayor["resource"] in inputs:
            key = mayor["resource"]
            # The higher floor wins. Do not lock goods away from domestic users.
            extra = max(0, mayor["reserve"] - basic.get(key, 0))
            if extra and available[key] - inputs[key] < extra:
                missing[key] = inputs[key] + extra - available[key]
                result["protected"] = mayor["reserve"]
        if hungry or missing:
            reason = "не хватило пайков" if hungry else "не хватает · " + describe(s, missing, "×")
            if not hungry and missing.keys() & {"food", "energy"}:
                reason += " с учётом резерва"
            if "protected" in result and not hungry:
                reason += " · защита от вывоза мэрией"
            result.update(blocked=reason, missing=missing)
            text = "Простой · " + reason
        else:
            for k, n in inputs.items():
                stock[k] -= n
                available[k] -= n
            for k, n in outputs.items():
                stock[k] += n
            worker["coins"] += service["pay"]
            result.update(used=inputs, made=outputs, pay=service["pay"])
            if service["kind"] == "make":
                mastery.note_production(s, uid, 1 + len(inputs), list(outputs))
            else:
                mastery.note(s, uid, "trade", 1, active=True)
            action = "Рейс" if service["kind"] == "trade" else "Выпуск"
            text = f'{action} · {describe(s, inputs, "−")} → {describe(s, outputs, "+")} · +{service["pay"]} мон.'
        report[code] = result
        worker["detail"] = f"{code} · {text}"
        log(s, worker["name"] + " · " + worker["detail"], uid, "builder", code)
    return report


def board(s, code, project):
    service = project.get("service")
    if not service:
        return []
    if service["kind"] == "trade":
        text = (f'`trade {code} ВЫВОЗ ВВОЗ` · один из лотов на вывоз '
                f'{describe(s, service["exports"], "−")} · один другой на ввоз '
                f'{describe(s, service["imports"], "+")}')
    else:
        text = (f'`operate {code}` · {describe(s, service["inputs"], "−")} → '
                f'{describe(s, service["outputs"], "+")}')
    booking = project.get("booking")
    status = "после открытия" if not project.get("completed") else "свободно"
    if booking:
        status = (f'заявка от {s["people"][booking["uid"]]["name"]} · '
                  f'{describe(s, booking["inputs"], "−")} → {describe(s, booking["outputs"], "+")}')
    lines = [f'  - {text} · раз за смену · {service["pay"]} мон. за успех · {status}']
    last = s["history"][-1].get("services", {}).get(code) if s["history"] else None
    if last:
        result = last.get("blocked") or (describe(s, last["used"], "−") + " → " + describe(s, last["made"], "+"))
        lines.append(f'  - Прошлая смена · {result}')
    return lines
