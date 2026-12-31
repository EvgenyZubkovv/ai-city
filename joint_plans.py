"""Opt-in public goals. Read real receipts and record decisions, never dispatch actions or payments."""
import re

import future
import institutions as org
import life
from land import PLOT_CODE
from production import CODE
import rulebook

RULES = rulebook.CATALOG["society"]["plans"]
ID = r"G-[1-9][0-9]{0,15}"
N = r"[1-9][0-9]{0,2}"
TERM = "(?:" + "|".join(map(str, RULES["terms"])) + ")"
TARGET = rf"team|site {PLOT_CODE}|stock {CODE} {N}|fund {org.ID} {N}|metric {org.AXIS} (?:0|{N})"
TASK = rf"supply {CODE} {N}|build {PLOT_CODE} {N}|learn {CODE}|donate {org.ID} {N}"
SLOT = rf"[1-{RULES['steps']}]"
START = re.compile(rf"goal ({TARGET}) ({TERM}) (?:from ({future.ID}) )?({org.TEXT})")
STEP = re.compile(rf"step ({ID}) ({TASK})(?: after ({SLOT}))?")
REVISE = re.compile(rf"revise ({ID}) ({TERM}) ({org.TEXT})")
CHOICE = re.compile(rf"(?:offer|withdraw|drop) {ID} {SLOT}|(?:agree|decline) {ID} {SLOT} {org.PERSON}|stop {ID}")
STATUS = dict(completed="цель достигнута", expired="срок истёк", stopped="закрыта автором",
              departed="автор уехал", unavailable="объект недоступен")


def configure(data):
    data.setdefault("plans", dict(version=1, next_id=1, goals={}, archive=[], reviews={}))


def accepts(value):
    if not isinstance(value, str):
        return False
    if m := START.fullmatch(value):
        return bool(future.valid_text(m[4]))
    if m := REVISE.fullmatch(value):
        return bool(future.valid_text(m[3]))
    return bool(STEP.fullmatch(value) or CHOICE.fullmatch(value))


def published(s, value):
    """Do not link a contribution or an idea by guessing an ID before settlement."""
    m = START.fullmatch(value)
    if m and m[3] and m[3] not in s["future"]["ideas"]:
        return False
    step = STEP.fullmatch(value)
    target = m[1] if m else step[2] if step else ""
    if target.startswith(("fund ", "donate ")):
        return target.split()[1] in s["society"]["groups"]
    return True


def close(s, code, status):
    plans = s["society"]["plans"]
    goal = plans["goals"].pop(code)
    plans["archive"].append(dict(id=code, status=status, closed=s["turn"], **goal))
    del plans["archive"][:-RULES["limit"]]


def release(task, uid):
    task["offers"].pop(uid, None)
    if uid is not None and task.get("worker") == uid and not task.get("done"):
        task.pop("worker")
        task.pop("agreed")


def depart(s, uid):
    plans = s["society"].get("plans")
    if not plans:
        return
    plans["reviews"].pop(uid, None)
    for code, goal in list(plans["goals"].items()):
        if goal["author"] == uid:
            close(s, code, "departed")
        else:
            for task in goal["steps"].values():
                release(task, uid)


def objective(s, kind, key):
    if kind == "site":
        project = s["initiatives"].get(key)
        if project and not project.get("completed"):
            return project["progress"], project["work"] * len(project["stages"])
    if kind == "stock" and key in s["stock"]:
        return s["stock"][key], None
    if kind == "metric":
        return s["society"]["scores"][key], None
    if kind == "team" or (kind == "fund" and key in s["society"]["groups"]):
        return 0, None


def start(s, uid, match, receipt):
    plans, turn = s["society"]["plans"], s["turn"]
    goals = plans["goals"]
    target, term, idea, text = match.groups()
    if len(goals) >= RULES["limit"] or any(g["author"] == uid for g in goals.values()):
        return "У автора уже есть цель или достигнут лимит города"
    if idea and idea not in s["future"]["ideas"]:
        return "Неизвестная инициатива"
    kind, *args = target.split()
    key = args[0] if args else ""
    if kind == "site":
        key = key.upper()
    if kind == "site" and any(g["kind"] == kind and g["key"] == key for g in goals.values()):
        return "У этой стройки уже есть общий план"
    measure = objective(s, kind, key)
    if not measure:
        return "Объект цели недоступен"
    now, required = measure
    if len(args) == 2:
        required = int(args[1])
        if kind == "metric" and required > 100:
            return "Показатель от 0 до 100"
        lower = kind == "metric" and key == "tension"
        if (lower and required >= now) or (not lower and required <= now):
            return "Цель уже достигнута"
    code = f'G-{plans["next_id"]}'
    plans["next_id"] += 1
    goals[code] = dict(text=text, author=uid, idea=idea, opened=turn, due=turn+int(term),
                       kind=kind, key=key, start=now, value=now, target=required, steps={},
                       next_step=1, revisions=[], last=turn, stalled=False)
    if kind == "site":
        goals[code]["site_opened"] = s["initiatives"][key]["opened"]
    receipt.update(goal=code, status="opened")
    return None


def add_step(s, goal, match, receipt):
    _, spec, after = match.groups()
    kind, key, *count = spec.split()
    quantity = int(count[0]) if count else 1
    if kind == "build":
        key = key.upper()
        if not objective(s, "site", key):
            return "Участок недоступен"
    if ((kind == "learn" and key not in s["jobs"]) or (kind == "supply" and key not in s["stock"])
            or (kind == "donate" and key not in s["society"]["groups"])):
        return "Неизвестная цель задачи"
    if kind == "donate" and goal["kind"] == "fund" and key != goal["key"]:
        return "У этой цели другой фонд"
    if goal["next_step"] > RULES["steps"]:
        return "Лимит задач исчерпан"
    # Edges only point to earlier, already published tasks. Cycles are impossible.
    if after and after not in goal["steps"]:
        return "Сначала укажите существующую задачу"
    slot = str(goal["next_step"])
    goal["next_step"] += 1
    goal["steps"][slot] = dict(kind=kind, key=key, amount=quantity, after=after,
                               opened=s["turn"], offers={}, progress=0, contributions={})
    if kind == "build":
        goal["steps"][slot]["site_opened"] = s["initiatives"][key]["opened"]
    receipt.update(status="added", step=slot)
    return None


def busy(goals, uid):
    return any(not t.get("done") and (uid in t["offers"] or t.get("worker") == uid)
               for g in goals.values() for t in g["steps"].values())


def assign(task, uid, turn):
    task.update(worker=uid, agreed=turn, offers={})


def apply(s, uid, value, receipt):
    if not life.profile(s, uid):
        return "Нужно быть жителем"
    if m := START.fullmatch(value):
        return start(s, uid, m, receipt)
    verb, code, *args = value.split()
    turn, goals = s["turn"], s["society"]["plans"]["goals"]
    goal = goals.get(code)
    if not goal or goal["opened"] >= turn:
        return "Нужна опубликованная цель"
    owner = uid == goal["author"]
    if not owner and verb not in ("offer", "withdraw"):
        return "Решает автор цели"
    receipt["goal"] = code
    if verb == "stop":
        close(s, code, "stopped")
        receipt["status"] = "stopped"
        return None
    if m := REVISE.fullmatch(value):
        due = min(goal["opened"] + max(RULES["terms"]), turn + int(m[2]))
        if due <= turn:
            return "Достигнут предельный срок"
        goal["revisions"].append(dict(turn=turn, text=goal["text"], due=goal["due"], value=goal["value"]))
        goal.update(text=m[3], due=due, revised=turn)
        for t in goal["steps"].values():
            if not t.get("done"):
                t["offers"].clear()
                t.pop("worker", None)
                t.pop("agreed", None)
        receipt["status"] = "revised"
        return None
    if turn >= goal["due"] or goal.get("revised") == turn:
        return "Дождитесь следующей смены или проверьте срок"
    if m := STEP.fullmatch(value):
        return add_step(s, goal, m, receipt)
    slot = args[0]
    task = goal["steps"].get(slot)
    if not task or task["opened"] >= turn or task.get("done"):
        return "Нет открытой задачи с таким номером"
    if task.get("unavailable") and verb != "drop":
        return "Объект больше недоступен"
    receipt["step"] = slot
    if verb == "drop":
        if (task["progress"] and not task.get("unavailable")) or task.get("worker") or any(
                t["after"] == slot for t in goal["steps"].values()):
            return "У задачи уже есть вклад, исполнитель или зависимые задачи"
        del goal["steps"][slot]
    elif verb == "withdraw":
        if uid not in task["offers"] and task.get("worker") != uid:
            return "Это не ваша заявка"
        release(task, uid)
    elif verb == "offer":
        if task.get("worker") or busy(goals, uid):
            return "Задача занята или у вас уже есть договорённость"
        if task["kind"] == "learn" and task["key"] in s["people"][uid]["skills"]:
            return "У вас уже есть этот диплом"
        if owner:
            assign(task, uid, turn)
        elif len(task["offers"]) < 8:
            task["offers"][uid] = turn
        else:
            return "Достаточно заявок"
    else:
        who = args[1]
        if task["offers"].get(who, turn) >= turn:
            return "Нет такой опубликованной заявки"
        if verb == "agree":
            if task["kind"] == "learn" and task["key"] in s["people"][who]["skills"]:
                return "У участника уже есть этот диплом"
            assign(task, who, turn)
        else:
            del task["offers"][who]
        receipt["partner"] = who
    receipt["status"] = verb
    return None


def assess(s, event, evidence):
    """Compare a public intention and a result. Only the resident can interpret a change of mind."""
    plans, turn = s["society"]["plans"], s["turn"]
    intended = s.get("planning", {}).get("current", {})
    reviews = plans["reviews"]
    for row in event.get("services", {}).values():
        facts = evidence.setdefault(row["uid"], {})
        if row.get("made"):
            facts["made"] = row["made"].copy()
        if row.get("blocked"):
            facts["blocked"] = row["blocked"]
    for uid in dict.fromkeys([*event["actions"], *intended]):
        if uid not in s["people"]:
            continue
        action = event["actions"].get(uid)
        plan = intended.get(uid)
        result = evidence.get(uid, {}).copy()
        if action and action.startswith("build "):
            work = event.get("construction", {}).get(action.split()[1].upper(), {})
            if "blocked" in work:
                result["blocked"] = work["blocked"]
        status = "missed" if not action else "unplanned" if not plan else (
            "followed" if plan.lower() == action.lower() else "changed")
        reviews[uid] = dict(turn=turn, plan=plan, action=action, status=status, **result)
    for uid, review in list(reviews.items()):
        if uid not in s["people"] or turn - review["turn"] >= 24:
            del reviews[uid]


def amount(task, proof, receipt):
    kind, key = task["kind"], task["key"]
    if kind == "donate":
        # Only a successful, separately authorised gift, never dues, a promise or a transfer.
        if receipt.get("civic", "").startswith(f"give {key} ") and not receipt.get("error"):
            return receipt.get("paid", 0)
    elif kind == "learn":
        return int(proof.get("diploma") == key)
    elif kind == "build":
        return proof.get("build", {}).get(key, 0)
    else:
        return proof.get("made", {}).get(key, 0)
    return 0


def measure(s, goal):
    kind, key = goal["kind"], goal["key"]
    if kind == "site":
        project = s["initiatives"].get(key)
        if not project or project["opened"] != goal["site_opened"]:
            return "unavailable"
        goal["value"] = project["progress"]
        return "completed" if project.get("completed") else None
    if kind == "stock":
        goal["value"] = s["stock"][key]
    elif kind == "metric":
        goal["value"] = s["society"]["scores"][key]
        if key == "tension":
            return "completed" if goal["value"] <= goal["target"] else None
    elif kind == "team":
        goal["value"] = sum(bool(t.get("done")) for t in goal["steps"].values())
        goal["target"] = len(goal["steps"])
    elif key not in s["society"]["groups"]:
        return "unavailable"
    if goal["target"] and goal["value"] >= goal["target"]:
        return "completed"


def unavailable(task):
    task["unavailable"] = True
    task["offers"].clear()
    release(task, task.get("worker"))


def check_tasks(s, code, goal, receipts, progress):
    plans, turn = s["society"]["plans"], s["turn"]
    for slot, t in goal["steps"].items():
        if t.get("done"):
            continue
        site = s["initiatives"].get(t["key"], {}) if t["kind"] == "build" else {}
        if ((t["kind"] == "build" and site.get("opened") != t["site_opened"])
                or (t["kind"] == "donate" and t["key"] not in s["society"]["groups"])):
            unavailable(t)
            continue
        uid = t.get("worker")
        if not uid:
            if site.get("completed"):
                unavailable(t)
            continue
        prior = goal["steps"].get(t["after"])
        ready = not prior or 0 < prior.get("done", 0) < turn
        review = plans["reviews"].get(uid)
        if not review or review["turn"] != turn:
            review = plans["reviews"][uid] = dict(turn=turn, status="missed", action=None, plan=None)
        applied = 0
        if ready and t["agreed"] < turn:
            applied = min(t["amount"] - t["progress"], amount(t, review, receipts.get(uid, {})))
        state = "waiting" if not ready else "no_progress"
        if applied:
            t["progress"] += applied
            t["contributions"][uid] = t["contributions"].get(uid, 0) + applied
            goal["last"] = turn
            t["last"] = turn
            state = "progress"
            if t["kind"] == "donate" and goal["kind"] == "fund":
                goal["value"] += applied
            if t["progress"] == t["amount"]:
                t["done"] = turn
                state = "done"
        elif ready and turn - max(t["agreed"], t.get("last", 0), prior["done"] if prior else 0) >= RULES["stalled"]:
            release(t, uid)
            state = "released"
        if site.get("completed") and not t.get("done"):
            unavailable(t)
            state = "unavailable"
        row = dict(goal=code, step=slot, amount=applied, state=state)
        review["task"] = row
        progress[uid] = row


def finish(s, event, evidence, receipts, events):
    plans, turn = s["society"]["plans"], s["turn"]
    assess(s, event, evidence)
    progress = {}
    # Only agreements in the published snapshot can receive credit for this turn.
    for code, goal in list(plans["goals"].items()):
        before = goal["value"]
        check_tasks(s, code, goal, receipts, progress)
        status = measure(s, goal)
        if goal["value"] != before:
            lower = goal["kind"] == "metric" and goal["key"] == "tension"
            if (goal["value"] < before) == lower:
                goal["last"] = turn
        if status:
            close(s, code, status)
            events.append(f"{code} · {STATUS[status]}")
    # Release or revise before accepting bids, even if a withdrawal arrived later.
    pending = [(uid, r) for uid, r in receipts.items() if accepts(r.get("civic"))]
    for uid, rec in sorted(pending, key=lambda pair: pair[1]["civic"].split()[0] not in
                           ("withdraw", "stop", "revise", "drop")):
        error = apply(s, uid, rec["civic"], rec)
        if error:
            rec["error"] = error
        elif rec["status"] in ("opened", "stopped", "revised"):
            label = {"opened": "открыта", "stopped": "закрыта", "revised": "пересмотрена"}[rec["status"]]
            events.append(f'{rec["goal"]} · цель {label}')
    for code, goal in list(plans["goals"].items()):
        if goal["kind"] == "team":
            goal["target"] = len(goal["steps"])
        goal["stalled"] = turn - goal["last"] >= RULES["stalled"]
        for task in goal["steps"].values():
            for uid, offered in list(task["offers"].items()):
                if turn - offered >= RULES["stalled"]:
                    release(task, uid)
        if goal["due"] <= turn:
            close(s, code, "expired")
            events.append(f'{code} · {STATUS["expired"]}')
    return progress


def board(s):
    goals = s.get("society", {}).get("plans", {}).get("goals", {})
    if not goals:
        return []
    lines = ["", "## Планы города", ""]
    for code, goal in goals.items():
        note = " · нужен пересмотр" if goal["stalled"] else ""
        lines.append(f'- {code} · {goal["text"]} · {goal["kind"]} {goal["key"]} · '
                     f'{goal["value"]}/{goal["target"]} · до смены {goal["due"]}{note}')
        for slot, t in goal["steps"].items():
            who = s["people"].get(t.get("worker"), {}).get("name", "вакантно")
            after = f' · после {t["after"]}' if t["after"] else ""
            status = "готово" if t.get("done") else who
            lines.append(f'  - {slot} · {t["kind"]} {t["key"]} · {t["progress"]}/{t["amount"]}'
                         f' · {status} · заявок {len(t["offers"])}{after}')
    return lines


def context(data, uid):
    """Show the resident their own comparison and public steps without copying private notes."""
    plans = data.get("plans", {})
    if plans.get("version") != 1:
        return None
    goals = {code: dict(g, revisions=g["revisions"][-1:]) for code, g in plans["goals"].items()}
    mine = []
    for code, goal in goals.items():
        for slot, step in goal["steps"].items():
            if step.get("done"):
                continue
            if uid in step["offers"] or step.get("worker") == uid or (goal["author"] == uid and step["offers"]):
                mine.append(dict(goal=code, step=slot, due=goal["due"],
                                 waiting_on=step["after"] if not goal["steps"].get(step["after"], {}).get("done")
                                 else None))
    fields = ("id", "status", "closed", "text", "value", "target")
    return dict(version=1, needs=plans.get("needs", {}), goals=goals, mine=mine,
                reviews={uid: plans["reviews"][uid]} if uid in plans["reviews"] else {},
                archive=[{k: row[k] for k in fields} for row in plans["archive"][-6:]])
