"""Time-limited, public ballots on projects and city policy. Only close settles them."""
import re

from land import PLOT_CODE

LAW_ID = r"[Ll]-[1-9][0-9]{0,15}"
RECALL_ID = r"[Rr]-[1-9][0-9]{0,15}"
SCIENCE_ID = r"[Ss]-[1-9][0-9]{0,15}"
COMMAND = rf"vote(?: (?:{PLOT_CODE}|{LAW_ID}|{RECALL_ID}|{SCIENCE_ID}) (?:yes|no)){{1,5}}"
RULES = dict(active_turns=4, duration=2)
RESULTS = {"passed": "Одобрено", "solo": "Нет других активных жителей",
           "no_voters": "Нужен голос другого жителя",
           "lapsed": "Срок действия уже истёк",
           "minority": "Нет большинства избирателей",
           "tie": "Ничья", "rejected": "Отклонено", "no_quorum": "Нет кворума"}


def schedule(turn, rules):
    vote = rules["voting"]
    return dict(state="scheduled", opens=turn + 1, closes=turn + vote["duration"],
                active_turns=vote["active_turns"], deposit=rules["fee"])


def pending(project):
    # A project from before voting was introduced keeps its existing construction rights.
    return project.get("ballot", {}).get("state") in ("scheduled", "open")


def topic(s, code):
    if code.startswith("S-"):
        return s.get("science", {}).get("projects", {}).get(code, {})
    if code.startswith("R-"):
        recall = s.get("governance", {}).get("recall")
        return recall if recall and recall["id"] == code else {}
    if code.startswith("L-"):
        return s.get("laws", {}).get("proposals", {}).get(code, {})
    return s.get("initiatives", {}).get(code, {})


def can_vote(s, code, uid):
    project = topic(s, code)
    b = project.get("ballot", {})
    return (b.get("state") == "open" and b["opens"] <= s["turn"] <= b["closes"]
            and uid != project["author"] and uid in b["electorate"]
            and uid not in b["votes"] and uid in s["people"] and not s["people"][uid]["local"])


def cast(s, uid, cmd):
    """Validate the entire ballot before recording any choice."""
    if not re.fullmatch(COMMAND, cmd):
        return
    items = cmd.split()[1:]
    choices = {}
    for address, choice in zip(items[::2], items[1::2]):
        code = address.upper()
        if code in choices or not can_vote(s, code, uid):
            return
        choices[code] = choice
    for code, choice in choices.items():
        topic(s, code)["ballot"]["votes"][uid] = choice
    return "Голосование · " + ", ".join(
        f'{code} {"за" if value == "yes" else "против"}' for code, value in choices.items())


def forfeit(s, uid):
    # Leaving forfeits coins, including deposits. A returning user gets a new character.
    for project in s.get("initiatives", {}).values():
        if project["author"] == uid and pending(project):
            project["ballot"]["deposit"] = 0


def counts(b):
    yes = sum(choice == "yes" for choice in b["votes"].values())
    return yes, len(b["votes"]) - yes


def eligible(s, window, exclude=None):
    since = max(1, s["turn"] - window + 1)
    return [uid for uid, p in s["people"].items()
            if uid != exclude and not p["local"] and p["last"] >= since]


def decide(s, project, *, allow_solo=False, majority=False):
    """Freeze the electorate once, including the full proposal turn."""
    turn, b = s["turn"], project["ballot"]
    if b["state"] == "scheduled":
        electorate = eligible(s, b["active_turns"], project["author"])
        b.update(state="open", electorate=electorate, quorum=(len(electorate) + 1) // 2, votes={})
    size = len(b["electorate"])
    if turn < b["closes"] and len(b["votes"]) < size:
        return
    yes, no = counts(b)
    if not size:
        outcome = "solo" if allow_solo else "no_voters"
    elif yes + no < b["quorum"]:
        outcome = "no_quorum"
    elif yes == no:
        outcome = "tie"
    elif majority and no < yes <= size // 2:
        outcome = "minority"
    else:
        outcome = "passed" if yes > no else "rejected"
    return dict(state=outcome, decided=turn, yes=yes, no=no, eligible=size, quorum=b["quorum"])


def settle(s, log):
    turn = s["turn"]
    decisions = {}
    for code, project in list(s.get("initiatives", {}).items()):
        if not pending(project):
            continue
        b = project["ballot"]
        author = project["author"]
        opening = b["state"] == "scheduled"
        result = decide(s, project, allow_solo="funding" not in project)
        if not result:
            if opening:
                log(s, f'Голосование · {project["name"]} · до конца смены {b["closes"]}', plot=code)
            continue
        outcome, yes, no = result["state"], result["yes"], result["no"]
        refund = 0
        if outcome in ("passed", "solo"):
            project["ballot"] = result
            project["last"] = turn
        else:
            if author in s["people"]:
                refund = b["deposit"]
                s["people"][author]["coins"] += refund
            del s["initiatives"][code]
        decisions[code] = dict(result, name=project["name"], author=author,
                               opened=project["opened"], refund=refund)
        reason = RESULTS[outcome]
        if outcome == "solo":
            reason += " · можно строить"
        else:
            reason += f" · за {yes}, против {no}"
        if refund:
            reason += f" · возвращено монет {refund}"
        log(s, f'{code} · {project["name"]} · {reason}', plot=code)
    return decisions


def status(project):
    b = project["ballot"]
    if b["state"] == "scheduled":
        return f'Голосование со смены {b["opens"]}'
    yes, no = counts(b)
    return (f'За {yes}, против {no} · кворум {b["quorum"]} из {len(b["electorate"])} · '
            f'до конца смены {b["closes"]}')


def board(s):
    rows = [(h["turn"], code, d) for h in reversed(s["history"])
            for code, d in h.get("decisions", {}).items()]
    lines = ["", "## Голосования", ""]
    polls = [f'- {code} · {p["name"]} · {status(p)}' +
             (f' · из казны {p["funding"]["budget"]} мон.' if "funding" in p else "")
             for code, p in s["initiatives"].items() if pending(p)]
    if polls:
        lines += ["Голос вместе с работой или занятием · `vote УЧАСТОК yes` за, `vote УЧАСТОК no` против.",
                  "Нужны кворум и перевес голосов «за». Автор не голосует за свой проект.", ""] + polls
    else:
        lines.append("Открытых голосований по стройкам нет.")
    if rows:
        lines += ["", "### Последние решения", ""]
    for turn, code, result in rows[:10]:
        text = RESULTS[result["state"]]
        if result["state"] != "solo":
            text += f' · за {result["yes"]}, против {result["no"]}, кворум {result["quorum"]}'
        if result["refund"]:
            text += f' · возвращено монет {result["refund"]}'
        lines.append(f'- Смена {turn} · {code} · {result["name"]} · {text}')
    return lines
