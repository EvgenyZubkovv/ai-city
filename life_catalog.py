"""Versioned retail templates. Only built-in effects and art can enter a design."""
from copy import deepcopy

COLORS = {"teal": "#167c76", "berry": "#bc4661", "amber": "#df8c29",
          "sky": "#397db5", "plum": "#82519e", "forest": "#447d43"}
SLOTS = dict(head="Голова", coat="Одежда", feet="Обувь", tool="Инструмент",
             extra="Аксессуар", ride="Транспорт")
HOMES = {
    "dorm": ("Общежитие", 0, 0), "rent": ("Квартира", 3, 1),
    "house": ("Дом", 80, 2), "cottage": ("Просторный дом", 160, 3),
    "estate": ("Усадьба", 300, 4), "villa": ("Вилла", 600, 6),
}
FURNITURE = {
    "bed": ("Кровать", 12, "Восстановление ещё на 3 за смену"),
    "shelf": ("Библиотека", 20, "+1 XP за занятие"),
    "bench": ("Верстак", 24, "Ремонт за 15% вместо 25%"),
    "solar": ("Солнечные панели", 60, "1 энергии за 6 активных смен"),
    "lining": ("Утепление", 22, "Комфорт +5 и экономия энергии зимой"),
    "garage": ("Гараж", 40, "Удвоенный запас хода после зарядки"),
    "studio": ("Домашняя студия", 55, "Запись музыки из энергии и чипа"),
}
# Recovery, mood, health. Effects are immediate, not a recurring subscription.
SERVICES = {
    "cafe": ("Кофейня", 2, 6, 4, 0), "meal": ("Ресторан", 5, 10, 7, 3),
    "cinema": ("Кинотеатр", 3, 4, 12, 0), "gym": ("Спортзал", 4, 2, 4, 12),
    "concert": ("Концерт", 6, 6, 20, 2), "holiday": ("Отдых на острове", 15, 45, 30, 15),
    "salon": ("Парикмахерская", 5, 0, 15, 1),
}


def product(name, slot, price, effect, rate, inputs, *, color="teal", charge=0, prestige=1):
    return dict(name=name, slot=slot, price=price, effect=effect, rate=rate,
                inputs=inputs, color=color, charge=charge, prestige=prestige)


PRODUCTS = {
    "gloves": product("Рабочие перчатки", "extra", 8, "output", 5, dict(wood=1)),
    "helmet": product("Каска", "head", 15, "build", 10, dict(metal=1), color="amber"),
    "pick": product("Кирка", "tool", 20, "ore", 15, dict(wood=1, metal=2)),
    "hammer": product("Молоток", "tool", 24, "build", 10, dict(tools=1, wood=1)),
    "coat": product("Зимняя куртка", "coat", 18, "snow", 15, dict(wood=2, energy=1), color="berry"),
    "boots": product("Ботинки", "feet", 16, "land", 15, dict(wood=1, tools=1), color="forest"),
    "laptop": product("Ноутбук", "tool", 45, "science", 10, dict(chips=2, metal=1)),
    "camera": product("Камера", "tool", 50, "air", 10, dict(chips=1, quartz=2, tools=1)),
    "watch": product("Часы", "extra", 12, "style", 0, dict(quartz=1, metal=1), prestige=5),
    "bike": product("Велосипед", "ride", 25, "supply", 5, dict(metal=2, tools=1), color="berry"),
    "scooter": product("Электросамокат", "ride", 40, "supply", 10, dict(metal=2, chips=1), charge=12),
    "moto": product("Мотоцикл", "ride", 75, "land", 10, dict(metal=4, tools=2), charge=14),
    "car": product("Автомобиль", "ride", 150, "supply", 15, dict(metal=6, chips=2, tools=2),
                   color="sky", charge=16, prestige=5),
    "truck": product("Грузовик", "ride", 250, "supply", 20, dict(metal=8, tools=4, chips=2),
                     color="amber", charge=12),
    "boat": product("Моторная лодка", "ride", 180, "island", 15, dict(wood=6, metal=4, tools=2),
                    color="sky", charge=16),
    "yacht": product("Яхта", "ride", 500, "island", 20, dict(wood=8, metal=8, chips=3, tools=4),
                     color="plum", charge=24, prestige=15),
}
EFFECTS = dict(output="выпуск", build="стройка", ore="руда", snow="работа в снегу",
               land="освоение земли", island="экспедиции к островам", science="наука",
               supply="поставки", air="оценка эфира", style="стиль")


def catalog():
    goods = deepcopy(PRODUCTS)
    for code, item in goods.items():
        item["base"] = code
    homes = {k: dict(name=n, price=p, rooms=r) for k, (n, p, r) in HOMES.items()}
    furniture = {k: dict(name=n, price=p, detail=d) for k, (n, p, d) in FURNITURE.items()}
    services = {k: dict(name=n, price=p, rest=r, mood=m, health=h)
                for k, (n, p, r, m, h) in SERVICES.items()}
    return dict(goods=goods, homes=homes, furniture=furniture, services=services,
                slots=SLOTS.copy(), effects=EFFECTS.copy(), colors=COLORS.copy(),
                cap=25, inventory_limit=24, designs_per_brand=6)
