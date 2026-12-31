"""Resident initiatives. Only these bounded changes can be put on the ballot."""
import re

import market
import voting
from production import CODE

COMMANDS = (rf"law (?:(?:tax|opening) [1-9][0-9]?|subsidy {CODE}|repeal {voting.LAW_ID})"
            rf"|procure {CODE} [1-9][0-9]? [1-9]")
DEFAULTS = dict(tax=10, opening=6)
LIMITS = dict(tax=(5, 20), opening=(3, 12))
SUBSIDY_TURNS = 4


def configure(s):
    s.setdefault("laws", dict(next_id=1, active={}, proposals={}))


def value(s, kind):
    rule = s.get("laws", {}).get("active", {}).get(kind)
    return rule["value"] if rule else DEFAULTS[kind]


def reserved(s):
    laws = s.get("laws", {})
    return (sum(p["budget"] for p in laws.get("proposals", {}).values())
            + sum(a.get("remaining", 0) for a in laws.get("active", {}).values())
            + sum(o["remaining"] * o["price"] for o in s.get("market", {}).get("orders", {}).values()
                  if "law" in o))


def shortage(s, role):
    """An open municipal seat and no recent qualified external worker in this role."""
    if role not in s["jobs"]:
        return False
    since = max(1, s["turn"] - s["construction"]["voting"]["active_turns"] + 1)
    workers = [p for p in s["people"].values() if p["role"] == role]
    return (sum(p["staff"] and not p["firm"] for p in workers) < s["limits"][role]
            and not any(not p["local"] and p["level"] == 2 and p["last"] >= since for p in workers))


def terms(s, cmd):
    active = s["laws"]["active"]
    kind, key, *args = cmd.removeprefix("law ").split()
    if kind in LIMITS:
        low, high = LIMITS[kind]
        n = int(key)
        if low <= n <= high and n != value(s, kind):
            name = f"Налог на заработок · {n}%" if kind == "tax" else f"Открытие фирмы · {n} мон."
            return dict(kind=kind, topic=kind, value=n, name=name, budget=0)
    elif kind == "repeal":
        for topic, law in active.items():
            if law["id"] == key.upper() and ("ends" not in law or s["turn"] + 1 < law["ends"]):
                return dict(kind=kind, topic=topic, target=law["id"], budget=0,
                            name=f'Отмена {law["id"]} · {law["name"]}')
    elif kind == "subsidy":
        topic = f"subsidy:{key}"
        if topic not in active and shortage(s, key):
            return dict(kind=kind, topic=topic, role=key, budget=SUBSIDY_TURNS,
                        name=f'Доплата · {s["jobs"][key]} · 1 мон. за смену')
    elif kind == "procure":
        units, price = map(int, args)
        if (key in s["resources"] and units <= market.MAX_QUANTITY and price <= market.MAX_PRICE
                and not any("law" in o and o["resource"] == key for o in s["market"]["orders"].values())):
            return dict(kind=kind, topic=f"procure:{key}", resource=key, quantity=units, price=price,
                        name=f'Закупка · {s["resources"][key]} × {units} по {price} мон.', budget=units * price)


def propose(s, uid, p, cmd):
    if (not s.get("laws") or not s.get("treasury") or not s.get("market") or p["local"]
            or p["level"] != 2 or not p["role"] or not re.fullmatch(COMMANDS, cmd)):
        return
    laws = s["laws"]
    offer = terms(s, cmd)
    if (not offer or offer["budget"] > s["treasury"]["available"]
            or any(row["author"] == uid or row["topic"] == offer["topic"]
                   for row in laws["proposals"].values())):
        return
    code = f'L-{laws["next_id"]}'
    laws["next_id"] += 1
    ballot = voting.schedule(s["turn"], dict(s["construction"], fee=0))
    laws["proposals"][code] = dict(offer, author=uid, opened=s["turn"], ballot=ballot)
    return f'Инициатива {code} · {offer["name"]}'


def enact(s, code, proposal):
    """Settlement follows work, taxes and deliveries, so terms start next shift."""
    active = s["laws"]["active"]
    kind, topic = proposal["kind"], proposal["topic"]
    if kind == "procure":
        number = market.publish(s, "city", proposal["resource"], proposal["quantity"], proposal["price"],
                                law=code, author=proposal["author"])
        return dict(order=number)
    if kind == "repeal":
        return dict(released=active.pop(topic).get("remaining", 0))
    rule = dict(proposal, id=code, starts=s["turn"] + 1)
    if kind == "subsidy":
        rule.update(remaining=rule["budget"], ends=s["turn"] + rule["budget"])
    elif rule["value"] == DEFAULTS[kind]:
        active.pop(topic, None)
        return {}
    active[topic] = rule
    return {}


def settle(s, worked, log, duties=None):
    laws, turn = s["laws"], s["turn"]
    events = {}
    for topic, rule in list(laws["active"].items()):
        if rule["kind"] != "subsidy":
            continue
        row = dict(name=rule["name"], paid=0)
        # One successful worker per shift, in acceptance order, never the sponsor.
        for uid in s["claimed"]:
            role = (duties or {}).get(uid, s["people"].get(uid, {})).get("role")
            if worked.get(uid) and uid != rule["author"] and role == rule["role"]:
                p = s["people"][uid]
                p["coins"] += 1
                p["detail"] += " · доплата +1 мон."
                row.update(uid=uid, paid=1)
                rule["remaining"] -= 1
                log(s, f'{rule["id"]} · {p["name"]} · доплата +1 мон.', uid)
                break
        if turn >= rule["ends"]:
            row.update(expired=True, released=rule["remaining"])
            del laws["active"][topic]
            log(s, f'{rule["id"]} · срок доплат истёк · освобождено {row["released"]} мон.')
        if row["paid"] or row.get("expired"):
            events[rule["id"]] = row

    for code, proposal in list(laws["proposals"].items()):
        result = voting.decide(s, proposal)
        if not result:
            if turn == proposal["opened"]:
                log(s, f'{code} · {proposal["name"]} · {voting.status(proposal)}')
            continue
        del laws["proposals"][code]
        del proposal["ballot"]
        if (proposal["kind"] == "repeal" and result["state"] == "passed"
                and laws["active"].get(proposal["topic"], {}).get("id") != proposal["target"]):
            # A subsidy can expire during the final vote. Its balance was already released.
            result["state"] = "lapsed"
        effects = enact(s, code, proposal) if result["state"] == "passed" else dict(released=proposal["budget"])
        events[code] = dict(proposal, **result, **effects)
        reason = voting.RESULTS[result["state"]]
        suffix = f' · госзаказ №{effects["order"]}' if "order" in effects else ""
        log(s, f'{code} · {proposal["name"]} · {reason} · за {result["yes"]}, против {result["no"]}{suffix}')
    return events


def board(s):
    if "laws" not in s:
        return []
    laws = s["laws"]
    lines = ["", "## Законы и госзаказы", "",
             f'Налог {value(s, "tax")}% · открытие фирмы {value(s, "opening")} мон. · '
             f'резерв инициатив, доплат и госзаказов {reserved(s)} мон.',
             "Примеры ходов · `law tax 5`, `law opening 4`, `law subsidy miner`, `procure metal 6 2`, "
             "`law repeal L-1`. Решение · `vote L-1 yes` или `vote L-1 no`. Автор не голосует.", ""]
    for a in laws["active"].values():
        end = f' по {a["ends"]} · остаток {a["remaining"]} мон.' if "ends" in a else ""
        lines.append(f'- {a["id"]} · {a["name"]} · действует со смены {a["starts"]}{end}')
    for code, p in laws["proposals"].items():
        lines.append(f'- {code} · {p["name"]} · резерв {p["budget"]} мон. · {voting.status(p)}')
    recent = [(h["turn"], k, d) for h in reversed(s["history"]) for k, d in h.get("laws", {}).items()]
    for turn, code, d in recent[:10]:
        result = (voting.RESULTS[d["state"]] + f' · за {d["yes"]}, против {d["no"]}'
                  if "state" in d else f'доплата {d["paid"]} мон.')
        if d.get("expired"):
            result += " · срок истёк"
        if d.get("released"):
            result += f' · освобождено {d["released"]} мон.'
        lines.append(f'- Смена {turn} · {code} · {d["name"]} · {result}')
    return lines
