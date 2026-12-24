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


def migrate(s):
    """Идемпотентная миграция: только новые поля и пустые реестры."""
    s.setdefault("mastery_firsts", {})
    s.setdefault("mastery_crown", "")
    for p in s["people"].values():
        init_person(p)


def rank(p, code):
    return int(p.get("talents", {}).get(code, 0))


def output_bonus(p):
    return rank(p, "hands") // TALENTS["hands"][1]


def construction_bonus(p):
    return rank(p, "back") // TALENTS["back"][1]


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
    step = TALENTS[code][1]
    return f'Талант «{TALENTS[code][0]}» · {points} ({points // step} за {step})'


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
    """Личный заказ частной фирмы: опыт работнику и владельцу-управленцу."""
    note(s, str(uid), "private_order", 1, active=True)
    firm = s.get("firms", {}).get(worker.get("firm"))
    if firm and str(firm["owner"]) != str(uid):
        note(s, firm["owner"], "owner_order", 1, active=False)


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
        elif parts[0] == "expand":
            note(s, uid, "expand_firm", 2, active=True)

    events = s.get("_mastery_events", [])
    sources = defaultdict(lambda: defaultdict(int))
    active_ok = set()
    income = set()
    lessons = defaultdict(int)

    for event in events:
        uid, kind, amount = event["uid"], event["kind"], event.get("xp", 0)
        p = s["people"].get(uid)
        if not p or p.get("local"):
            continue
        first_bonus = 0
        for key in event.get("first", []):
            if key not in s["mastery_firsts"]:
                s["mastery_firsts"][key] = {"uid": uid, "turn": turn}
                first_bonus += 5
        if first_bonus:
            sources[uid]["first_achievement"] += first_bonus
        if amount:
            sources[uid][kind] += amount
            if event.get("active"):
                active_ok.add(uid)
            if kind == "lesson":
                lessons[uid] += 1
            if kind in INCOME_KINDS and event.get("active"):
                income.add(uid)

    # Копим награды ученикам по uid, а не по отображаемому имени.
    teach_coins_uid = defaultdict(int)
    for event in events:
        if event["kind"] != "teaching":
            continue
        teacher = s["people"].get(event["uid"])
        student_uid = str(event.get("student", ""))
        student = s["people"].get(student_uid)
        bonus = rank(teacher, "teach") // TALENTS["teach"][1] if teacher else 0
        if student and not student.get("local") and bonus:
            teach_coins_uid[student_uid] += bonus

    report = {}
    for uid, p in s["people"].items():
        if p.get("local"):
            continue
        init_person(p)
        if active_ok and uid in active_ok:
            p["streak"] += 1
        else:
            p["streak"] = 0
        gain_sources = dict(sources.get(uid, {}))
        if uid in active_ok and p["streak"] and p["streak"] % 5 == 0:
            gain_sources["streak"] = gain_sources.get("streak", 0) + 2
        lesson_bonus = rank(p, "learn") // TALENTS["learn"][1] if lessons.get(uid) else 0
        if lesson_bonus:
            gain_sources["talent_learn"] = gain_sources.get("talent_learn", 0) + lesson_bonus * lessons[uid]
        experience_before_head = sum(gain_sources.values())
        head_bonus = rank(p, "xp") // TALENTS["xp"][1] if experience_before_head else 0
        if head_bonus:
            gain_sources["talent_xp"] = gain_sources.get("talent_xp", 0) + head_bonus
        total = sum(gain_sources.values())
        coin_bonus = rank(p, "coin") // TALENTS["coin"][1] if uid in income else 0
        if coin_bonus:
            p["coins"] += coin_bonus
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
                    s["mastery_firsts"][key] = {"uid": uid, "turn": turn}
        if total or coin_bonus or stipend:
            info = dict(xp=total, total_xp=p["xp"], level=p["mastery_level"],
                        talent_points=p["talent_points"], sources=gain_sources)
            if coin_bonus:
                info["coins_from_coin_talent"] = coin_bonus
            if stipend:
                info["coins_from_mentor"] = stipend
            report[uid] = info

    people = [(uid, p) for uid, p in s["people"].items() if not p.get("local")]
    holder = s.get("mastery_crown", "")
    holder_ok = holder in s["people"] and not s["people"][holder].get("local")
    top_uid, top_xp = "", 0
    for uid, p in people:
        if p.get("xp", 0) > top_xp:
            top_uid, top_xp = uid, p.get("xp", 0)
    if not holder_ok or (top_uid and top_xp > s["people"].get(holder, {}).get("xp", 0)):
        s["mastery_crown"] = top_uid
    s.pop("_mastery_events", None)
    s.pop("_mastery_deficit", None)
    return report


def talent_text(p):
    rows = []
    for code, (name, step) in TALENTS.items():
        count = rank(p, code)
        if count:
            whole, rest = divmod(count, step)
            rows.append(f"{name} +{whole} ({rest}/{step})" if whole else f"{name} {rest}/{step}")
    if p.get("talent_points", 0):
        rows.append(f"нераспределённых баллов {p['talent_points']}")
    return ", ".join(rows) or "—"


def board(s):
    connected = [(uid, p) for uid, p in s["people"].items() if not p.get("local")]
    if not connected:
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
    lines += ["", "Опыт дают подтверждённые дела, учёба, стройка, торговля, голосование и заказы. "
              "Балл таланта тратится ходом `talent КОД`. Ветки: " +
              ", ".join(f"`{code}` ({name})" for code, (name, _) in TALENTS.items()) + "."]
    firsts = s.get("mastery_firsts", {})
    if firsts:
        lines += ["", "### Первенцы", ""]
        for key, won in firsts.items():
            owner = s["people"].get(won.get("uid"), {}).get("name", won.get("uid", "?"))
            lines.append(f'- {first_title(s, key)} — {owner} · смена {won.get("turn", "?")}')
    return lines
