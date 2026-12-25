"""Elected city hall. One voluntary move, no additional earnings or access to treasury funds."""
import re

from land import PLOT_CODE
from production import CODE
import voting

ELECTION_ID = r"[Ee]-[1-9][0-9]{0,15}"
COMMANDS = (rf"candidate {CODE} [1-9][0-9]{{0,5}}|elect {ELECTION_ID} (?:[1-9][0-9]{{0,19}}|none)"
            rf"|recall {ELECTION_ID}|mayor (?:priority (?:{PLOT_CODE}|off)|reserve (?:0|[1-9][0-9]?)|resign)")
RULES = dict(nominations=2, voting=voting.RULES["duration"], active_turns=4, term=42, inactivity=4, max_reserve=30)
RESULTS = dict(elected="Избран мэр", no_candidates="Нет кандидатов", no_voters="Нет других избирателей",
               no_quorum="Нет кворума", no_majority="Нет большинства", tie="Ничья", none="Против всех")
ENDINGS = dict(expired="Срок завершён", inactive="Четыре пропущенные смены", recalled="Отзыв жителями",
               resigned="Отставка", departed="Выезд из города")


def configure(s):
    # A vacant office has no effect on work, budgets or the city clock.
    g = s.setdefault("governance", dict(next_election=1, next_recall=1, election=None, mayor=None, recall=None))
    # Existing ballots and incumbents keep their announced closes/ends.
    g.setdefault("rules", RULES.copy()).update(voting=RULES["voting"], term=RULES["term"])


def depart(s, uid):
    election = s.get("governance", {}).get("election")
    if election and uid in election["candidates"]:
        # Rejoining with the same GitHub ID cannot revive a withdrawn candidacy.
        election["candidates"][uid]["withdrawn"] = True


def options(election):
    return [uid for uid, c in election["candidates"].items() if not c.get("withdrawn")]


def can_elect(s, uid):
    e = s.get("governance", {}).get("election")
    return bool(e and e["state"] == "open" and e["opens"] <= s["turn"] <= e["closes"]
                and uid in e["electorate"] and uid not in e["votes"]
                and uid in s["people"] and not s["people"][uid]["local"])


def can_prioritize(s, code, uid):
    project = s.get("initiatives", {}).get(code)
    return bool(project and project["author"] != uid and not project.get("completed")
                and not voting.pending(project))


def reserve_limit(s, mayor):
    exports = s["construction"]["services"]["port"]["service"]["exports"]
    if mayor["resource"] not in exports:
        return 0
    return min(mayor["target"], s["governance"]["rules"]["max_reserve"])


def can_recall(s):
    g = s["governance"]
    # Leave enough time for a full ballot before the term would end anyway.
    return bool(g["mayor"] and not g["recall"]
                and s["turn"] + s["construction"]["voting"]["duration"] < g["mayor"]["ends"])


def order(s, uid, p, cmd):
    g = s.get("governance")
    if not g or uid not in s["people"] or p["local"] or not re.fullmatch(COMMANDS, cmd):
        return
    verb, key, *args = cmd.split()
    turn, e, mayor, rules = s["turn"], g["election"], g["mayor"], g["rules"]
    if verb == "candidate":
        if (mayor or p["level"] != 2 or not p["role"] or key not in s["resources"]
                or (e and (turn >= e["opens"] or uid in e["candidates"]))):
            return
        if not e:
            opens = turn + rules["nominations"]
            e = dict(id=f'E-{g["next_election"]}', state="nominations", opened=turn, opens=opens,
                     closes=opens + rules["voting"] - 1, candidates={})
            g["election"] = e
            g["next_election"] += 1
        e["candidates"][uid] = dict(resource=key, target=int(args[0]), login=p["name"])
        return f'Кандидат в мэры · {e["id"]} · цель на складе · {s["resources"][key]} × {args[0]}'

    if verb == "elect":
        choice = args[0]
        if (not can_elect(s, uid) or e["id"] != key.upper() or choice == uid
                or (choice != "none" and choice not in options(e))):
            return
        e["votes"][uid] = choice
        label = "против всех" if choice == "none" else "за " + s["people"][choice]["name"]
        return f'Выборы {e["id"]} · {label}'

    if not mayor:
        return
    if verb == "recall":
        # The mayor is excluded. The petitioner still has to cast an explicit vote.
        if uid == mayor["uid"] or key.upper() != mayor["election"] or not can_recall(s):
            return
        code = f'R-{g["next_recall"]}'
        g["next_recall"] += 1
        g["recall"] = dict(id=code, author=mayor["uid"], petitioner=uid, opened=turn,
                           ballot=voting.schedule(turn, dict(s["construction"], fee=0)))
        return f'На голосование вынесен отзыв мэра · {code}'

    if uid != mayor["uid"] or turn >= mayor["ends"]:
        return
    # Validated decisions live in the accepted action until close. They cannot
    # change the terms of earlier or later bookings in the current shift.
    if key == "resign":
        return "Мэр подал в отставку"
    if key == "priority":
        code = args[0].upper()
        if code == "OFF":
            return "Снять приоритет стройки" if mayor["priority"] else None
        if code != mayor["priority"] and can_prioritize(s, code, uid):
            return f"Приоритет стройки {code} со следующей смены"
    if key == "reserve":
        value = int(args[0])
        if value != mayor["reserve"] and value <= reserve_limit(s, mayor):
            return f'Защита от вывоза со следующей смены · {s["resources"][mayor["resource"]]} × {value}'


def tally(e):
    counts = dict.fromkeys(e["candidates"], 0)
    counts["none"] = 0
    for choice in e["votes"].values():
        counts[choice] += 1
    return counts


def outcome(e):
    candidates = options(e)
    size, cast = len(e["electorate"]), len(e["votes"])
    if not candidates:
        return "no_candidates", None
    if not size:
        return "no_voters", None
    if cast < e["quorum"]:
        return "no_quorum", None
    # Withdrawn candidates cannot win. Their ballots still count towards turnout
    # and are never reassigned. A tie cannot be resolved by iteration order.
    counts = tally(e)
    choices = candidates + ["none"]
    top = max(counts[k] for k in choices)
    leaders = [k for k in choices if counts[k] == top]
    if len(leaders) != 1:
        return "tie", None
    if top * 2 <= cast:
        return "no_majority", None
    if leaders[0] == "none":
        return "none", None
    return "elected", leaders[0]


def close_election(s, g, log):
    e, turn, rules = g["election"], s["turn"], g["rules"]
    for uid in options(e):
        e["candidates"][uid]["login"] = s["people"][uid]["name"]
    if e["state"] == "nominations":
        if turn < e["opens"] - 1:
            return {}
        candidates = options(e)
        exclude = candidates[0] if len(candidates) == 1 else None
        voters = voting.eligible(s, rules["active_turns"], exclude)
        e.update(state="open", electorate=voters, quorum=(len(voters) + 1) // 2, votes={})
        if voters and candidates:
            log(s, f'Выборы {e["id"]} · кандидатов {len(candidates)} · голосование до конца смены {e["closes"]}')
            return {}
    if turn < e["closes"] and options(e) and len(e["votes"]) < len(e["electorate"]):
        return {}
    result, winner = outcome(e)
    message = f'Выборы {e["id"]} · {RESULTS[result]}'
    if winner:
        program = e["candidates"][winner]
        g["mayor"] = dict(program, uid=winner, election=e["id"], starts=turn + 1, ends=turn + rules["term"],
                          initial=s["stock"][program["resource"]], reserve=0, priority="")
        message += f' · {program["login"]} · до конца смены {g["mayor"]["ends"]}'
    g["election"] = None
    log(s, message)
    return dict(election=dict(id=e["id"], state=result, winner=winner, candidates=e["candidates"],
                              counts=tally(e), eligible=len(e["electorate"]), quorum=e["quorum"],
                              cast=len(e["votes"])))


def settle(s, log):
    g, turn = s["governance"], s["turn"]
    if g["election"]:
        return close_election(s, g, log)
    mayor = g["mayor"]
    if not mayor:
        return {}
    uid, events = mayor["uid"], {}
    person = s["people"].get(uid)
    action = person["action"] if person else ""
    if not person:
        reason = "departed"
    elif action == "mayor resign":
        reason = "resigned"
    elif turn >= mayor["ends"]:
        reason = "expired"
    elif turn - max(person["last"], mayor["starts"] - 1) >= g["rules"]["inactivity"]:
        reason = "inactive"
    else:
        reason = None
        mayor["login"] = person["name"]

    recall = g["recall"]
    if recall:
        decision = voting.decide(s, recall, majority=True)
        if reason:
            b = recall["ballot"]
            yes, no = voting.counts(b)
            decision = dict(state="lapsed", decided=turn, yes=yes, no=no, eligible=len(b["electorate"]),
                            quorum=b["quorum"])
        if decision:
            if decision["state"] == "passed":
                reason = "recalled"
            events["recall"] = dict(decision, id=recall["id"], election=mayor["election"])
            g["recall"] = None
            log(s, f'Отзыв мэра {recall["id"]} · {voting.RESULTS[decision["state"]]}')
    if reason:
        final = s["stock"][mayor["resource"]]
        events["term"] = dict(mayor, reason=reason, finished=turn, final=final, achieved=final >= mayor["target"])
        g["mayor"] = None
        log(s, f'Мэр · {mayor["login"]} · {ENDINGS[reason]} · итог {final} из {mayor["target"]}')
        return events

    priority = mayor["priority"]
    if action.startswith("mayor priority "):
        requested = action.split()[2].upper()
        if requested == "OFF":
            priority = ""
        elif can_prioritize(s, requested, uid):
            priority = requested
        else:
            log(s, f"Мэрия · стройка {requested} уже завершена или закрыта, новый приоритет не назначен")
    if priority and not can_prioritize(s, priority, uid):
        priority = ""
    if priority != mayor["priority"]:
        mayor["priority"] = events["priority"] = priority
        log(s, f'Мэрия · приоритет стройки {priority}' if priority else "Мэрия · приоритет стройки снят")
    if action.startswith("mayor reserve "):
        mayor["reserve"] = events["reserve"] = int(action.split()[2])
        log(s, f'Мэрия · защита от вывоза · {s["resources"][mayor["resource"]]} × {mayor["reserve"]}')
    if "priority" in events or "reserve" in events:
        events.update(election_id=mayor["election"], uid=uid, resource=mayor["resource"])
    return events


def board(s):
    g = s.get("governance")
    if not g:
        return []
    mayor, e, recall = g["mayor"], g["election"], g["recall"]
    lines = ["", "## Мэрия и выборы", ""]
    if mayor:
        key = mayor["resource"]
        lines += [f'Мэр {mayor["login"]} · {mayor["election"]} · смены {mayor["starts"]}–{mayor["ends"]}. '
                  f'Цель · {s["resources"][key]} {s["stock"][key]}/{mayor["target"]}. '
                  f'Защита от вывоза {mayor["reserve"]} · приоритет стройки {mayor["priority"] or "нет"}.']
        if can_recall(s):
            lines.append(f'Предложить отзыв · `recall {mayor["election"]}`.')
        if recall:
            lines.append(f'- {recall["id"]} · отзыв мэра · {voting.status(recall)} · '
                         f'нужно больше половины избирателей · `vote {recall["id"]} yes` или `vote {recall["id"]} no`.')
    elif e:
        lines.append(f'Выборы {e["id"]} · выдвижение до конца смены {e["opens"] - 1} · '
                     f'голосование в сменах {e["opens"]}–{e["closes"]}.')
        counts = tally(e) if e["state"] == "open" else {}
        for uid in options(e):
            c = e["candidates"][uid]
            line = f'- {s["people"][uid]["name"]} · {s["resources"][c["resource"]]} × {c["target"]}'
            if counts:
                line += f' · голосов {counts[uid]} · `elect {e["id"]} {uid}`'
            lines.append(line)
        if counts:
            lines.append(f'Явка {len(e["votes"])} из {len(e["electorate"])} · кворум {e["quorum"]} · '
                         f'против всех {counts["none"]} · `elect {e["id"]} none`.')
    else:
        lines.append("Пост свободен. Пример выдвижения с целью по запасам · `candidate metal 6`.")
    results = []
    for row in reversed(s["history"]):
        event = row.get("governance", {})
        prefix = f'- Смена {row["turn"]} · '
        if term := event.get("term"):
            results.append(prefix + f'{term["election"]} · {term["login"]} · {ENDINGS[term["reason"]]} · '
                           f'{s["resources"][term["resource"]]} {term["initial"]} → {term["final"]} из {term["target"]}')
        if r := event.get("recall"):
            results.append(prefix + f'{r["id"]} · отзыв · {voting.RESULTS[r["state"]]} · за {r["yes"]}, против {r["no"]}')
        if vote := event.get("election"):
            name = vote["candidates"][vote["winner"]]["login"] if vote["winner"] else ""
            results.append(prefix + f'{vote["id"]} · {RESULTS[vote["state"]]} {name}'.rstrip()
                           + f' · явка {vote["cast"]} из {vote["eligible"]}')
    return lines + ([""] + results[:5] if results else [])
