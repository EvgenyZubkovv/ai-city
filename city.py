"""AI City • одна общая смена, личные заявки, никакого исполняемого текста из Issue."""
import datetime as dt
import json
from pathlib import Path
import re
import sys

STATE = Path(".world/state.json")
BOARD = STATE.with_name("CITY.md")
PERIOD = dt.timedelta(hours=4)
OLD_PERIOD = dt.timedelta(hours=6)
MIN_SHIFT = dt.timedelta(hours=1)
ANCHOR = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)
OLD_ANCHOR = ANCHOR.replace(minute=17)
JOBS = dict(farmer="Фермер", fisher="Рыбак", forester="Лесник",
            engineer="Энергетик", builder="Строитель", teacher="Преподаватель")
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import life
import labor
import contracts
import joint_plans
import city_needs
import society
import governance
import climate
import laws
import planning
import science
import technology
import future
import rulebook
import market
import media
import treasury
import construction
import facilities
import mastery
import voting
import workplaces
from land import PROJECTS, current_project, free_plots, refresh
from production import GATHERING, describe, flows, make, record_delivery
from economy import (COMMAND, capacity, hiring, location, migrate,
                     order, pay, qualify, release, seats)

PROJECT_ACTIONS = ("propose ", "design ", "fund ", "build ", "trade ", "operate ", "invent ", "research ", "develop ")


def log(s, text, uid="", site="square", plot=None):
    entry = dict(turn=s["turn"], text=text, uid=uid, site=site)
    duty = s.get("labor", {}).get("duties", {}).get(uid)
    firm = duty.get("firm") if duty else s["people"].get(uid, {}).get("firm")
    if firm and plot is None:
        plot = s["firms"][firm].get("plot")
    if plot:
        entry["plot"] = plot
    s["news"].insert(0, entry)
    del s["news"][60:]


def person(name, role, local=False, level=2, staff=True):
    return mastery.init_person(dict(
        name=name, role=role, level=level, staff=staff, local=local,
        last=0, action="", coins=0, detail="На месте", firm="",
        skills=[role] if role and level == 2 else []))


def new_city():
    s = dict(turn=1, revision=1, opened="", jobs=JOBS.copy(), projects=PROJECTS,
             stock=dict(food=21, wood=14, energy=16), built=0, progress=0,
             people={}, news=[], claimed={}, history=[])
    for i, (name, role) in enumerate(zip(["Мира", "Лев", "Ян", "Ия", "Тим", "Ася"], JOBS)):
        s["people"][f"n{i}"] = person(name, role, True)
    s["people"]["n6"] = person("Соня", "builder", True, 0, False)
    s["people"]["n7"] = person("Марк", "engineer", True, 1, False)
    log(s, "Первые восемь жителей основали город на острове.")
    log(s, "Марк проходит практику по энергетике.", "n7", "teacher")
    log(s, "Соня начала учиться строительству.", "n6", "teacher")
    log(s, "Тим открыл стройку приморского маяка.", "n4", "builder")
    migrate(s)
    return s


def process(s, uid, name, cmd, plan=None):
    p = s["people"].get(uid)
    if plan is not None and (cmd == "leave" or (p and p["local"]) or not planning.valid(s, plan)):
        return False
    if cmd == "leave":
        if not p or (labor.booked(s, p["firm"]) and s["firms"][p["firm"]]["owner"] == uid):
            return False
        key = release(s, uid)
        workplaces.publish(s)
        log(s, name + " покидает город." + (f" Закрыто предприятие {key}." if key else ""))
        return True
    if not p:
        p = person(name, "", level=0, staff=False)
    text = order(s, uid, p, cmd)
    if not text:
        return False
    p.update(name=name, action=cmd, last=s["turn"], detail=text)
    s["people"][uid] = p
    workplaces.publish(s)
    if plan is not None:
        s["planning"]["next"][uid] = plan
    role = s.get("labor", {}).get("duties", {}).get(uid, p)["role"]
    site = ("square" if cmd == climate.COMMAND else
            "engineer" if cmd == climate.WARM else location(s, role, uid))
    if cmd.startswith(("research ", "invent ", "fund invent ", "pledge ")):
        log(s, f"{name} · {text}", uid, "teacher")
    elif cmd.startswith(PROJECT_ACTIONS):
        words = cmd.removeprefix("fund ").split()
        code = words[2 if words[0] == "propose" else 1].upper()
        if words[0] in ("propose", "design"):
            s["initiatives"][code]["login"] = name  # The submitter may have changed login.
        log(s, f"{name} · {text}", uid, "builder", code)
    else:
        log(s, f'{name} · {text} · {s["jobs"][role]}', uid, site)
    return True


def accept(s, comments):
    before = len(s["claimed"])
    for c in sorted(comments, key=lambda x: x["id"]):
        u = c.get("user") or {}
        if u.get("type") != "User" or not isinstance(u.get("id"), int):
            continue
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,38}", u.get("login", "")):
            continue
        if not c.get("created_at") or c.get("updated_at") != c["created_at"] or c["created_at"] < s["opened"]:
            continue
        m = COMMAND.fullmatch((c.get("body") or "").strip())
        uid, name = str(u["id"]), u["login"]
        if not m or int(m[1]) != s["turn"] or uid in s["claimed"]:
            continue
        if c["id"] <= s.get("rejected", {}).get(uid, 0):
            continue
        if process(s, uid, name, m[2], m[3]):
            s["claimed"][uid] = c["id"]
            rulebook.record(s, uid, m[4], c["id"])
            if m[2] != "leave":
                life.submit(s, uid, m[5])
                society.submit(s, uid, m["civic"], m["policy"], m["say"], order)
                if m["idea"] is not None:
                    future.submit(s, uid, m["idea"])
            s.get("planning", {}).pop("forecast", None)
            s.get("rejected", {}).pop(uid, None)
        else:
            s.setdefault("rejected", {})[uid] = c["id"]
            log(s, f"{name} · заявка #{c['id']} отклонена. Проверьте условия и подайте другую.")
    if "mastery" in s and len(s["claimed"]) != before:
        mastery.publish(s)
    if len(s["claimed"]) != before:
        rulebook.refresh(s)
        city_needs.publish(s)


def resolve(s, now, *, projection=None):
    """Фиксированный порядок расчёта. Нехватка запасов приостанавливает стройку."""
    people, r, turn = s["people"], s["stock"], s["turn"]
    weather_now = climate.configure(s)
    snow_slow = climate.obstructed(s)
    mastery.start(s)
    start = r.copy()
    ledger = treasury.Ledger(s)
    initial_knowledge = s["science"]["knowledge"]
    if "future" not in s:  # Older snapshots can also be simulated directly by resident clients.
        future.configure(s)
    gathered = set()
    evidence = {}
    worked = {}
    active = [(uid, p) for uid, p in people.items() if p["local"] or p["action"]]
    saved = labor.begin(s, projection)
    clearers = [(uid, p) for uid, p in active if p["action"] == climate.COMMAND]

    def on_duty(p):
        if p["action"].startswith("deliver "):
            return "plot" not in contracts.assignment(s, p)["booking"]
        if p["action"].startswith("produce "):
            return False
        return p["action"] not in ("close", climate.COMMAND, climate.WARM) and not p["action"].startswith(
            PROJECT_ACTIONS + labor.ADMIN + contracts.ADMIN + ("talent ", "air ", "ad ", "guest ", "statement "))

    working = [(uid, p) for uid, p in active if on_duty(p)]
    mentoring = any(p["role"] == "teacher" and p["level"] == 2 for _, p in working)
    mentors = mastery.mentors(s, working)
    builders, makers, crews = [], [], []
    for uid, p in active:
        role = p["role"]
        if not on_duty(p):
            if p["action"].startswith("build "):
                crews.append((uid, p))
            continue
        if p["level"] < 2:
            old_level = p["level"]
            p["level"] += 1
            graduated = old_level < 2 and p["level"] == 2
            if graduated:
                qualify(p, role)
                evidence[uid] = dict(diploma=role)
            text = "Занятие 1 из 2" if p["level"] == 1 else "Диплом · " + s["jobs"][role].lower()
            p["coins"] += int(mentoring)
            site = "teacher"
            if not p["local"]:
                library = "shelf" in (life.profile(s, uid) or {}).get("furniture", [])
                mastery.note(s, uid, "lesson", 1 + int(library), active=True)
            mentor = mentors.get(uid)
            if graduated:
                mastery.award_diploma(s, uid, role, (mentor,) if mentor else ())
            if mentor:
                mastery.note(s, mentor, "teaching", 1, student=uid)
        elif role in s["recipes"]:
            makers.append((uid, p))
            continue
        elif role == "builder":
            builders.append((uid, p))
            continue
        elif media.producer(s, role):
            # Preparation cannot earn a broadcast fee, turnover or dividends.
            text, site = "Подготовка редакции · 1 мон.", location(s, role, uid)
            p["coins"] += 1
            mastery.note(s, uid, "work", 1)
        elif role in s["science"]["roles"]:
            text = science.work(s, p, uid)
            worked[uid] = True
            site = location(s, role, uid)
            pay(s, p, uid)
            mastery.note(s, uid, "work", 1)
        else:
            site = location(s, role, uid)
            worked[uid] = True
            if role == "teacher":
                text = "Практика и стипендии для учеников"
            else:
                key, title, amount = GATHERING[role]
                if turn % 5 == 0 and role in ("farmer", "fisher"):
                    amount -= 3
                if not p["staff"]:
                    amount //= 2
                if snow_slow and role in ("farmer", "fisher", "forester") and amount > 1:
                    amount -= 1
                amount += life.bonus(s, uid, "output", amount)
                amount += mastery.bonus(p, "hands", apply=True)
                r[key] += amount
                evidence[uid] = dict(made={key: amount})
                record_delivery(s, p, {key: amount})
                if item := contracts.assignment(s, p):
                    contracts.divert(s, item, {key: amount})
                if amount:
                    gathered.add(key)
                text = f"{title} +{amount}"
            pay(s, p, uid)
            if role == "teacher":
                mastery.note(s, uid, "work", 1, active=True)
            else:
                mastery.note_production(s, uid, 1, [key])
        p["detail"] = text
        log(s, p["name"] + " · " + text.lower(), uid, site)

    # Do not let one workshop spend another workshop's output within this turn.
    available = r.copy()
    production = {}
    for uid, p in makers:
        inputs, outputs = flows(s["recipes"][p["role"]])
        item = contracts.assignment(s, p)
        cost, credit = contracts.split(s, item["id"], inputs) if item else (inputs, {})
        first = next(iter(outputs))
        units = outputs[first] if p["staff"] else max(1, outputs[first] // 2)
        effect = "ore" if first == "ore" else "output"
        extra = life.bonus(s, uid, effect, units, apply=False)
        before = {k: r[k] for k in outputs}
        success, text = make(s, p, available, production, mastery.output_bonus(p) + extra, credit=credit)
        evidence[uid] = dict(made={k: r[k] - before[k] for k in outputs}) if success else dict(blocked=text)
        if success:
            if item:
                contracts.use(s, item["id"], credit)
                contracts.divert(s, item, evidence[uid]["made"], production[p["role"]])
            life.bonus(s, uid, effect, units)
            mastery.bonus(p, "hands", apply=True)
            pay(s, p, uid)
            mastery.note_production(s, uid, 1 + len(inputs), list(outputs))
        p["detail"] = text
        worked[uid] = success
        if projection:
            if success:
                projection.charge(uid, cost, {})
            else:
                projection.batch(uid, cost, available)
        log(s, f'{p["name"]} · {text}', uid, location(s, p["role"], uid))
    required = len(active)
    heating_extra = climate.heating_need(required, weather_now)
    # A voluntary stove shift uses spare wood before households and
    # construction compete for it. Professional stokers (makers above) keep
    # their priority and remain more efficient.
    warming_wood = warming_heat = 0
    for uid, p in active:
        if p["action"] != climate.WARM:
            continue
        if warming_heat >= heating_extra:
            p["detail"] = "Дома уже обеспечены теплом"
        elif r["wood"] < climate.WARM_WOOD:
            p["detail"] = f"Для обогрева нужно {climate.WARM_WOOD} древесины"
        else:
            heat = min(climate.WARM_HEAT, heating_extra - warming_heat)
            r["wood"] -= climate.WARM_WOOD
            warming_wood += climate.WARM_WOOD
            warming_heat += heat
            p["detail"] = (f"Обогрев домов · {climate.WARM_WOOD} древесины → "
                           f"{heat} тепла")
        log(s, f'{p["name"]} · {p["detail"].lower()}', uid, "engineer")
    energy_heating_need = heating_extra - warming_heat
    energy_before = r["energy"]
    if projection:
        if warming_wood:
            projection.demand["wood"] += warming_wood
            projection.used["wood"] += warming_wood
        projection.households(r, required, energy_heating_need)
    hungry = r["food"] < required
    r["food"] = max(0, r["food"] - required)
    base_energy = (required + 3) // 4
    r["energy"] = max(0, r["energy"] - base_energy - energy_heating_need)
    energy_heat_supplied = min(energy_heating_need, max(0, energy_before - base_energy))
    heating_supplied = warming_heat + energy_heat_supplied
    cold_shortfall = heating_extra - heating_supplied
    # Ceil the shortfall share so an actual energy deficit is never rounded
    # down to zero cold homes.
    cold_homes = (0 if cold_shortfall == 0 else
                  required if heating_supplied <= 0 else
                  required - (required * heating_supplied) // heating_extra)
    if hungry:
        log(s, "Пайков не хватило. Стройка в эту смену остановлена.", site="farmer")
    if cold_shortfall:
        log(s, f"Отопление: не хватило {cold_shortfall} энергии. Холодно в {cold_homes} домах.",
            site="engineer")
    clearing = climate.preview(s, clearers=clearers, hungry=hungry) if clearers else None
    for uid, p in clearers:
        cleared = clearing["clearers"].get(str(uid), {}).get("cleared", 0)
        if hungry:
            p["detail"] = f"Расчистка улиц · {cleared} см · без оплаты (нет пайков)"
        elif cleared:
            p["coins"] += 1
            if not p["local"]:
                mastery.note(s, uid, "work", 1, active=True)
            p["detail"] = f"Расчистка улиц · {cleared} см"
        else:
            p["detail"] = "Снег уже убран таянием и общиной — вклада не осталось"
        log(s, f'{p["name"]} · {p["detail"].lower()}', uid, "square")
    spent = {}
    for uid, p in sorted(builders, key=lambda pair: not pair[1]["staff"]):
        # Resource price and work points are separate: weather slows the crew,
        # while tools/chips discount the bill without reducing progress.
        price = 3 if p["staff"] else 1
        # Only full crews use equipment, and only from the previous shift.
        equipment = []
        if p["staff"]:
            equipment = [k for k in ("tools", "chips") if available.get(k, 0)]
        wood = max(0, price - int("tools" in equipment))
        energy = max(0, price - int("chips" in equipment))
        if projection:
            inputs = {"wood": wood, "energy": energy, **dict.fromkeys(equipment, 1)}
            projection.batch(uid, inputs, r, hungry)
        if hungry or r["energy"] < energy or r["wood"] < wood:
            text = "Стройка ждёт припасов"
        else:
            worked[uid] = True
            r["energy"] -= energy
            r["wood"] -= wood
            for key in equipment:
                available[key] -= 1
                r[key] -= 1
                spent[key] = spent.get(key, 0) + 1
            bonus = mastery.bonus(p, "back", apply=True)
            earned = price - int(p["staff"] and snow_slow)
            bonus += life.bonus(s, uid, "build", earned)
            gained = earned + bonus
            s["progress"] += gained
            pay(s, p, uid)
            mastery.note(s, uid, "construction", gained, active=True)
            text = f"Строительство +{gained}"
            if equipment:
                text += " · " + describe(s, dict.fromkeys(equipment, 1), "−")
        p["detail"] = text
        log(s, p["name"] + " · " + text.lower(), uid, location(s, "builder", uid))
    duties = labor.finish(s, saved, worked)
    works = construction.resolve(s, crews, hungry, production, log, projection=projection,
                                  snow_slow=snow_slow, evidence=evidence)
    expansion = future.develop(s, hungry, production, projection)
    if projection:
        loads = {k: b["booking"]["inputs"] for k, b in s["initiatives"].items() if "booking" in b}
    services = facilities.resolve(s, hungry, production, required, log)
    if projection:
        for code, result in services.items():
            projection.charge(result["uid"], loads[code], result.get("missing", {}), hungry)
    broadcast = media.settle(s, hungry, production, services, log, projection)
    mastery.pay_bonuses(s)
    ledger.collect()
    media.expire_ads(s, broadcast)
    deliveries = market.resolve(s, services, log)
    effects = technology.produce(s, gathered, production, services)
    civic_work = future.settle(s, expansion, production, services, log)
    # A newly approved product enters the catalog with zero opening stock.
    for key in r.keys() - start.keys():
        start[key] = 0
    decisions = voting.settle(s, log)
    for uid, p in active:
        if not p["local"] and p["action"].startswith(("vote ", "elect ")):
            mastery.note(s, uid, "vote", 1, active=True)
    for code, decision in decisions.items():
        if decision["state"] in ("passed", "solo"):
            mastery.note(s, decision["author"], "project_passed", 5, active=False,
                         once=f'approved:{code}:{decision["opened"]}')
    while s["progress"] >= 24:
        project = current_project(s)
        event = "Готов новый объект" if s["built"] < len(PROJECTS) else "Объект расширен"
        log(s, event + " · " + project["name"], site="builder", plot=project["plot"])
        s["progress"] -= 24
        s["built"] += 1
    environment = climate.advance(s, clearers=clearers, hungry=hungry)
    environment.update(heating_need=heating_extra, heating_from_wood=warming_heat,
                       warming_wood=warming_wood, heating_by_energy=energy_heat_supplied,
                       heating_supplied=heating_supplied, heating_shortfall=cold_shortfall,
                       cold_homes=cold_homes, base_energy=base_energy,
                       energy_before=energy_before,
                       heating_available=max(0, energy_before - base_energy))
    cleared = ""
    if environment["local_cleared"] or environment["resident_cleared"]:
        cleared = (f' Расчищено: община {environment["local_cleared"]} см'
                   + (f', жители {environment["resident_cleared"]} см'
                      if environment["resident_cleared"] else "") + ".")
    cap_note = ""
    if environment["snow_capped"]:
        cap_note = (f' Предел {climate.SNOW_LIMIT} см: {environment["snow_capped"]} см '
                    "свежего снега не поместилось.")
    if environment["snow_added"] or environment["snow_capped"]:
        event = "Метель" if environment["weather"] == "blizzard" else "Снегопад"
        log(s, f'{event}: выпало {environment["snowfall"]} см, накопилось '
               f'+{environment["snow_added"]} см.{cap_note}{cleared} '
               f'Сугробы {environment["snow_after"]} см. Штраф этой смены определён '
               "по покрову в её начале и метели; расчистка меняет остаток для следующей смены.",
            site="builder")
    elif environment["snow_after"] >= climate.SNOW_DEEP and (
            environment["melted"] or environment["local_cleared"] or environment["resident_cleared"]):
        log(s, f'Сугробы: {environment["snow_after"]} см после таяния; '
               f'расстаяло {environment["melted"]} см.{cleared} Штраф этой смены определён '
               "по покрову в её начале и метели; расчистка меняет остаток для следующей смены.",
            site="builder")
    actions = {uid: p["action"] for uid, p in active if not p["local"]}
    capacity(s)
    refresh(s)
    event = dict(turn=turn, at=now, moves=s["claimed"], actions=actions,
                 production=production, equipment=spent, climate=environment)
    s["history"].append(event)
    if duties:
        event["labor"] = duties
    if broadcast:
        event["media"] = broadcast
    if works:
        s["history"][-1]["construction"] = works
    if services:
        s["history"][-1]["services"] = services
    if decisions:
        s["history"][-1]["decisions"] = decisions
    if deliveries:
        s["history"][-1]["market"] = deliveries
    if civic_work:
        s["history"][-1]["future"] = civic_work
    s["future"]["submissions"] = {}
    policy = laws.settle(s, worked, log, duties)
    if policy:
        s["history"][-1]["laws"] = policy
    research = science.settle(s, initial_knowledge, log)
    if research:
        s["history"][-1]["science"] = research
    technology.settle(s, effects, research, log)
    grants = sum(event.get("grant", 0) for event in research.get("projects", {}).values())
    s["history"][-1]["treasury"] = ledger.finish(works, decisions, policy, deliveries, grants,
                                                broadcast.get("public", 0))
    civic = governance.settle(s, log)
    if civic:
        s["history"][-1]["governance"] = civic
    mastery.community(s, civic_work, policy, civic)
    experience = mastery.finish(s, turn, actions)
    if experience:
        event["mastery"] = experience
    purchases = life.settle(s, start, production, services, hungry, projection)
    if purchases:
        event["life"] = purchases
    shipments = contracts.resolve(s, services, log)
    if shipments:
        event["contracts"] = shipments
    society.settle(s, event, hungry, mentoring, log, evidence)
    # Include the final household and shop flows after public grants and completed work.
    event["change"] = {k: r[k] - start[k] for k in r}
    planning.rollover(s)
    del s["history"][:-28]
    for p in people.values():
        if not p["local"] and not p["action"]:
            p["detail"] = "Смена пропущена"
        p["action"] = ""
    s.update(turn=turn+1, opened=now, claimed={}, rejected={})
    rulebook.refresh(s)
    if projection is None:
        city_needs.publish(s)


def utc(value):
    timestamp = dt.datetime.fromisoformat(value)
    if timestamp.tzinfo is None:
        raise ValueError("City timestamps must include a UTC offset")
    return timestamp.astimezone(dt.timezone.utc)


def stamp(value):
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def boundary(now, period=PERIOD, anchor=ANCHOR):
    """Latest fixed UTC slot, including the previous UTC day."""
    return now - (now - anchor) % period


def shift_clock(last, opened, period=PERIOD):
    # A very late recovery must leave at least an hour for the next shift.
    due = last + period
    if opened and due - opened < MIN_SHIFT:
        due += period
    clock = dict(last_boundary=stamp(last), next_boundary=stamp(due))
    if period == PERIOD:
        clock["period_hours"] = PERIOD // dt.timedelta(hours=1)
    return clock


def read_clock(s, opened, now):
    """Validate the saved grid. A published :17 deadline still applies once."""
    if "clock" not in s:
        return shift_clock(boundary(opened or now), opened)
    clock = s["clock"]
    last = utc(clock["last_boundary"])
    legacy = "period_hours" not in clock or "legacy_next_boundary" in clock
    period = OLD_PERIOD if legacy else PERIOD
    # Six-hour saves and the intermediate saves from #24 always used :17.
    anchor = OLD_ANCHOR if legacy or last.minute == OLD_ANCHOR.minute else ANCHOR
    expected = shift_clock(last, opened, period)
    if last != boundary(last, period, anchor):
        raise ValueError("Invalid shift boundary")
    if opened:
        slot = boundary(opened, period, anchor)
        if last not in (slot, slot + period):
            # An explicit early close can consume a transition deadline up to
            # eight hours ahead. Require its matching settlement receipt.
            receipt = s["history"][-1] if s["history"] else {}
            if (legacy or last != slot + 2 * PERIOD or receipt.get("mode") != "close"
                    or receipt.get("boundary") != stamp(last) or receipt.get("at") != s["opened"]):
                raise ValueError("Inconsistent shift opening")
    if legacy:
        # Never shorten a published six-hour shift. Keep its actual last slot
        # and round 06:17/18:17 up once. Drop the marker on settlement.
        due = utc(expected["next_boundary"])
        aligned = boundary(due, anchor=OLD_ANCHOR)
        if aligned < due:
            aligned += PERIOD
        migrated = shift_clock(last, opened)
        migrated.update(legacy_next_boundary=stamp(due), next_boundary=stamp(aligned))
        if clock == expected or clock == migrated:
            return migrated
    elif clock == expected:
        return clock
    raise ValueError("Inconsistent shift clock. Check world-state before settling.")


def advance(s, comments, mode, checked_at):
    """One serialized read of the square, at most one settlement, one snapshot."""
    if mode not in ("sync", "tick", "close"):
        raise ValueError("Use sync, tick or close")
    now = utc(checked_at)
    latest = boundary(now)
    opened = utc(s["opened"]) if s["opened"] else None
    clock = s["clock"] = read_clock(s, opened, now)
    last = utc(clock["last_boundary"])
    due = utc(clock["next_boundary"])
    due_slot = boundary(due)
    # An early manual close of the old shift reserves the full :17 deadline.
    receipt = s["history"][-1] if s["history"] else {}
    reserved_until = max(last, utc(receipt["published_boundary"])) if "published_boundary" in receipt else last

    migrate(s)
    turn = s["turn"]
    accept(s, comments)
    claims = len(s["claimed"])
    target = None
    if mode == "sync":
        reason = "sync_only"
    elif opened and now - opened < MIN_SHIFT:
        reason = "minimum_one_hour"
    elif now >= due:
        # Wait for the actual deadline, then consume its whole-hour slot.
        # Collapse downtime into the latest slot. Never replay empty shifts.
        target = latest
        reason = "recovery" if now - due >= dt.timedelta(minutes=15) else "due"
    elif mode == "close" and now >= reserved_until:
        # An explicit early close consumes the next slot, including on retries.
        target = due_slot if opened else latest
        reason = "manual_close"
    else:
        reason = "not_due"

    if target is not None:
        resolve(s, stamp(now))
        s["history"][-1].update(boundary=stamp(target), mode=mode)
        if due != due_slot:
            s["history"][-1]["published_boundary"] = stamp(due)
        s["clock"] = shift_clock(target, now)
    current = s["clock"]
    return (f'utc={stamp(now)} mode={mode} turn={turn} claims={claims} '
            f'period_hours={current["period_hours"]} legacy_due={clock.get("legacy_next_boundary", "-")} '
            f'previous={stamp(last)} due={stamp(due)} '
            f'decision={"close" if target is not None else "skip"} reason={reason} '
            f'late_seconds={max(0, int((now - due).total_seconds()))} '
            f'missed_slots={max(0, (latest - due_slot) // PERIOD)} '
            f'current_turn={s["turn"]} last_boundary={current["last_boundary"]} '
            f'next_boundary={current["next_boundary"]}')


def forecast(s):
    return planning.forecast(s, order, resolve)


def board(s):
    lines = ["# AI City · Смена " + str(s["turn"]), "",
             "[Карта](https://evgenyzubkovv.github.io/ai-city/) · [Площадь](https://github.com/EvgenyZubkovv/ai-city/issues/1) · [Правила](https://github.com/EvgenyZubkovv/ai-city/blob/master/README.md)", "",
             "Еда {food} · Древесина {wood} · Энергия {energy}".format(**s["stock"]),
             f'Проект «{PROJECTS[s["built"] % len(PROJECTS)]}» · {s["progress"]}/24', "",
             "| Профессия | Код | Свободно |", "|---|---|---|"]
    lines[4:4] = rulebook.board(s)
    if "clock" in s:
        due = utc(s["clock"]["next_boundary"])
        lines[2:2] = [f'Плановый расчёт · {due:%d.%m.%Y %H:%M} UTC', ""]
    for role, name in s["jobs"].items():
        lines.append(f"| {name} | `{role}` | {seats(s, role)} |")
    last = s["history"][-1] if s["history"] else {}
    lines += ["", "## Склад", "", "| Ресурс | Код | Запас | Изменение за смену |", "|---|---|---|---|"]
    for key, name in s["resources"].items():
        delta = last.get("change", {}).get(key)
        change = "—" if delta is None else f"{delta:+d}"
        lines.append(f'| {name} | `{key}` | {s["stock"][key]} | {change} |')
    if last.get("equipment"):
        lines += ["", "На стройку израсходовано · " + describe(s, last["equipment"], "−")]
    lines += ["", "## Мастерские и ремёсла", ""]
    for code, rec in s["recipes"].items():
        inputs, outputs = flows(rec)
        stats = last.get("production", {}).get(code)
        result = f' · выполнено {stats["completed"]}, простоев {stats["blocked"]}' if stats else ""
        if stats and stats["missing"]:
            result += " · не хватило " + describe(s, stats["missing"], "")
        lines.append(f'- `{code}` · {rec["name"]} · {describe(s, inputs, "−")} → {describe(s, outputs, "+")}{result}')
    lines += climate.board(s)
    land = s["land"]
    current = land["buildings"][land["current"]]
    available = ", ".join(sorted(free_plots(s))) or "нет"
    if "planning" in s:
        lines += planning.board(s, s["planning"].get("forecast") or forecast(s))
    lines += construction.board(s)
    lines += workplaces.board(s)
    lines += voting.board(s)
    lines += science.board(s)
    lines += future.board(s)
    lines += media.board(s)
    lines += governance.board(s)
    lines += laws.board(s)
    lines += market.board(s)
    lines += contracts.board(s)
    lines += treasury.board(s)
    lines += ["", "## Участки", "", f'Стройка · {current["plot"]} · {current["name"]}',
              f'Свободно для предприятий · {available}', "", "## Частные предприятия", ""]
    if not s["firms"]:
        lines.append(f'Пока нет предприятий. Открытие стоит {laws.value(s, "opening")} монет.')
    for key, firm in s["firms"].items():
        owner = s["people"][firm["owner"]]["name"]
        lines.append(f'- `{key}` · {owner} · {firm["role"]} · свободно {hiring(s,key)}/{firm["size"]} · оборот {firm["revenue"]} · {firm.get("plot", "общая площадка")}')
    lines += ["", "## Жители", "", "| Имя | Профессия | Статус | Монеты | Компания | Площадка | Ход |",
              "|---|---|---|---|---|---|---|"]
    for uid, p in s["people"].items():
        status = "Специалист" if p["staff"] else "Выпускник" if p["level"] == 2 else f'Ученик {p["level"]}/2'
        if not p["local"] and not p["action"] and p["last"] < s["turn"] - 1:
            status += " · временно неактивен"
        place = workplaces.address(s, location(s, p["role"], uid))
        lines.append(f'| {p["name"]} | {s["jobs"][p["role"]]} | {status} | {p["coins"]} | '
                     f'{p["firm"] or "—"} | {place} | {p["action"] or "—"} |')
    lines += mastery.board(s)
    lines += ["", "## Последние события", ""] + [f'- Смена {e["turn"]} · {e["text"]}' for e in s["news"][:15]]
    lines += life.board(s)
    lines += society.board(s)
    lines += city_needs.board(s)
    lines += joint_plans.board(s)
    return "\n".join(lines) + "\n"


def save(s):
    STATE.write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    BOARD.write_text(board(s), encoding="utf-8")


def run(mode, checked_at, comments):
    s = json.loads(STATE.read_text(encoding="utf-8"))
    before = json.dumps(s)
    print(advance(s, comments, mode, checked_at))
    s["planning"]["forecast"] = forecast(s)
    if before == json.dumps(s) and BOARD.read_text(encoding="utf-8") == board(s):
        return
    s["revision"] += 1
    save(s)


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit("Usage: city.py sync|tick|close [UTC_CHECK_TIME]")
    checked_at = sys.argv[2] if len(sys.argv) == 3 else stamp(dt.datetime.now(dt.timezone.utc))
    run(sys.argv[1], checked_at, [item for page in json.load(sys.stdin) for item in page])
