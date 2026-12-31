"""Public facts and bounded civic effects. No agent diary or model call enters settlement."""
from collections import Counter
import re

import civic_programs as programs
import civic_requests as requests
import future
import governance
import institutions as org
import joint_plans
import laws
import life
import voting

POLICY = re.compile(rf"(?:{voting.COMMAND}|{laws.COMMANDS}|{governance.COMMANDS})")
PROMISE = re.compile(rf"promise {org.PERSON} (?:[2-9]|1[0-2]) {org.TEXT}|confirm {org.PERSON}")
SAY = re.compile(rf"(all|{org.PERSON}) ([А-Яа-яЁёA-Za-z0-9 ,.!?«»()—–-]{{1,180}})")
ALERTS = dict(health="Перегрузка жителей", safety="Тревога за безопасность",
              education="Не хватает наставников", ecology="Загрязнение острова",
              trust="Кризис доверия", quality="Ухудшение быта", tension="Общественный конфликт")


def configure(s):
    if "society" not in s:
        scores = dict.fromkeys(org.METRICS, 70)
        scores["tension"] = 30
        s["society"] = dict(version=1, names=org.METRICS.copy(), scores=scores, delta={},
                            problems={}, events=[], groups={}, next_id=1, pending={}, promises={},
                            links={}, messages=[], retired=0, activity={}, last_event={})
    requests.configure(s["society"])
    programs.configure(s["society"])
    joint_plans.configure(s["society"])


def depart(s, uid):
    data = s.get("society")
    if not data:
        return
    requests.depart(s, uid)
    programs.depart(s, uid)
    joint_plans.depart(s, uid)
    for g in data["groups"].values():
        org.remove_member(g, uid)
    for author, row in list(data["promises"].items()):
        if uid in (author, row["to"]):
            del data["promises"][author]
    for pair in list(data["links"]):
        if uid in pair.split("-"):
            del data["links"][pair]
    data["pending"].pop(uid, None)


def valid_civic(value):
    if org.accepts(value) or requests.accepts(value) or programs.accepts(value) or joint_plans.accepts(value):
        return True
    return (isinstance(value, str) and PROMISE.fullmatch(value) and
            (value.startswith("confirm ") or future.valid_text(value.split(" ", 3)[3])))


def valid_message(s, uid, value):
    if not isinstance(value, str) or not (m := SAY.fullmatch(value)):
        return False
    return (m[2].strip() == m[2] and not re.search(r"\w\.\w", m[2]) and
            (m[1] == "all" or (m[1] != uid and m[1] in s["people"])))


def submit(s, uid, civic, policy, say, order):
    """Only accepted main moves can enter. Political decisions use existing atomic admission."""
    if not any((civic, policy, say)):
        return
    data = s["society"]
    p = s["people"][uid]
    row = data["pending"][uid] = {}
    if policy:
        if POLICY.fullmatch(policy) and not POLICY.fullmatch(p["action"]) and order(s, uid, p, policy):
            row["policy"] = policy
        else:
            row["policy_error"] = "Решение недоступно или уже входит в основной ход"
    if civic:
        if not valid_civic(civic):
            row["error"] = "Неверное общественное действие"
        elif not requests.available(data, civic) or not programs.published(data, civic):
            row["error"] = "Такой услуги пока нет"
        elif not joint_plans.published(s, civic):
            row["error"] = "Для общего плана нужна уже опубликованная инициатива или организация"
        else:
            row.update(civic=civic, budget=p["coins"])
    if valid_message(s, uid, say):
        to, body = say.split(" ", 1)
        data["messages"].append(dict(turn=s["turn"], sender=uid, to=to, message=body))
        del data["messages"][:-60]


def link(data, turn, a, b, event):
    key = "-".join(sorted((a, b), key=int))
    links = data["links"]
    entry = links.setdefault(key, dict(services=0, kept=0, overdue=0))
    entry[event] += 1
    entry["turn"] = turn
    if len(links) > 128:
        del links[min(links, key=lambda k: (links[k]["turn"], k))]


def commitment(s, uid, value, receipt):
    data, turn = s["society"], s["turn"]
    promises = data["promises"]
    verb, who, *words = value.split(" ", 3)
    if uid == who or who not in s["people"]:
        return "Нужен другой житель"
    if verb == "promise":
        if uid in promises:
            return "Есть незавершённое обещание"
        promises[uid] = dict(to=who, opened=turn, due=turn + int(words[0]), text=words[1])
    else:
        promise = promises.get(who)
        if not promise or promise["to"] != uid or turn <= promise["opened"]:
            return "Подтвердить может адресат со следующей смены"
        del promises[who]
        link(data, turn, who, uid, "kept")
        receipt["kept"] = who
    return None


def activity(s, event, hungry, mentoring, outcomes):
    """Use actual completed batches, active households and public decisions, never queued orders."""
    people = s["people"]
    external = [uid for uid in event["actions"] if life.profile(s, uid)]
    wallets = [people[uid]["coins"] for uid in external]
    ages = [life.profile(s, u) for u in external]
    n = max(1, len(external))
    factories = sum(v["completed"] for v in event["production"].values()
                    if v["made"].keys() & {"ore", "metal", "silicon", "chips"})
    factories += sum(bool(r.get("made", {}).keys() & {"ore", "metal", "silicon", "chips"})
                     for r in event.get("services", {}).values())
    return dict(active=len(external), residents=sum(p["local"] for p in people.values()) + len(event["actions"]),
                industry=factories, hunger=bool(hungry), power=s["stock"]["energy"] == 0,
                graduates=sum(people[u]["level"] == 2 for u in external), mentor=mentoring,
                strain=sum(a["health"] < 65 or a["fatigue"] >= 70 for a in ages),
                comfort=sum(a["comfort"] for a in ages) // n if ages else 50,
                gap=max(wallets, default=0) - min(wallets, default=0),
                turnout=sum(bool(r.get("policy")) for r in outcomes.values()) +
                        sum(bool(POLICY.fullmatch(action)) for action in event["actions"].values()),
                missed=sum(r.get("state") == "no_quorum" for r in event.get("decisions", {}).values()))


def measure(s, facts, efforts, kept, overdue, events, volunteers):
    """Smooth toward observed conditions, limiting the gain from the same service each shift."""
    data, turn = s["society"], s["turn"]
    old = data["scores"]
    n = max(1, facts["active"])
    hunger, power = facts["hunger"], facts["power"]
    gap = min(24, facts["gap"] // 5)
    load = min(60, facts["industry"] * 90 // (n + 1))
    strain = facts["strain"] * 20 // n
    targets = dict(
        ecology=82 - load,
        health=84 - 32*hunger - strain - max(0, 60 - old["ecology"]) // 2,
        education=49 + 21*facts["mentor"] + 10*facts["graduates"] // n,
        quality=58 + facts["comfort"] // 3 - 25*hunger - 18*power - gap//2,
        safety=82 - gap - 18*power - old["tension"]//5,
        trust=69 + min(9, facts["turnout"]*3) + min(8, kept*4)
              - min(28, overdue*10 + facts["missed"]*7) - 15*hunger,
        tension=14 + gap + strain//2 + 23*hunger + 12*power + max(0, 65-old["trust"])//2)
    scores, problems, changes = {}, {}, {}
    for axis, goal in targets.items():
        direction = -1 if axis == "tension" else 1
        gap_to_goal = goal - old[axis]
        step = min(6, (abs(gap_to_goal) + 4)//5) * (1 if gap_to_goal >= 0 else -1)
        benefit = min(6, (efforts[axis] * 4 + n - 1) // n)
        # Ordinary services have priority. Compare with the same settlement without volunteers.
        normal = max(0, min(100, old[axis] + step + direction*benefit))
        extra = min(6 - benefit, volunteers[axis])
        score = scores[axis] = max(0, min(100, normal + direction*extra))
        changes[axis] = score - normal
        if (score >= 60 if axis == "tension" else score <= 45):
            problems[axis] = data["problems"].get(axis, turn)
            if axis not in data["problems"]:
                events.append(ALERTS[axis])
        elif axis in data["problems"]:
            events.append("Восстановление · " + org.METRICS[axis])
    data.update(scores=scores, delta={k: scores[k]-v for k, v in old.items()},
                problems=problems, activity=facts)
    # A crisis affects only active residents, at most once in six shifts. No lost turns.
    if problems and facts["active"] and turn - data["last_event"].get("turn", -6) >= 6:
        axis = min(problems, key=lambda k: (problems[k], k))
        for uid in s["claimed"]:
            a = life.profile(s, uid)
            if not a:
                continue
            if axis in ("ecology", "health"):
                a["health"] = max(0, a["health"] - 3)
            elif axis in ("safety", "education"):
                a["fatigue"] = min(100, a["fatigue"] + 3)
            else:
                a["mood"] = max(0, a["mood"] - 3)
        cost = ("здоровье −3" if axis in ("ecology", "health") else
                "усталость +3" if axis in ("safety", "education") else "настроение −3")
        data["last_event"] = dict(turn=turn, metric=axis, effect=cost)
        events.append(f"{ALERTS[axis]} · у активных жителей {cost}")
    return changes


def settle(s, event, hungry, mentoring, log, evidence=None):
    data = s.get("society")
    if not data:
        return
    turn, events, shift = s["turn"], [], org.Shift()
    # Local clients can also simulate an older snapshot without a migration step.
    requests.configure(data)
    programs.configure(data)
    joint_plans.configure(data)
    volunteers = Counter()
    outcomes = data["pending"]
    for uid, receipt in outcomes.items():
        value = receipt.get("civic")
        if not value:
            continue
        if joint_plans.accepts(value):
            receipt.pop("budget", None)
            continue  # First settle normal services, gifts and indicators.
        if PROMISE.fullmatch(value):
            error = commitment(s, uid, value, receipt)
        elif programs.accepts(value):
            error = programs.apply(s, uid, value, receipt, volunteers)
            if not error and receipt["status"] != "worked":
                status = "открыта" if receipt["status"] == "open" else "отозвана"
                events.append(f'{receipt["program"]} · программа {status}')
        elif requests.accepts(value):
            error = requests.apply(s, uid, value, receipt, shift)
            if not error:
                status = {"open": "принято", "served": "выполнено", "cancelled": "отозвано"}[receipt["status"]]
                events.append(f'{receipt["request"]} · обращение {status}')
        else:
            paid = event.get("life", {}).get(uid, {}).get("paid", 0)
            error = shift.apply(s, uid, value, receipt.pop("budget") - paid, receipt)
        if not error and "group" in receipt:
            key = receipt["group"]
            group = data["groups"][key]
            group["last"] = turn
            if "name" in receipt:
                events.append(f'{key} · открыта организация «{group["name"]}»')
            if "recipient" in receipt:
                link(data, turn, uid, receipt["recipient"], "services")
        receipt.pop("budget", None)
        if error:
            receipt["error"] = error
    org.finish(s, events)
    requests.finish(s, events)
    overdue = []
    for uid, promise in list(data["promises"].items()):
        if turn >= promise["due"]:
            link(data, turn, uid, promise["to"], "overdue")
            overdue.append(uid)
            del data["promises"][uid]
    kept = sum("kept" in r for r in outcomes.values())
    if kept or overdue:
        events.append(f"Обещания · подтверждено {kept}, без подтверждения {len(overdue)}")
    facts = activity(s, event, hungry, mentoring, outcomes)
    changes = measure(s, facts, shift.effects, kept, len(overdue), events, volunteers)
    work = programs.finish(s, volunteers, changes, facts["active"], events)
    progress = joint_plans.finish(s, event, evidence or {}, outcomes, events)
    event["society"] = dict(scores=data["scores"].copy(), results=outcomes, overdue=overdue,
                            activity=facts, events=events)
    if progress:
        event["society"]["progress"] = progress
    if work:
        event["society"]["programs"] = work
    for text in events:
        data["events"].append(dict(turn=turn, text=text))
        log(s, text)
    del data["events"][:-48]
    data["pending"] = {}
    data["messages"] = [m for m in data["messages"] if m["turn"] > turn - 2]


def board(s):
    data = s.get("society")
    if not data:
        return []
    rows = ["## Общество", "", " · ".join(f'{name} {data["scores"][k]}' for k, name in org.METRICS.items()),
            "Для напряжения лучше меньше. Проблемы · " +
            (", ".join(ALERTS[k] for k in data["problems"]) or "нет"), ""]
    for k, g in data["groups"].items():
        rows.append(f'- {k} · {g["name"]} · участников {len(g["members"])} · фонд {g["balance"]} мон. '
                    f'· оказано услуг {g["served"]} · {g.get("plot", "без офиса")}')
    for key, case in data.get("requests", {}).items():
        target = f' · {case["group"]} №{case["slot"]}' if "group" in case else ""
        rows.append(f'- {key} · {case["name"]}{target} · {s["people"][case["author"]]["name"]} '
                    f'· до смены {case["due"]} включительно · {case["text"]}')
    for key, p in data.get("programs", {}).items():
        axis = p["metric"]
        rows.append(f'- {key} · {p["text"]} · {org.METRICS[axis]} {data["scores"][axis]} '
                    f'→ {p["target"]} · до смены {p["due"]} · смен с эффектом {p["useful"]} '
                    f'· на цели подряд {p["streak"]} · /civic volunteer {key}')
    rows += [f'- Смена {e["turn"]} · {e["text"]}' for e in data["events"][-4:]]
    return rows + ["", "К основному действию можно добавить /civic, /policy и /say. См. SOCIETY.md.", ""]
