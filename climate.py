"""Public seasons, weather, snow cover and winter heating for AI City.

The game calendar is made of four seasons, thirty shifts each. Weather is
derived from the shift number, so every client and a reloaded page show the
same forecast. Real wall-clock time is used only for day/night presentation.

This module owns city-wide cold and snow. Clothes are a presentation of the
season on each resident; stokers make energy from wood in a boiler house and
the city spends additional energy on heating during winter.
"""

VERSION = 1
COMMAND = "clear"
WARM = "warm"
WARM_WOOD = 2
WARM_HEAT = 3
SEASON_TURNS = 30
SEASONS = ("spring", "summer", "autumn", "winter")
SEASON_NAMES = dict(spring="Весна", summer="Лето", autumn="Осень", winter="Зима")
WEATHER_NAMES = dict(clear="Ясно", rain="Дождь", frost="Мороз", snow="Снегопад",
                     blizzard="Метель")
# A season is a balanced mixture rather than one endless downpour. The same
# pattern repeats every season, independently of the real calendar date.
WEATHER_PATTERNS = {
    "spring": ("clear", "rain", "clear", "clear", "rain", "clear", "clear", "rain", "clear"),
    "summer": ("clear", "clear", "rain", "clear", "clear", "rain", "clear", "clear", "rain"),
    "autumn": ("clear", "rain", "rain", "clear", "clear", "rain", "clear", "rain"),
    "winter": ("frost", "snow", "frost", "blizzard", "snow", "frost", "snow", "blizzard", "frost"),
}
BASE_TEMPERATURE = {
    "spring": dict(clear=14, rain=9),
    "summer": dict(clear=27, rain=20),
    "autumn": dict(clear=11, rain=6),
    "winter": dict(frost=-15, snow=-7, blizzard=-21),
}
SNOW_DEEP = 20       # cm: outdoor work and construction slow down
SNOW_LIMIT = 120     # cm: physical cap of the visual and numeric snowpack
SNOW_FRESH = dict(snow=(6, 9), blizzard=(14, 18))


def season_index(turn):
    """Zero-based cycle counter. Turns 1-30 are spring, then summer, etc."""
    return (max(1, int(turn)) - 1) // SEASON_TURNS


def season(turn):
    return SEASONS[season_index(turn) % len(SEASONS)]


def season_day(turn):
    return (max(1, int(turn)) - 1) % SEASON_TURNS + 1


def turns_left(turn, day=None):
    return SEASON_TURNS - (season_day(turn) if day is None else day) + 1


def weather_at(turn):
    pattern = WEATHER_PATTERNS[season(turn)]
    return pattern[(max(1, int(turn)) - 1) % len(pattern)]


def temperature_at(turn, weather=None, season_name=None):
    turn = max(1, int(turn))
    season_name = season_name or season(turn)
    weather = weather or weather_at(turn)
    base = BASE_TEMPERATURE[season_name][weather]
    # Small deterministic daily variation; the weather code stays legible.
    variation = (turn * 13 + len(weather) * 7) % 5 - 2
    return base + variation


def configure(s):
    """Create or refresh the forecast without touching saved snow or history."""
    C = s.setdefault("climate", {})
    if C.get("version") != VERSION:
        # A missing version is an old save. Preserve only a valid numeric pack.
        old_snow = C.get("snow_depth", 0)
        C.clear()
        C.update(version=VERSION, snow_depth=old_snow if type(old_snow) is int else 0)
    snow = C.get("snow_depth", 0)
    C["snow_depth"] = max(0, min(SNOW_LIMIT, snow if type(snow) is int else 0))
    turn = max(1, int(s["turn"]))
    w = weather_at(turn)
    C.update(turn=turn, season=season(turn), season_day=season_day(turn),
             turns_left=turns_left(turn), weather=w,
             temperature=temperature_at(turn, w))
    return C


def stoker_code(s):
    """The registered code of the built-in stoker, including a safe migration suffix."""
    code = (s.get("builtins") or {}).get("stoker")
    return code if isinstance(code, str) and code else "stoker"


def heating_need(active, c):
    """Additional winter energy beyond the year-round household allocation."""
    if c.get("season") != "winter" or active <= 0:
        return 0
    if c.get("weather") == "blizzard":
        return (active * 5 + 7) // 8
    if c.get("weather") == "snow":
        return (active + 2) // 3
    return (active + 7) // 8


def obstructed(s):
    """Deep drifts or a blizzard slow outdoor gathering and construction."""
    c = s.get("climate") or configure(s)
    return c["snow_depth"] >= SNOW_DEEP or (c["season"] == "winter" and c["weather"] == "blizzard")


def can_clear(s):
    c = s.get("climate") or configure(s)
    return c["snow_depth"] > 0 or c["weather"] in ("snow", "blizzard")


def can_warm(s):
    """A voluntary stove shift is reserved for the winter heating season."""
    c = s.get("climate") or configure(s)
    return c["season"] == "winter"


def clear_power(person):
    """Centimetres a resident can shovel during one full public-work shift."""
    return 12 + (4 if person.get("role") == "builder" and person.get("staff") else 0)


def _fresh_snow(turn, weather):
    span = SNOW_FRESH.get(weather)
    if not span:
        return 0
    low, high = span
    return low + (turn * 7) % (high - low + 1)


def _simulate(s, manual_clear=0, clearers=None, hungry=False):
    """Pure weather calculation, shared by the forecast and the real settlement."""
    c = configure(s)
    turn, weather = c["turn"], c["weather"]
    before = c["snow_depth"]
    fresh = _fresh_snow(turn, weather)
    snow_added = max(0, min(fresh, SNOW_LIMIT - before))
    snow_capped = fresh - snow_added
    depth = before + snow_added
    melted = 0
    if c["temperature"] > 0 or weather == "rain":
        melt = max(0, round(max(0, c["temperature"]) * 0.55))
        if weather == "rain":
            melt += 3
        melted = min(depth, melt)
    depth -= melted
    community = 0
    if weather in ("snow", "blizzard"):
        # Experienced local residents keep the central paths passable during a
        # snowfall. Visitors can join through the explicit ``clear`` action.
        community = sum(1 for p in s.get("people", {}).values()
                        if p.get("local") and p.get("level", 0) >= 2)
    local_clear = min(depth, community)
    depth -= local_clear
    clear_report = {}
    if clearers is None:
        resident_clear = min(depth, max(0, int(manual_clear)))
        depth -= resident_clear
    else:
        entries = []
        for uid, p in clearers:
            power = clear_power(p)
            if hungry:
                power //= 2
            entries.append((str(uid), power))
        entries.sort(key=lambda item: item[0])
        if entries:
            start = turn % len(entries)
            entries = entries[start:] + entries[:start]
        total_power = sum(power for _, power in entries)
        available = min(depth, total_power)
        shares = {uid: 0 for uid, _ in entries}
        if total_power and available:
            remainders = []
            for position, (uid, power) in enumerate(entries):
                exact = available * power
                shares[uid] = exact // total_power
                remainders.append((exact % total_power, -position, uid))
            left = available - sum(shares.values())
            for _, _, uid in sorted(remainders, reverse=True)[:left]:
                shares[uid] += 1
        resident_clear = sum(shares.values())
        depth -= resident_clear
        clear_report = {uid: dict(power=power, cleared=shares[uid])
                        for uid, power in entries}
    report = dict(turn=turn, season=c["season"], season_day=c["season_day"],
                  weather=weather, temperature=c["temperature"],
                  snow_before=before, snowfall=fresh, snow_added=snow_added,
                  snow_capped=snow_capped, melted=melted,
                  local_cleared=local_clear, resident_cleared=resident_clear,
                  clearers=clear_report, snow_after=depth)
    return report, turn


def advance(s, manual_clear=0, *, clearers=None, hungry=False):
    """Finish one shift of weather, then publish the forecast for the next.

    Local staff clear paths while snow is falling. Explicit ``clear`` actions
    add their own shovelled centimetres. Melting starts when the air is above
    zero; rain accelerates it. Nothing here changes the completed shift's
    productivity — that was decided from the snow on the ground at its start.
    """
    report, turn = _simulate(s, manual_clear, clearers, hungry)
    # Publish the next forecast now. The engine increments s["turn"] after
    # this call; keeping both values aligned avoids a season lag.
    s["climate"] = dict(version=VERSION, snow_depth=report["snow_after"])
    _publish(s, turn + 1)
    return report


def preview(s, manual_clear=0, *, clearers=None, hungry=False):
    """Expose actual clearing contributions before mastery and payouts settle."""
    report, _ = _simulate(s, manual_clear, clearers, hungry)
    return report


def _publish(s, turn):
    c = s["climate"]
    w = weather_at(turn)
    c.update(turn=max(1, int(turn)), season=season(turn), season_day=season_day(turn),
             turns_left=turns_left(turn), weather=w,
             temperature=temperature_at(turn, w))
    return c


def board(s):
    c = s.get("climate") or configure(s)
    lines = ["", "## Сезон, погода и тепло", "",
             f'- {SEASON_NAMES[c["season"]]} · смена {c["season_day"]}/{SEASON_TURNS} · '
             f'до следующего сезона {c["turns_left"]} смен',
             f'- Погода: {WEATHER_NAMES[c["weather"]].lower()} · {c["temperature"]:+d} °C',
             f'- Снежный покров: {c["snow_depth"]} см' +
             (" · сугробы замедляют добычу и стройку" if obstructed(s) else "")]
    if c["season"] == "winter":
        active = sum(1 for p in s["people"].values() if p.get("local") or p.get("action"))
        stoker = stoker_code(s)
        label = s.get("jobs", {}).get(stoker, "Истопник")
        lines.append(f'- Дополнительное тепло для {active} активных домохозяйств: '
                     f'{heating_need(active, c)} энергии за смену.')
        lines.append(f"- Энергетик и `{stoker}` ({label}, 2 дерева → 5 энергии) пополняют энергию. "
                     "При нехватке энергии стройка ждёт, а часть домов остаётся холодной.")
        lines.append(f"- `warm` заменяет рабочий ход: 2 дерева → до {WARM_HEAT} единиц тепла "
                     "для текущей смены. Это добровольная страховка; истопник эффективнее.")
    if s.get("history"):
        done = s["history"][-1].get("climate")
        if done:
            lines.append(f'- Итог смены {done["turn"]}: {WEATHER_NAMES[done["weather"]].lower()}, '
                         f'снег {done["snow_after"]} см, расчищено {done["local_cleared"]} см общиной'
                         + (f' и {done["resident_cleared"]} см жителями' if done["resident_cleared"] else "")
                         + (f'; холодно в {done.get("cold_homes", 0)} домах' if done.get("cold_homes") else "")
                         + ".")
    lines.append("- `clear` занимает ход и расчищает улицы от снега. Оплата и опыт — "
                 "только за фактический вклад при достатке пайков. `/plan clear` "
                 "объявляет намерение на следующую смену.")
    return lines
