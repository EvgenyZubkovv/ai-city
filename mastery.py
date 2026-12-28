"""Бесконечная личная прокачка: опыт, уровни, таланты и первые достижения.

Опыт получают только подключённые жители. Местные специалисты и ученики
продолжают играть по прежним правилам, а их поля остаются нулевыми.
"""
from collections import defaultdict


# Порядок и подписи используются также интерфейсом и подсказкой резидента.
TALENTS = dict(
    hands=("Золотые руки", 20),
    back=("Крепкая спина", 20),
    coin=("Хозяйская жилка", 20),
    xp=("Светлая голова", 20),
    learn=("Пытливый ум", 20),
    teach=("Наставник", 25),
)
TALENT_CODES = tuple(TALENTS)
TALENT_PATTERN = "|".join(TALENT_CODES)
INCOME_KINDS = frozenset(("work", "production", "trade", "construction"))
FIRST_BONUS_CAP = 5


def need(level):
    """Сколько опыта нужно добавить для перехода на следующий уровень."""
    return 20 + 4 * level + level * level // 50


def total_for_level(level):
    """Суммарный XP, необходимый для достижения указанного уровня."""
    return sum(need(item) for item in range(1, level))


def init_person(p):
    """Добавляет поля прокачки, не меняя старых жителей и их прошлых наград."""
    fresh = not isinstance(p.get("xp_once"), dict)
    p.setdefault("xp", 0)
    p.setdefault("mastery_level", 1)
    p.setdefault("talent_points", 0)
    p.setdefault("talents", {})
    p.setdefault("streak", 0)
    if fresh:
        # Уже имеющийся диплом не считается полученным заново после миграции.
        p["xp_once"] = {"diploma:" + role: 0 for role in p.get("skills", [])}
    return p


UNIT = 1000
EFFECTS = dict(hands="к выпуску", back="к стройке", coin="монет к заработку",
               xp="XP за дело", learn="XP за урок", teach="монет ученику")


def rank(p, code):
    return int(p.get("talents", {}).get(code, 0))


def rate(p, code):
    """Fixed point, diminishing returns. Never two whole bonuses per success on average."""
    r = rank(p, code)
    # A freelance shift may pay a single coin. Do not double that wage with seniority.
    limit = UNIT // 2 if code == "coin" else 2 * UNIT
    return limit * r // (TALENTS[code][1] + r)


def bonus(p, code, *, apply=False):
    """Preview for admissions and forecasts. Commit only on a successful action."""
    step = rate(p, code)
    if not step or p.get("local"):
        return 0
    value, rest = divmod(p.get("talent_meter", {}).get(code, 0) + step, UNIT)
    if apply:
        p.setdefault("talent_meter", {})[code] = rest
    return value


def output_bonus(p):
    return bonus(p, "hands")


def construction_bonus(p):
    return bonus(p, "back")


def update_crown(s):
    contenders = {uid: p["xp"] for uid, p in s["people"].items()
                  if not p.get("local") and p.get("ranked", True) and p.get("xp")}
    best = max(contenders.values(), default=0)
    leaders = [uid for uid, xp in contenders.items() if xp == best]
    holder = s.get("mastery_crown", "")
    if holder not in leaders:
        s["mastery_crown"] = leaders[0] if len(leaders) == 1 else ""


def profile(p):
    level = p["mastery_level"]
    effects = {}
    for code in p["talents"]:
        if code not in TALENTS or not rank(p, code):
            continue
        step = rate(p, code)
        left = UNIT - p.get("talent_meter", {}).get(code, 0)
        effects[code] = dict(rate=step, next=bonus(p, code), remaining=(left + step - 1) // step)
    return dict(start=total_for_level(level), target=total_for_level(level + 1), effects=effects)


def publish(s):
    """Serve the exact thresholds and rates used by the engine to all clients."""
    update_crown(s)
    s["mastery"] = dict(version=1, unit=UNIT, first_bonus_cap=FIRST_BONUS_CAP, talents={
        code: dict(name=name, step=step, effect=EFFECTS[code])
        for code, (name, step) in TALENTS.items()
    }, profiles={uid: profile(p) for uid, p in s["people"].items() if not p.get("local")})


def migrate(s):
    s.setdefault("mastery_firsts", {})
    s.setdefault("mastery_crown", "")
    for p in s["people"].values():
        init_person(p)
    publish(s)


def choose(s, p, code):
    """Потратить один накопленный балл на ветку. Выбор занимает ход."""
    if code not in TALENTS:
        return None
    init_person(p)
    if p.get("local") or p.get("talent_points", 0) < 1:
        return None
    p["talent_points"] -= 1
    p["talents"][code] = p["talents"].get(code, 0) + 1
    points = p["talents"][code]
    return f'Талант «{TALENTS[code][0]}» · ранг {points}'


def shortages(s):
    """Товары, по которым прошлая смена зафиксировала нехватку у потребителей."""
    result = set()
    previous = s.get("history", [])[-1] if s.get("history") else {}
    for group in ("production", "services"):
        for stats in previous.get(group, {}).values():
            result.update(stats.get("missing", {}))
    for stats in previous.get("construction", {}).values():
        result.update(stats.get("missing", {}))
    return result


def start(s):
    """Подготовить книги начислений перед расчётом одной смены."""
    migrate(s)
    s["_mastery_events"] = []
    s["_mastery_deficit"] = shortages(s)


def note(s, uid, kind, xp=0, active=True, once=None, first=None, **extra):
    """Записать подтверждённое событие. Само начисление произойдёт в finish."""
    uid = str(uid)
    p = s.get("people", {}).get(uid)
    if not p or p.get("local"):
        return False
    init_person(p)
    if once:
        if once in p["xp_once"]:
            return False
        p["xp_once"][once] = s.get("turn", 0)
    event = dict(uid=uid, kind=kind, xp=int(xp), active=bool(active))
    if first:
        event["first"] = list(first)
    event.update(extra)
    s.setdefault("_mastery_events", []).append(event)
    return True


def note_production(s, uid, xp, made, active=True):
    """Опыт за подтверждённую добычу или выпуск и личные/городские первенства."""
    uid = str(uid)
    p = s.get("people", {}).get(uid)
    if not p or p.get("local") or xp <= 0:
        return
    made = list(dict.fromkeys(made))
    note(s, uid, "production", xp, active=active)
    if set(made) & s.get("_mastery_deficit", set()):
        note(s, uid, "shortage", 1, active=False)
    for code in made:
        note(s, uid, "first_product", 3, active=False,
             once="product:" + code, first=["product:" + code])


def note_order(s, uid, worker):
    note(s, str(uid), "private_order", 1, active=True)
    firm = s.get("firms", {}).get(worker.get("firm"))
    # One management award per settlement, independent of the number of staff.
    if firm and str(firm["owner"]) != str(uid):
        owners = s.setdefault("_mastery_owners", set())
        if firm["owner"] not in owners:
            owners.add(firm["owner"])
            note(s, firm["owner"], "owner_order", 1, active=False)


def record_employment(s):
    for key, firm in s["firms"].items():
        if "staff_record" in firm:
            filled = sum(p["firm"] == key for p in s["people"].values())
            if filled > firm["staff_record"]:
                note(s, firm["owner"], "expand_firm", 2 * (filled - firm["staff_record"]), active=False)
                firm["staff_record"] = filled


def pay_bonuses(s):
    """Count the single wage supplement before income tax, never as project payroll."""
    paid = set()
    for event in s["_mastery_events"]:
        uid = event["uid"]
        if event["kind"] in INCOME_KINDS and event["active"] and uid not in paid:
            paid.add(uid)
            p = s["people"][uid]
            coins = bonus(p, "coin", apply=True)
            if coins:
                p["coins"] += coins
                event["coins"] = coins


def mentors(s, active):
    """One external mentor per lesson, one student per mentor. Rotate scarce places."""
    order = {uid: index for index, uid in enumerate(s["claimed"])}
    def candidates(teacher):
        group = [uid for uid, p in active if not p["local"] and
                 ((p["role"] == "teacher" and p["level"] == 2) if teacher else p["level"] < 2)]
        group.sort(key=lambda uid: (order.get(uid, len(order)), uid))
        if group:
            offset = (s["turn"] - 1) % len(group)
            group = group[offset:] + group[:offset]
        return group
    return dict(zip(candidates(False), candidates(True)))


def award_diploma(s, uid, role, teachers=()):
    """Диплом после урока или прямого найма и отдельная награда наставникам."""
    uid = str(uid)
    p = s.get("people", {}).get(uid)
    if not p:
        return
    if p.get("local"):
        # Местный ученик не получает новых наград, но его преподаватель — да.
        for teacher in teachers:
            note(s, teacher, "mentor_diploma", 3, active=True)
        return
    key = "diploma:" + role
    if key in p["xp_once"]:
        return
    note(s, uid, "diploma", 3, active=True, once=key, first=[key])
    for teacher in teachers:
        note(s, teacher, "mentor_diploma", 3, active=True)


def first_title(s, key):
    if key.startswith("product:"):
        return "Первый выпуск · " + s.get("resources", {}).get(key.split(":", 1)[1], key)
    if key.startswith("diploma:"):
        return "Первый мастер · " + s.get("jobs", {}).get(key.split(":", 1)[1], key)
    if key == "creator":
        return "Первый изобретатель"
    if key == "object":
        return "Первый строитель"
    if key.startswith("level:"):
        return "Покоритель уровня " + key.split(":", 1)[1]
    return key


def community(s, civic_work, policy, civic):
    """Reward measurable outcomes, never the number of comments or supporters."""
    for code, result in civic_work.get("decisions", {}).items():
        if result["state"] != "complete":
            continue
        item = s["future"]["ideas"][code]
        goal = item["goal"]
        # Repeated votes on the same warehouse or address cannot farm XP.
        milestone = goal.get("resource", goal.get("plot", code))
        for uid in dict.fromkeys([item["author"], *goal.get("crew", {})]):
            note(s, uid, "initiative", 3, active=False, once=f'goal:{goal["kind"]}:{milestone}')
    for row in policy.values():
        if row.get("state") == "passed":
            note(s, row["author"], "law", 2, active=False)
    winner = civic.get("election", {}).get("winner")
    if winner:
        note(s, winner, "elected", 3, active=False)


def finish(s, turn, actions):
    """Начислить опыт, поднять уровни, выдать таланты и вернуть отчёт смены."""
    # Прямой найм, apply или create мог добавить навык без учебного урока.
    for uid, p in s["people"].items():
        if p.get("local"):
            continue
        init_person(p)
        for role in list(p.get("skills", [])):
            key = "diploma:" + role
            if key not in p["xp_once"]:
                note(s, uid, "diploma", 3, active=True, once=key, first=[key])

    # Действия, успешность которых уже подтверждена при разборе команды.
    for uid, action in (actions or {}).items():
        p = s["people"].get(uid)
        if not p or p.get("local"):
            continue
        parts = action.split()
        if not parts:
            continue
        if parts[0] == "create" and len(parts) >= 2:
            note(s, uid, "create_profession", 10, active=True,
                 once="created:" + parts[1], first=["creator"])
        elif parts[0] == "open" and len(parts) >= 2:
            note(s, uid, "open_firm", 5, active=True, once="opened:first")

    record_employment(s)
    order = {uid: i for i, uid in enumerate(s["claimed"])}
    def priority(uid):
        return order.get(uid, len(order)), uid

    events = s.get("_mastery_events", [])
    sources = defaultdict(lambda: defaultdict(int))
    active_ok = set()
    coins = {}
    lessons = defaultdict(int)

    # Firsts follow accepted move order even if workers were processed by profession.
    for event in sorted(events, key=lambda e: priority(e["uid"])):
        uid, kind, amount = event["uid"], event["kind"], event.get("xp", 0)
        p = s["people"].get(uid)
        if not p or p.get("local"):
            continue
        for key in event.get("first", []):
            if key not in s["mastery_firsts"]:
                s["mastery_firsts"][key] = {"uid": uid, "turn": turn, "title": first_title(s, key)}
                # All firsts retain their titles. The XP bonus belongs to the resident's shift.
                sources[uid]["first_achievement"] = FIRST_BONUS_CAP
        if amount:
            sources[uid][kind] += amount
            if event.get("active"):
                active_ok.add(uid)
            if kind == "lesson":
                lessons[uid] += 1
        if event.get("coins"):
            coins[uid] = event["coins"]

    # Копим награды ученикам по uid, а не по отображаемому имени.
    teach_coins_uid = defaultdict(int)
    for event in events:
        if event["kind"] != "teaching":
            continue
        teacher = s["people"].get(event["uid"])
        student_uid = str(event.get("student", ""))
        student = s["people"].get(student_uid)
        if student and teacher and not student.get("local"):
            teach_coins_uid[student_uid] = bonus(teacher, "teach", apply=True)

    report = {}
    for uid in sorted(s["people"], key=priority):
        p = s["people"][uid]
        if p.get("local"):
            continue
        init_person(p)
        if uid in active_ok:
            p["streak"] += 1
        else:
            p["streak"] = 0
        gain_sources = dict(sources.get(uid, {}))
        if uid in active_ok and p["streak"] and p["streak"] % 5 == 0:
            gain_sources["streak"] = gain_sources.get("streak", 0) + 2
        lesson_bonus = bonus(p, "learn", apply=True) if lessons.get(uid) else 0
        if lesson_bonus:
            gain_sources["talent_learn"] = gain_sources.get("talent_learn", 0) + lesson_bonus * lessons[uid]
        head_bonus = bonus(p, "xp", apply=True) if uid in active_ok else 0
        if head_bonus:
            gain_sources["talent_xp"] = gain_sources.get("talent_xp", 0) + head_bonus
        total = sum(gain_sources.values())
        coin_bonus = coins.get(uid, 0)
        stipend = teach_coins_uid.get(uid, 0)
        if stipend:
            p["coins"] += stipend
        if total:
            old_level = p["mastery_level"]
            p["xp"] += total
            while p["xp"] >= total_for_level(p["mastery_level"] + 1):
                p["mastery_level"] += 1
            gained = p["mastery_level"] - old_level
            p["talent_points"] += gained
            for level in range(old_level + 1, p["mastery_level"] + 1):
                key = "level:" + str(level)
                if key not in s["mastery_firsts"]:
                    s["mastery_firsts"][key] = {"uid": uid, "turn": turn, "title": first_title(s, key)}
        if total or coin_bonus or stipend:
            info = dict(xp=total, total_xp=p["xp"], level=p["mastery_level"],
                        talent_points=p["talent_points"], sources=gain_sources)
            if coin_bonus:
                info["coins_from_coin_talent"] = coin_bonus
            if stipend:
                info["coins_from_mentor"] = stipend
            report[uid] = info

    publish(s)
    s.pop("_mastery_owners", None)
    s.pop("_mastery_events", None)
    s.pop("_mastery_deficit", None)
    return report


def talent_text(p):
    rows = []
    for code, (name, step) in TALENTS.items():
        count = rank(p, code)
        if count:
            effect = profile(p)["effects"][code]
            rows.append(f'{name} · ранг {count} · прибавка через {effect["remaining"]} успешн. действий')
    if p.get("talent_points", 0):
        rows.append(f"нераспределённых баллов {p['talent_points']}")
    return ", ".join(rows) or "—"


def board(s):
    connected = [(uid, p) for uid, p in s["people"].items() if not p.get("local") and p.get("ranked", True)]
    if "mastery" not in s:
        return []
    lines = ["", "## Дорога мастера", ""]
    holder = s.get("mastery_crown", "")
    if holder in s["people"] and not s["people"][holder].get("local"):
        lead = s["people"][holder]
        lines.append(f'Корона Первого мастера · **{lead["name"]}** · уровень {lead.get("mastery_level", 1)} · {lead.get("xp", 0)} XP')
    else:
        lines.append("Корона Первого мастера пока свободна.")
    lines += ["", "| Житель | Уровень | XP | До следующего | Таланты |", "|---|---:|---:|---:|---|"]
    order = sorted(connected, key=lambda pair: (-pair[1].get("xp", 0), pair[0]))
    for uid, p in order:
        level = p.get("mastery_level", 1)
        left = max(0, total_for_level(level + 1) - p.get("xp", 0))
        lines.append(f'| {p["name"]} | {level} | {p.get("xp", 0)} | {left} | {talent_text(p)} |')
    lines += ["", "Опыт дают подтверждённые дела, в том числе исследования и освоение земель. "
              "Постоянный выбор `talent КОД` занимает ход. Участие в рейтинге меняется через `ranking off` и `ranking on`. Ветки · " +
              ", ".join(f"`{code}` ({name})" for code, (name, _) in TALENTS.items()) + "."]
    firsts = s.get("mastery_firsts", {})
    if firsts:
        lines += ["", "### Первенцы", ""]
        for key, won in firsts.items():
            owner = s["people"].get(won.get("uid"), {}).get("name", won.get("uid", "?"))
            lines.append(f'- {first_title(s, key)} — {owner} · смена {won.get("turn", "?")}')
    return lines
