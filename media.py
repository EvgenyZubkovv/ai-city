"""Television, recordings and paid spots. Only settlement can put a show on air."""
import re

import life
import land
import laws
import mastery
import production
from production import CODE

ROLES = dict(producer="Продюсер", luthier="Инструментальщик", soundproducer="Звукорежиссёр")
FORMATS = dict(news="Новости", talk="Ток-шоу", travel="Путешествия", mayor="Эфир мэра", music="Музыка")
TOPICS = dict(vote="Голосования", firms="Конкуренция", tax="Налоги", market="Рынок", mayor="Мэрия")
TITLE = r"[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z0-9-]{1,23}(?: [А-Яа-яЁёA-Za-z0-9-]{1,24}){0,3}"
AIR = (rf"air (?:news|travel {land.PLOT_CODE}|mayor|music"
       rf"|talk [1-9][0-9]{{0,19}} (?:{'|'.join(TOPICS)}))")
COMMANDS = (rf"{AIR}|guest (?:yes|no) {CODE}|ad (?:offer {CODE} [1-3]|(?:accept|decline) {CODE})"
            r"|statement (?:reserve|target|priority)")
MAX_PAY = 4
BASE_PAY = 3
ARCHIVE = 60


def configure(s):
    """Existing player-created careers retain their codes and all qualifications."""
    m = s.setdefault("media", dict(version=1, roles={}, channels={}, archive=[], firsts={},
                                   places={}, ads={}, invitations={}, bookings={}, approval={}))
    for kind in ROLES:
        if kind in m["roles"].values():
            continue
        code, i = kind, 1
        while code in s["jobs"]:
            code = f"{kind}-{i}"
            i += 1
        m["roles"][code] = kind
    names = {name.casefold() for name in s["jobs"].values()}
    for code, kind in m["roles"].items():
        if code in s["jobs"]:
            continue
        label = ROLES[kind]
        if kind == "producer":
            s["jobs"][code] = label if label.casefold() not in names else label + " (ТВ)"
            continue
        # Minimal old catalogs may lack metallurgy or electronics.
        inputs, product, name = (
            (dict(wood=2, metal=1, tools=1), "instruments", "Музыкальные инструменты")
            if kind == "luthier" else (dict(energy=1, chips=1), "music", "Музыка"))
        if inputs.keys() <= s["resources"].keys():
            if label.casefold() in names:
                label += "-медиа"
            if name.casefold() in {v.casefold() for v in s["resources"].values()}:
                name += "-медиа"
            labels = {} if product in s["resources"] else {product: name}
            production.install(s, {code: dict(name=label, site="engineer", inputs=inputs,
                                              outputs={product: 2}, resources=labels)})


def producer(s, role):
    return s.get("media", {}).get("roles", {}).get(role) == "producer"


def open_channel(s, key, name):
    m = s["media"]
    m["channels"][key] = dict(name=name, opened=s["turn"], reach=0, rating=0,
                              trust=50, heat=0, income=0, shows=0, last=None)
    m["firsts"].setdefault("channel", dict(turn=s["turn"], channel=key, name=name))


def refund(s, ad):
    if "paid" in ad:
        s["people"][ad["buyer"]]["coins"] += ad["paid"]
        s["firms"][ad["firm"]]["ad_spent"] -= ad["paid"]


def close(s, key):
    m = s.get("media")
    if not m:
        return
    for channel, ad in list(m["ads"].items()):
        if channel == key or ad["firm"] == key:
            refund(s, m["ads"].pop(channel))
    if key in m["bookings"]:
        s["people"][m["bookings"][key]["uid"]]["detail"] = "Эфир отменён · канал закрыт"
    for field in ("channels", "invitations", "bookings"):
        m[field].pop(key, None)


def depart(s, uid):
    for guests in s.get("media", {}).get("invitations", {}).values():
        guests.pop(uid, None)


def advert(s, uid, key, verb, other, *price):
    """Both parties sign. Escrow is paid from the sponsor's wallet, never from turnover again."""
    m, firms, turn = s["media"], s["firms"], s["turn"]
    if not key or firms[key]["owner"] != uid:
        return
    if verb == "offer":
        if (key not in m["channels"] or key in m["ads"] or other not in firms or other == key
                or firms[other]["owner"] == uid):
            return
        m["ads"][key] = dict(firm=other, buyer=firms[other]["owner"], price=int(price[0]),
                             opens=turn+1, expires=turn+2)
        return f"Реклама {other} на {key} · предложение за {price[0]} мон."
    ad = m["ads"].get(other)
    if (not ad or ad["firm"] != key or ad["buyer"] != uid or "paid" in ad
            or not ad["opens"] <= turn <= ad["expires"]):
        return
    if verb == "decline":
        del m["ads"][other]
        return f"Реклама на {other} отклонена"
    amount, firm, buyer = ad["price"], firms[key], s["people"][uid]
    if (any(a["firm"] == key and "paid" in a for a in m["ads"].values())
            or min(buyer["coins"], firm["revenue"] - firm.get("ad_spent", 0)) < amount):
        return
    buyer["coins"] -= amount
    firm["ad_spent"] = firm.get("ad_spent", 0) + amount
    ad.update(paid=amount, opens=turn + 1, expires=turn + 3)
    return f"Реклама на {other} · в резерве {amount} мон."


def places(s):
    """Only completed addresses. A replacement building gets its own premiere."""
    result = {}
    for key, b in s["land"]["buildings"].items():
        if not b.get("level", 1):
            continue
        plot = b["plot"]
        if b.get("initiative") and s["initiatives"][plot].get("completed", s["turn"]) >= s["turn"]:
            continue
        result[plot] = dict(name=b["name"], key=key, level=b.get("level", 1))
    return result


def mayor_now(s):
    mayor = s["governance"].get("mayor")
    if mayor and mayor["starts"] <= s["turn"] <= mayor["ends"]:
        p = s["people"].get(mayor["uid"])
        if p and p["action"] != "mayor resign":
            return mayor


def order(s, uid, p, cmd):
    m = s.get("media")
    if not m or p["local"] or not p["role"] or not re.fullmatch(COMMANDS, cmd):
        return
    verb, kind, *args = cmd.split()
    key, turn = p["firm"], s["turn"]
    if verb == "guest":
        channel = args[0]
        invite = m["invitations"].get(channel, {}).get(uid)
        if not invite or not invite["opens"] <= turn <= invite["expires"]:
            return
        if kind == "no":
            invite.pop("consent", None)
            invite["expires"] = turn
            return f"Отказ от интервью на {channel}"
        if "consent" in invite:
            return
        invite.update(consent=turn + 1, expires=turn + 2)
        return f"Согласие на одно интервью на {channel}"
    if verb == "statement":
        mayor = mayor_now(s)
        if not mayor or mayor["uid"] != uid:
            return
        m["statement"] = dict(election=mayor["election"], topic=kind, turn=turn)
        return "Заявление мэра для эфира"
    if p["level"] != 2 or p["role"] not in p["skills"]:
        return
    if verb == "ad":
        return advert(s, uid, key, kind, *args)
    if not producer(s, p["role"]) or key not in m["channels"] or key in m["bookings"]:
        return
    if kind == "talk":
        guest = s["people"].get(args[0])
        if not guest or guest["local"] or args[0] == uid:
            return
    if kind == "travel":
        args[0] = args[0].upper()
        if args[0] not in places(s):
            return
    if kind == "mayor" and not mayor_now(s):
        return
    if kind == "music" and not s["stock"].get("music"):
        return
    m["bookings"][key] = dict(uid=uid, kind=kind, args=args)
    return f"Заявка на эфир · {FORMATS[kind]}"


def news(s):
    if not s["history"]:
        return "Первая смена города", 0
    h = s["history"][-1]
    facts = []
    election = h.get("governance", {}).get("election", {})
    if election.get("winner"):
        facts.append("избран мэр " + election["candidates"][election["winner"]]["login"])
    elif h.get("governance"):
        facts.append("мэрия · " + ("итоги выборов" if election else "решения за смену"))
    for code, decision in h.get("decisions", {}).items():
        facts.append(f'{code} · за {decision["yes"]}, против {decision["no"]}')
    for row in h.get("market", []):
        if row.get("paid"):
            facts.append(f'поставка · {s["resources"][row["resource"]]} × {row["amount"]}')
    for code, row in h.get("construction", {}).items():
        if row.get("work"):
            facts.append(f'стройка {code} +{row["work"]}')
    if h.get("laws"):
        facts.append("законы · " + next(iter(h["laws"])))
    if h.get("science", {}).get("gained"):
        facts.append(f'знания +{h["science"]["gained"]}')
    for a in h.get("actions", {}).values():
        if a.startswith("open "):
            facts.append("новая фирма " + a.split()[1])
        elif a == "expand":
            facts.append("расширение фирмы")
    for stats in h.get("production", {}).values():
        if stats.get("missing"):
            facts.append("нехватка · " + s["resources"][next(iter(stats["missing"]))])
    facts = list(dict.fromkeys(facts))
    points = min(3, len(facts))
    if not facts:
        change = h.get("change", {})
        key = max(("food", "wood", "energy"), key=lambda k: abs(change.get(k, 0)))
        facts.append(f'{s["resources"][key]} {change.get(key, 0):+d}')
    return f'Смена {h["turn"]} · ' + ", ".join(facts[:3]), points


def discussion(s, topic):
    if topic == "tax":
        return f'ставка {laws.value(s, "tax")}%'
    if topic == "market":
        orders = s["market"]["orders"].values()
        return f'заказов в книге · {sum(not o.get("cancelled") for o in orders)}'
    if topic == "firms":
        return f'предприятий · {len(s["firms"])}'
    if topic == "mayor":
        incumbent = mayor_now(s)
        return incumbent["login"] if incumbent else "пост свободен"
    return f'решений по стройкам за 6 смен · {sum(len(h.get("decisions", {})) for h in s["history"][-6:])}'


def split_vote(s, first, second):
    # A plot can be reused. Do not combine votes on different projects at the same address.
    choices = {}
    for row in reversed(s["history"][-6:]):
        for code in row.get("decisions", {}):
            choices.pop(code, None)
        for uid in (first, second):
            public = row.get("society", {}).get("results", {}).get(uid, {})
            words = public.get("policy", row.get("actions", {}).get(uid, "")).split()
            if words[:1] != ["vote"]:
                continue
            for code, choice in zip(words[1::2], words[2::2]):
                code = code.upper()
                pair = choices.setdefault(code, {})
                pair[uid] = choice
                if len(set(pair.values())) > 1:
                    return code


def interview(s, key, guest, topic):
    m, turn = s["media"], s["turn"]
    invites = m["invitations"].setdefault(key, {})
    invite = invites.get(guest, {})
    person = s["people"].get(guest)
    if (not person or invite.get("topic") != topic or "consent" not in invite
            or not invite["consent"] <= turn <= invite["expires"]):
        if person and not invite:
            invites[guest] = dict(opens=turn+1, expires=turn+2, topic=topic)
        return dict(title=f"Обзор · {TOPICS[topic]} · {discussion(s, topic)}"), 0
    del invites[guest]
    # Report a real difference of opinion only when both recorded votes exist.
    host = m["bookings"][key]["uid"]
    opposed = split_vote(s, host, guest) if topic == "vote" else None
    rival = person["firm"] and person["firm"] != key and s["firms"][person["firm"]]["role"] == s["firms"][key]["role"]
    label = f" · разные голоса по {opposed}" if opposed and topic == "vote" else (
        " · два телеканала" if rival and topic == "firms" else
        " · действующий мэр" if topic == "mayor" and (mayor_now(s) or {}).get("uid") == guest else "")
    detail = label or " · " + discussion(s, topic)
    return dict(title=f'{TOPICS[topic]} · {person["name"]}{detail}', guest=guest), 4 if label else 2


def segment(s, key, booking):
    kind, args = booking["kind"], booking["args"]
    if kind == "news":
        title, points = news(s)
        return dict(title=title), points
    if kind == "talk":
        return interview(s, key, *args)
    if kind == "travel":
        plot = args[0]
        place = places(s)[plot]
        past = s["media"]["places"].get(plot)
        first = not past or past["building"] != place
        visits = [] if first else past["channels"]
        s["media"]["places"][plot] = dict(building=place, channels=([key] + [x for x in visits if x != key])[:8])
        return dict(title=f'{plot} · {place["name"]}', plot=plot, premiere=first), 4 if first else 0
    if kind == "mayor":
        mayor = mayor_now(s)
        info = s["media"].get("statement", {})
        topic = info.get("topic") if info.get("election") == mayor["election"] else None
        subject = s["resources"][mayor["resource"]]
        fact = {"reserve": f'резерв · {subject} × {mayor["reserve"]}',
                "priority": f'приоритет · {mayor["priority"] or "не задан"}'}.get(
                    topic, f'цель · {subject} {s["stock"][mayor["resource"]]}/{mayor["target"]}')
        return dict(title=f'{mayor["login"]} · {fact}', election=mayor["election"]), 3
    track = s["media"].get("track", {})
    title = track.get("title", "Запись из каталога")
    return dict(title=title, track=track.get("turn", 0)), 2 + int(track.get("equipped", False))


def budget(s):
    t = s["treasury"]
    # Never turn tax collection back on to finance a private channel.
    return min(MAX_PAY, max(0, t["available"] - t["target"]))


def distribute(total, weights, turn):
    """Largest remainders with rotating tie breaks. A channel cannot spend a whole shared pool twice."""
    if not weights:
        return {}
    keys = sorted(weights)
    parts = sum(weights.values())
    shares = {k: total * w // parts for k, w in weights.items()}
    order = keys[turn % len(keys):] + keys[:turn % len(keys)]
    order.sort(key=lambda k: total * weights[k] % parts, reverse=True)
    for key in order[:total - sum(shares.values())]:
        shares[key] += 1
    return shares


def rate(channel, show, points, boost=0):
    prior = channel["last"]
    repeat = bool(prior and prior["kind"] == show["kind"] and
                  prior.get("guest") == show.get("guest") and prior.get("plot") == show.get("plot")
                  and show["turn"] == prior["turn"] + 1)
    streak = min(3, prior.get("repeat", 0) + 1) if repeat else 0
    gain = 2 if show["kind"] == "news" or (points and show["kind"] != "music") else 0
    channel["trust"] = min(100, max(0, channel["trust"] + gain - 3 * streak))
    channel["heat"] = min(100, channel["heat"] + points * (4 if show["kind"] in ("talk", "music") else 2))
    score = 22 + 8 * points + channel["trust"] // 4 + channel["heat"] // 5
    score += score * boost // 100
    adjusted = min(100, score) // (1 + streak)
    rating = (channel["rating"] + 2 * adjusted) // 3
    show.update(repeat=streak, rating=rating, trust=channel["trust"], heat=channel["heat"])
    return max(1, rating)


def settle(s, hungry, production_report, services, log, projection=None):
    m = s.get("media")
    if not m:
        return {}
    turn = s["turn"]
    # Protect the coming meal, defer newly produced or imported materials to the next shift.
    available = production.unallocated(s["stock"], production_report)
    for service in services.values():
        for code, n in service["made"].items():
            available[code] = max(0, available[code] - n)
    active = sum(1 for p in s["people"].values() if p["local"] or p["action"])
    available["energy"] = max(0, available["energy"] - (active + 3) // 4)
    for channel in m["channels"].values():
        channel["heat"] = max(0, channel["heat"] - 5)
    shows, weights, report = {}, {}, {}
    for key, booking in m["bookings"].items():
        uid, kind, args = booking["uid"], booking["kind"], booking["args"]
        p = s["people"][uid]
        inputs = {"travel": {"energy": 1}, "music": {"music": 1}}.get(kind, {})
        missing = {k: n for k, n in inputs.items() if available.get(k, 0) < n}
        unavailable = ((kind == "travel" and args[0] not in places(s))
                       or (kind == "mayor" and not mayor_now(s)) or (kind == "talk" and args[0] not in s["people"]))
        if projection:
            projection.charge(uid, inputs, missing, hungry or unavailable)
        if missing or unavailable or hungry:
            reason = ("не хватает пайков" if hungry else "сюжет недоступен" if unavailable
                      else "не хватает " + production.describe(s, missing, "×"))
            p["detail"] = "Эфир отменён · " + reason
            report.setdefault("blocked", {})[key] = dict(uid=uid, reason=reason)
            log(s, f'{key} · {p["detail"]}', uid)
            continue
        for code, n in inputs.items():
            available[code] -= n
            s["stock"][code] -= n
        channel = m["channels"][key]
        item, points = segment(s, key, booking)
        shows[key] = dict(item, channel=key, name=channel["name"], turn=turn, uid=uid,
                          host=p["name"], kind=kind, used=inputs)
        weights[key] = rate(channel, shows[key], points, life.rate(s, uid, "air"))
    m["bookings"] = {}

    # The same audience and public commission are divided among simultaneous shows.
    audience = len(s["people"]) + min(s["built"], len(land.PROJECTS)) + sum(
        2 for b in s["initiatives"].values() if b.get("completed") and b["template"] == "television")
    reach = distribute(audience, weights, turn)
    requests = {k: min(MAX_PAY, w // 15) for k, w in weights.items()
                if w >= 15 and reach[k] and shows[k]["repeat"] < 2}
    # Air replaces ordinary paid work. All studios share one specialist's wage,
    # topped up by surplus commission, never more than MAX_PAY in total.
    total = min(sum(requests.values()), BASE_PAY + budget(s), MAX_PAY)
    payroll = distribute(total, requests, turn)
    fees = distribute(min(budget(s), total), {k: v for k, v in payroll.items() if v}, turn)
    for key, show in shows.items():
        channel, firm, uid = m["channels"][key], s["firms"][key], show["uid"]
        ad = m["ads"].get(key)
        sponsor = 0
        if ad and "paid" in ad and ad["opens"] <= turn <= ad["expires"] and reach[key]:
            sponsor = m["ads"].pop(key)["paid"]
            show.update(sponsor=ad["firm"], sponsor_owner=ad["buyer"])
        fee = fees.get(key, 0)
        gross = payroll.get(key, 0) + sponsor
        dividend = int(gross >= 2)
        s["people"][uid]["coins"] += gross - dividend
        s["people"][firm["owner"]]["coins"] += dividend
        firm["revenue"] += gross
        firm["dividends"] += dividend
        show.update(reach=reach[key], public=fee, wage=gross - fee - sponsor, advertising=sponsor, income=gross)
        channel.update(last=show, reach=reach[key], rating=show["rating"],
                       shows=channel["shows"] + 1, income=channel["income"] + gross)
        m["firsts"].setdefault(show["kind"], dict(turn=turn, channel=key, uid=uid, name=channel["name"]))
        m["archive"].append(show)
        detail = f'{FORMATS[show["kind"]]} · {show["title"]} · рейтинг {show["rating"]} · доход {gross}'
        s["people"][uid]["detail"] = detail
        log(s, f'{channel["name"]} · {detail}', uid)
        mastery.note(s, uid, "broadcast", int(not show["repeat"]))
    del m["archive"][:-ARCHIVE]
    mayor_shows = [r for r in shows.values() if r["kind"] == "mayor" and r["reach"]]
    if mayor_shows:
        viewers = sum(row["reach"] for row in mayor_shows)
        weighted = sum(row["rating"] * row["reach"] for row in mayor_shows)
        m["approval"] = dict(election=mayor_shows[0]["election"], rating=weighted // viewers, turn=turn)
    if shows:
        report.update(shows=shows, audience=audience, public=sum(fees.values()))
    for key, invites in m["invitations"].items():
        m["invitations"][key] = {u: b for u, b in invites.items() if turn < b["expires"]}
    m.pop("statement", None)
    # A recording is a game resource. The title identifies a real batch, without storing audio.
    recorded = sum(row["made"].get("music", 0) for row in [*production_report.values(), *services.values()])
    if recorded:
        m["track"] = dict(turn=turn, title=f"Песня смены №{turn}", equipped=bool(available.get("instruments")),
                          units=recorded)
        report["track"] = m["track"]
    return report


def expire_ads(s, report):
    # After tax assessment, so a returned deposit never becomes taxable pay.
    ads = s.get("media", {}).get("ads", {})
    for key, ad in list(ads.items()):
        if s["turn"] >= ad["expires"]:
            refund(s, ads.pop(key))
            if "paid" in ad:
                report.setdefault("refunds", {})[key] = ad["paid"]


def board(s):
    m = s.get("media")
    if not m:
        return []
    lines = ["", "## Телевидение и культура", "",
             f"Все каналы делят до {min(MAX_PAY, BASE_PAY + budget(s))} мон. за смену без рекламы. "
             f"Из них до {budget(s)} мон. из излишка казны. Один эфир на канал.",
             "Команды · `air news`, `air travel A1`, `air talk ID market`, `air mayor`, `air music`."]
    if not m["channels"]:
        lines.append("Первый канал ещё не открыт. Нужен диплом продюсера.")
    for key, ch in m["channels"].items():
        owner = s["people"][s["firms"][key]["owner"]]["name"]
        lines.append(f'- {ch["name"]} · `{key}` · {owner} · рейтинг {ch["rating"]} · '
                     f'зрители {ch["reach"]} · доверие {ch["trust"]} · ажиотаж {ch["heat"]} · '
                     f'доход за всё время {ch["income"]} мон.')
    for key, ad in m["ads"].items():
        state = "оплачено" if "paid" in ad else "предложение"
        lines.append(f'- Реклама · {ad["firm"]} → {key} · {state} · {ad["price"]} мон. до смены {ad["expires"]}')
    for key, guests in m["invitations"].items():
        for uid, g in guests.items():
            state = "согласие" if "consent" in g else "приглашение"
            lines.append(f'- {key} · {state} · {s["people"][uid]["name"]} · {TOPICS[g["topic"]]} до смены {g["expires"]}')
    if m.get("track"):
        lines.append(f'- {m["track"]["title"]} · записей {m["track"]["units"]}')
    if m["approval"] and m["approval"]["election"] == (mayor_now(s) or {}).get("election"):
        lines.append(f'- Рейтинг эфиров мэра · {m["approval"]["rating"]} из 100 · смена {m["approval"]["turn"]}')
    for kind, item in m["firsts"].items():
        lines.append(f'- Впервые · {FORMATS.get(kind, "Телеканал")} · {item["name"]} · смена {item["turn"]}')
    for show in reversed(m["archive"][-8:]):
        lines.append(f'- Смена {show["turn"]} · {show["name"]} · {FORMATS[show["kind"]]} · '
                     f'{show["title"]} · {show["host"]} · рейтинг {show["rating"]} · '
                     f'доход {show["income"]} мон.' + (f' · реклама {show["sponsor"]}' if show.get("sponsor") else ""))
    return lines
