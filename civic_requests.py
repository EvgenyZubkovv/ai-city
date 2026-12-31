"""Public, time-limited requests for help from a resident-run service."""
import re

import future
import institutions as org
import life
import rulebook

RULES = rulebook.CATALOG["society"]["requests"]
DIRECTIONS = RULES["directions"]
ID = r"C-[1-9][0-9]{0,15}"
OPEN = re.compile(rf"request (?:(?P<direction>{'|'.join(DIRECTIONS)})|(?P<group>{org.ID}) (?P<slot>[1-3])) "
                  rf"(?P<text>{org.TEXT})")
CANCEL = re.compile(rf"cancel {ID}")
RESPOND = re.compile(rf"respond {ID} (?P<group>{org.ID}) (?P<slot>[1-3])(?: free)?")
LOG_LIMIT = 24


def accepts(value):
    if not isinstance(value, str):
        return False
    match = OPEN.fullmatch(value)
    return bool(CANCEL.fullmatch(value) or RESPOND.fullmatch(value)
                or (match and future.valid_text(match["text"])))


def configure(data):
    data.setdefault("requests", {})
    data.setdefault("next_request", 1)
    data.setdefault("request_log", [])


def service(data, group, slot):
    services = data["groups"].get(group, {}).get("services", [])
    return services[slot - 1] if 1 <= slot <= len(services) else None


def available(data, value):
    """Only address services already published when the resident submitted the move."""
    match = OPEN.fullmatch(value) or RESPOND.fullmatch(value)
    return not match or not match["group"] or bool(service(data, match["group"], int(match["slot"])))


def matches(data, case, group, slot):
    """General needs match the metric. A named service is never silently redirected."""
    if "group" in case and (case["group"], case["slot"]) != (group, slot):
        return False
    offer = service(data, group, slot)
    return bool(offer and offer["metric"] == case["metric"]
                and (offer["audience"] == "all" or case["author"] in data["groups"][group]["members"]))


def create(s, uid, match, receipt):
    data, turn = s["society"], s["turn"]
    cases = data["requests"]
    if not life.profile(s, uid):
        return "Обратиться может только житель"
    if any(c["author"] == uid for c in cases.values()):
        return "Уже есть открытое обращение"
    if len(cases) >= RULES["limit"]:
        return "Очередь заполнена"
    case = dict(author=uid, opened=turn, due=turn + RULES["duration"], text=match["text"])
    if match["direction"]:
        direction = DIRECTIONS[match["direction"]]
        case.update(direction=match["direction"], name=direction["name"], metric=direction["metric"])
    else:
        group, slot = match["group"], int(match["slot"])
        offer = service(data, group, slot)
        if not offer or data["groups"][group]["opened"] >= turn:
            return "Такой услуги пока нет"
        case.update(group=group, slot=slot, name=offer["name"], metric=offer["metric"])
        if not matches(data, case, group, slot):
            return "Услуга для участников"
    key = f'C-{data["next_request"]}'
    data["next_request"] += 1
    cases[key] = case
    receipt.update(request=key, status="open", due=case["due"])
    return None


def close(s, key, status, **details):
    data = s["society"]
    case = data["requests"].pop(key)
    data["request_log"].append(dict(id=key, author=case["author"], name=case["name"],
                                    opened=case["opened"], turn=s["turn"], status=status, **details))
    del data["request_log"][:-LOG_LIMIT]


def depart(s, uid):
    for key, case in list(s["society"].get("requests", {}).items()):
        if uid == case["author"]:
            close(s, key, "departed")


def apply(s, uid, value, receipt, shift):
    data, turn = s["society"], s["turn"]
    if match := OPEN.fullmatch(value):
        return create(s, uid, match, receipt)
    verb, key, *args = value.split()
    case = data["requests"].get(key)
    if not case or not case["opened"] < turn <= case["due"]:
        return "Обращение недоступно"
    author = case["author"]
    if verb == "cancel":
        if uid != author:
            return "Отозвать обращение может только автор"
        close(s, key, "cancelled")
        receipt.update(request=key, status="cancelled")
        return None
    # The author's withdrawal wins even if a provider's move was accepted earlier.
    if data["pending"].get(author, {}).get("civic") == "cancel " + key:
        return "Автор отзывает обращение"
    group, slot = args[0], int(args[1])
    if not matches(data, case, group, slot):
        return "Проверьте направление, номер и доступность услуги"
    mode = "free" if len(args) == 3 else "fund"
    if error := shift.apply(s, uid, f"serve {group} {slot} {author}", 0, receipt, response=mode):
        return error
    receipt.update(request=key, status="served", slot=slot)
    close(s, key, "served", provider=uid, group=group, slot=slot, mode=mode,
          changes=receipt["changes"], cost=receipt["cost"], wage=receipt["wage"])
    return None


def finish(s, events):
    data, turn = s["society"], s["turn"]
    for key, case in list(data["requests"].items()):
        if "group" in case and not matches(data, case, case["group"], case["slot"]):
            close(s, key, "unavailable")
            events.append(f'{key} · услуга «{case["name"]}» больше недоступна')
        elif turn >= case["due"]:
            close(s, key, "expired")
            events.append(f'{key} · истёк срок обращения «{case["name"]}»')
