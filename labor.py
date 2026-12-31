"""Voluntary second qualifications, limited mandates and fixed-term employment."""
import re

import media
from production import CODE

NUMBER = r"[1-9][0-9]{0,8}"
PLAN = rf"(?:train|practice) {CODE}|shift J-{NUMBER}"
COMMANDS = (rf"{PLAN}|delegate [1-9][0-9]{{0,19}} [34] (?:6|12|24)|(?:manage|revoke) M-{NUMBER}"
            rf"|vacancy {CODE} {CODE} [345] (?:3|6|12)|(?:takejob|endjob) J-{NUMBER}")
ADMIN = ("delegate ", "manage ", "revoke ", "vacancy ", "takejob ", "endjob ")
LIMIT = 48
WAIT = 3
GROSS = 5


def configure(s):
    s.setdefault("labor", dict(version=1, lessons={}, managers={}, jobs={}, next_job=1,
                               next_manager=1, duties={}, archive=[]))


def reserved(s, key):
    return sum(j["firm"] == key for j in s.get("labor", {}).get("jobs", {}).values())


def booked(s, key):
    return any(d.get("firm") == key for d in s.get("labor", {}).get("duties", {}).values())


def available(s, key):
    return (s["firms"][key]["size"] - reserved(s, key)
            - sum(p["firm"] == key for p in s["people"].values()))


def active(s, row):
    return bool(row and row.get("starts", s["turn"] + 1) <= s["turn"] <= row["until"])


def mandate(s, key):
    return next((v for v in s["labor"]["managers"].values() if v["firm"] == key), None)


def end(s, row, reason):
    data = s["labor"]
    code = row["id"]
    if code.startswith("M-"):
        del data["managers"][code]
        for job in list(data["jobs"].values()):
            if job.get("mandate") == code and not job.get("worker"):
                end(s, job, "revoked")
    else:
        del data["jobs"][code]
    data["archive"].append(dict(row, ended=s["turn"], reason=reason))
    del data["archive"][:-24]


def cancel(s, *, uid=None, firm=None):
    data = s.get("labor")
    if not data:
        return
    if uid:
        data["lessons"].pop(uid, None)
    for row in list(data["managers"].values()):
        if row["firm"] == firm or row["manager"] == uid:
            end(s, row, "closed" if firm else "left")
    for job in list(data["jobs"].values()):
        if job["firm"] == firm or (uid and job.get("worker") == uid):
            end(s, job, "closed" if firm else "left")


def offer(s, owner, who, limit, term):
    data, person = s["labor"], s["people"].get(who)
    if (not owner or not person or person["local"] or person["level"] < 2
            or s["firms"][owner]["owner"] == who or mandate(s, owner)
            or len(data["managers"]) >= LIMIT):
        return
    code = f'M-{data["next_manager"]}'
    data["next_manager"] += 1
    data["managers"][code] = dict(id=code, firm=owner, manager=who, cap=int(limit), term=int(term),
                                  posted=s["turn"], until=s["turn"] + WAIT)
    return f"{code} · приглашение управлять {owner}"


def manage(s, uid, owner, verb, code):
    data = s["labor"]
    row = data["managers"].get(code)
    if not row or (uid != row["manager"] and owner != row["firm"]):
        return
    if verb == "revoke":
        end(s, row, "revoked")
        return f"{code} · полномочия сняты"
    if (uid != row["manager"] or "starts" in row or not row["posted"] < s["turn"] <= row["until"]
            or any(m["manager"] == uid and "starts" in m for m in data["managers"].values())
            or any(j["firm"] == row["firm"] and j.get("worker") == uid for j in data["jobs"].values())):
        return
    row.update(starts=s["turn"] + 1, until=s["turn"] + row["term"])
    return f'{code} · управление {row["firm"]} со следующей смены'


def post(s, uid, owner, key, role, wage, term):
    data = s["labor"]
    if (key not in s["firms"] or available(s, key) <= 0 or role not in s["jobs"]
            or media.producer(s, role) or len(data["jobs"]) >= LIMIT):
        return
    manager = mandate(s, key)
    if owner != key and not (active(s, manager) and manager["manager"] == uid
                             and s["turn"] < manager["until"] and int(wage) <= manager["cap"]):
        return
    code = f'J-{data["next_job"]}'
    data["next_job"] += 1
    job = data["jobs"][code] = dict(id=code, firm=key, issuer=uid, role=role, wage=int(wage), term=int(term),
                                    posted=s["turn"], until=s["turn"] + WAIT, paid=0)
    if owner != key:
        job.update(mandate=manager["id"], until=min(job["until"], manager["until"]))
    return f'{code} · {key} · {s["jobs"][role]} за {wage} мон.'


def contract(s, p, uid, owner, verb, code):
    data = s["labor"]
    job = data["jobs"].get(code)
    if not job or s["turn"] > job["until"]:
        return
    key, role = job["firm"], job["role"]
    worker = job.get("worker")
    if verb == "endjob":
        allowed = owner == key or uid == worker or (not worker and uid == job["issuer"])
        if not allowed or any(d.get("job") == code for d in data["duties"].values()):
            return
        end(s, job, "ended")
        return f"{code} · договор или вакансия сняты"
    if role not in p["skills"]:
        return
    if verb == "takejob":
        manager = mandate(s, key)
        if (worker or job["posted"] >= s["turn"] or p["firm"] == key or owner == key or uid == job["issuer"]
                or (manager and "starts" in manager and manager["manager"] == uid)
                or any(j.get("worker") == uid for j in data["jobs"].values())):
            return
        job.update(worker=uid, starts=s["turn"] + 1, until=s["turn"] + job["term"])
        return f"{code} · договор с {key} со следующей смены"
    if uid == worker and active(s, job):
        data["duties"][uid] = dict(kind="shift", role=role, job=code, firm=key)
        return f"{code} · работа в {key}"


def order(s, uid, p, cmd, owner):
    if p["local"] or "labor" not in s or not re.fullmatch(COMMANDS, cmd):
        return
    verb, *args = cmd.split()
    if p["level"] < 2 and verb not in ("revoke", "endjob"):
        return
    if verb == "delegate":
        return offer(s, owner, *args)
    if verb in ("manage", "revoke"):
        return manage(s, uid, owner, verb, *args)
    if verb == "vacancy":
        return post(s, uid, owner, *args)
    if verb in ("takejob", "endjob", "shift"):
        return contract(s, p, uid, owner, verb, *args)
    role = args[0]
    if role not in s["jobs"] or role == p["role"] or (role in p["skills"]) != (verb == "practice"):
        return
    s["labor"]["duties"][uid] = dict(kind=verb, role=role)
    title = "Занятие" if verb == "train" else "Практика"
    return f'{title} · {s["jobs"][role]}'


def begin(s, projection):
    """Use one ordinary production/mentoring pass with temporary assignments."""
    saved = {}
    data = s.get("labor", {})
    for uid, duty in data.get("duties", {}).items():
        p = s["people"][uid]
        saved[uid] = {k: p[k] for k in ("role", "level", "firm", "staff")}
        role = duty["role"]
        level = data["lessons"].get(uid, {}).get(role, 0) if duty["kind"] == "train" else 2
        p.update(role=role, level=level, firm=duty.get("firm", ""), staff="job" in duty)
        if projection and uid in projection.rows:
            projection.rows[uid]["role"] = role
            if level < 2:
                projection.rows[uid]["student"] = True
    return saved


def pay(s, uid, p, firm):
    data = s["labor"]
    duty = data["duties"][uid]
    job = data["jobs"][duty["job"]]
    manager = data["managers"].get(job.get("mandate"))
    fee = int(active(s, manager))
    dividend = GROSS - job["wage"] - fee
    firm["revenue"] += GROSS
    firm["dividends"] += dividend
    p["coins"] += job["wage"]
    s["people"][firm["owner"]]["coins"] += dividend
    if fee:
        s["people"][manager["manager"]]["coins"] += fee
    job["paid"] += 1
    duty.update(wage=job["wage"], dividend=dividend, fee=fee, owner=firm["owner"])
    if fee:
        duty["manager"] = manager["manager"]


def finish(s, saved, worked):
    data = s.get("labor")
    if not data:
        return {}
    duties, lessons = data["duties"], data["lessons"]
    for uid, previous in saved.items():
        p, duty = s["people"][uid], duties[uid]
        if duty["kind"] == "train":
            duty["level"] = p["level"]
            if p["level"] < 2:
                lessons.setdefault(uid, {})[p["role"]] = p["level"]
        else:
            duty["worked"] = bool(worked.get(uid) or media.producer(s, duty["role"]))
        p.update(previous)
    for uid, courses in list(lessons.items()):
        for role in list(courses):
            if role in s["people"][uid]["skills"]:
                del courses[role]
        if not courses:
            del lessons[uid]
    data["duties"] = {}
    for table in ("managers", "jobs"):
        for row in list(data[table].values()):
            if row["until"] <= s["turn"]:
                end(s, row, "expired")
    return duties


def board(s):
    data = s.get("labor")
    if not data:
        return []
    lines = ["", "### Биржа труда", "",
             "Второй диплом · два занятия `train КОД`. Одна смена по нему · `practice КОД`. "
             "Основное место сохраняется."]
    for row in data["managers"].values():
        state = "управляет с " + str(row["starts"]) if "starts" in row else "приглашение"
        lines.append(f'- {row["id"]} · {row["firm"]} · {row["manager"]} · {state} до {row["until"]} '
                     f'· ставка до {row["cap"]}')
    for row in data["jobs"].values():
        state = f'договор с {row["worker"]}' if "worker" in row else "вакансия"
        lines.append(f'- {row["id"]} · {row["firm"]} · {row["role"]} · {row["wage"]} мон. за результат '
                     f'· {row["term"]} смен · {state} до {row["until"]}')
    for key, item in data["analysis"]["choices"].items():
        ways = [f'{o["role"]} × {o["batch"]} · активных {o["available"]} · уроков {o["lessons"]}'
                for o in item["production"]]
        trade = item.get("trade")
        if trade:
            status = ", ".join(trade["ports"]) or trade.get("build", {}).get("command", "нет свободного порта")
            ways.append(f'ввоз × {trade["batch"]} · {status}')
        if "workshop" in item:
            ways.append("проект `" + item["workshop"]["command"] + "`")
        if ways:
            lines.append(f'- {s["resources"][key]} · ' + " / ".join(ways))
    return lines
