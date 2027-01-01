"""Advisory analysis of current stock and unpaid stages. No reservation or automatic orders."""
from collections import Counter, defaultdict

import facilities
import contracts
import labor
from civic_requests import matches
from voting import pending as awaiting_vote
from production import GATHERING, flows, describe


def sources(s):
    """Expose alternative recipes and capacities separately from actual booked production."""
    routes = defaultdict(list)
    people = list(s["people"].values())

    def add_role(role, inputs, outputs):
        ready = sum(role in p.get("skills", ()) and p["level"] == 2 and
                    (p["local"] or p["last"] >= max(1, s["turn"] - 1)) for p in people)
        qualified = sum(role in p.get("skills", ()) for p in people)
        can_train = sum(not p["local"] and role not in p.get("skills", ()) for p in people)
        for key, n in outputs.items():
            routes[key].append(dict(role=role, ready=ready, qualified=qualified, can_train=can_train,
                                    inputs=inputs, batch=n))

    for role, (key, _, n) in GATHERING.items():
        add_role(role, {}, {key: n})
    for role, recipe in s["recipes"].items():
        add_role(role, *flows(recipe))
    for plot, site in s["initiatives"].items():
        service = site.get("service", {})
        if not service:
            continue
        kind = service["kind"]
        for key, n in service["imports" if kind == "trade" else "outputs"].items():
            option = dict(plot=plot, kind=kind, batch=n, inputs=service.get("inputs", {}),
                          built=bool(site.get("completed")), booked="booking" in site)
            if kind == "trade":
                option["exports"] = {k: v for k, v in service["exports"].items() if k != key}
            routes[key].append(option)
    return routes


def chain(stock, routes, missing):
    """A bounded graph, including alternative sources. Quantities on edges are per batch."""
    graph, queue = {}, list(missing)
    while queue:
        key = queue.pop(0)
        if key in graph:
            continue
        options = []
        for source in routes.get(key, ()):
            gaps = {k: n - stock.get(k, 0) for k, n in source["inputs"].items() if n > stock.get(k, 0)}
            options.append(dict(source, missing=gaps))
            queue.extend(gaps)
        graph[key] = options
    return graph


def pressure(s):
    """Flag a repeated net decline that would exhaust stock over one more equal window."""
    history = s.get("history", [])[-6:]
    result = {}
    for key, stock in s["stock"].items():
        changes = [r["change"][key] for r in history if key in r.get("change", {})]
        lost = -sum(changes)
        if len(changes) >= 3 and sum(n < 0 for n in changes) >= 2 and lost >= max(stock, 1):
            result[key] = dict(lost=lost, shifts=len(changes), stock=stock)
    return result


def outlook(s):
    stock, sites, required, potential = s["stock"], {}, Counter(), Counter()
    data = s.get("society", {})
    for plot, site in s["initiatives"].items():
        if site.get("completed"):
            continue
        index = site["progress"] // site["work"]
        cost, held = contracts.split(s, plot, contracts.requirements(site))
        ballot = site.get("ballot", {})
        pending = awaiting_vote(site)
        (potential if pending else required).update(cost)
        sites[plot] = dict(pending=pending, stage=index + 1, remaining=dict(cost), last=site["last"],
                           missing={k: n - stock[k] for k, n in cost.items() if n > stock[k]},
                           deadline=ballot.get("closes") if pending else site["last"] + site["idle"])
        if held:
            sites[plot]["reserved"] = held
    # Consider simultaneous demand without allocating the same stock to multiple projects.
    short = {k: n - stock[k] for k, n in required.items() if n > stock[k]}
    combined = {k: n - stock[k] for k, n in (required + potential).items() if n > stock[k]}
    goals = data.get("plans", {}).get("goals", {})
    trend = pressure(s)
    # A shortage can originate in a failed batch or a paid market order, even without a building.
    orders, blocked = Counter(), Counter()
    for order in s.get("market", {}).get("orders", {}).values():
        if not order.get("cancelled"):
            orders[order["resource"]] += order["remaining"]
    if s.get("history"):
        for category in ("production", "services"):
            for row in s["history"][-1].get(category, {}).values():
                blocked.update(row.get("missing", {}))
    roots = dict.fromkeys([*combined, *trend, *orders, *blocked])
    for order in s.get("contracts", {}).get("orders", {}).values():
        if not order.get("ending"):
            roots[order["resource"]] = None
    for g in goals.values():
        if g["kind"] == "stock":
            roots[g["key"]] = None
        for task in g["steps"].values():
            if task["kind"] == "supply" and not task.get("done"):
                roots[task["key"]] = None
    unanswered = {}
    for key, case in data.get("requests", {}).items():
        if not any(matches(data, case, code, i)
                   for code, group in data["groups"].items()
                   for i in range(1, len(group["services"]) + 1)):
            unanswered[key] = case["metric"]
    return dict(sites=sites, shortage=short, including_votes=combined, pressure=trend,
                orders=dict(orders), blocked=dict(blocked),
                routes=chain(stock, sources(s), roots) if roots else {}, problems=dict(data.get("problems", {})),
                unserved=unanswered)


def publish(s):
    plans = s.get("society", {}).get("plans")
    if plans is not None:
        plans["needs"] = outlook(s)
        if "labor" in s:
            s["labor"]["analysis"] = analyze(s, plans["needs"])


def board(s):
    needs = s.get("society", {}).get("plans", {}).get("needs")
    if not needs:
        return []
    lines = ["", "### Потребности города", "",
             "Потребности неоплаченных этапов с учётом уже отложенных для них поставок."]
    for plot, site in needs["sites"].items():
        status = "на голосовании" if site["pending"] else "в работе"
        missing = describe(s, site["missing"], "×") or "хватает на все этапы"
        lines.append(f'- {plot} · {status} · до смены {site["deadline"]} · дефицит по проекту · {missing}')
    for name, items in (("По принятым проектам", needs["shortage"]),
                        ("Если пройдут все голосования", needs["including_votes"])):
        if items:
            lines.append(f'- {name} · не хватает {describe(s, items, "×")}')
    for key, t in needs["pressure"].items():
        lines.append(f'- {s["resources"][key]} · за {t["shifts"]} смен −{t["lost"]}, осталось {t["stock"]}. '
                     'Если темп сохранится, запас иссякнет.')
    for key, options in needs["routes"].items():
        ways = []
        for item in options:
            if "role" in item:
                title = f'{s["jobs"][item["role"]]} · активных специалистов {item["ready"]}'
                if not item["ready"]:
                    title += f' · могут учиться {item["can_train"]}'
            else:
                title = item["plot"] + ("" if item["built"] else " (строится)")
            if item["missing"]:
                title += " · нужно ещё " + describe(s, item["missing"], "×")
            ways.append(title)
        lines.append(f'- {s["resources"][key]} ← ' + (" / ".join(ways) or "нет известного источника"))
    for key, metric in needs["unserved"].items():
        lines.append(f'- {key} · нет подходящей услуги · {s["society"]["names"][metric]}')
    return lines + labor.board(s)


def estimate(s, plan, command):
    cost = Counter()
    for stage in plan["stages"]:
        cost.update(stage["cost"])
    return dict(command=command, cost=dict(cost), work=len(plan["stages"]) * s["construction"]["work"],
                fee=s["construction"]["fee"], missing={k: n - s["stock"][k] for k, n in cost.items()
                                                      if n > s["stock"][k]})


def workshop(s, key, role, sites, spare):
    """One feasible catalog recipe by value, even if the primary chain lacks an ingredient."""
    rules = s["construction"]
    plot = next((p for p in sites if not rules["plans"][role]["coastal"]
                 or rules["sites"][p] == "coast"), None)
    if not plot:
        return
    values = rules["services"]["values"]
    options = []
    for src, n in spare.items():
        if src == key or src not in values:
            continue
        amount = (values[key] + values[src] - 1) // values[src]
        if 1 <= amount <= min(n, 8):
            options.append((n // amount, src, amount))
    if not options:
        return
    _, src, amount = max(options)
    params = [plot, "make", role, f"{src}:{amount}", key + ":1", "Артель-" + plot]
    proposal = facilities.design(rules, params)
    if proposal:
        return dict(estimate(s, proposal[2], "design " + " ".join(params)), inputs={src: amount}, batch=1)


def analyze(s, needs):
    data = s["labor"]
    # Eligible by diploma, recently seen, booked and free are distinct counts.
    roles = {}
    recent = max(1, s["turn"] - 1)
    for role in s["jobs"]:
        count = Counter()
        for uid, p in s["people"].items():
            primary = p["role"] == role and p["level"] == 2
            count["primary"] += primary
            if p["local"]:
                count["local"] += primary
                continue
            if role in p["skills"] and p["level"] == 2:
                count["qualified"] += 1
                if p["last"] >= recent:
                    count["active"] += 1
                    count["free"] += uid not in s["claimed"]
                    count["secondary"] += not primary
            elif p["level"] == 2 and role not in p["skills"]:
                count["can_train"] += 1
            if role in data["lessons"].get(uid, {}) or (p["role"] == role and p["level"] < 2):
                count["learning"] += 1
        for job in data["jobs"].values():
            if job["role"] == role:
                count["contracts" if job.get("worker") else "open"] += 1
        roles[role] = dict(count)
    rules = s["construction"]
    sites = sorted(rules["sites"].keys() - s["initiatives"].keys(),
                   key=lambda k: (rules["sites"][k] == "coast", k))
    coast = next((k for k in sites if rules["sites"][k] == "coast"), None)
    port = rules["services"]["port"]
    trade = port["service"]
    # Compare one lot against remaining construction stages, basic provisions and the export floor.
    held = Counter()
    for project in needs["sites"].values():
        held.update(project["remaining"])
    held.update(facilities.reserve(len(s["people"])))
    mayor = s["governance"].get("mayor")
    if mayor and mayor["reserve"]:
        held[mayor["resource"]] = max(held[mayor["resource"]], mayor["reserve"])
    spare = {k: max(0, n - held[k]) for k, n in s["stock"].items() if k not in needs["pressure"]}
    choices = {}
    for key, sources_for_key in needs["routes"].items():
        row = choices[key] = dict(production=[], orders=needs["orders"].get(key, 0),
                                  blocked=needs["blocked"].get(key, 0))
        for src in sources_for_key:
            if "role" not in src:
                continue
            role = src["role"]
            stats = roles[role]
            stats.setdefault("needed", []).append(key)
            staff = stats.get("local", 0) + stats.get("active", 0)
            if not staff:
                stats["shortage"] = True
            row["production"].append(dict(role=role, batch=src["batch"],
                practice=max(1, src["batch"] // 2), inputs=src["inputs"], missing=src["missing"],
                available=staff, lessons=0 if staff else 1 if stats.get("learning") else 2))
        if key in trade["imports"]:
            routes = [x for x in sources_for_key if x.get("kind") == "trade"]
            option = row["trade"] = dict(batch=trade["imports"][key],
                ports=[x["plot"] for x in routes if x["built"] and not x["booked"]],
                pending=[x["plot"] for x in routes if not x["built"]],
                busy=[x["plot"] for x in routes if x["booked"]],
                exports={k: n for k, n in trade["exports"].items() if k != key and spare.get(k, 0) >= n})
            if not routes and coast:
                option["build"] = estimate(s, port, "design " + coast + " port")
        role = next((o["role"] for o in row["production"]), "builder")
        design = workshop(s, key, role, sites, spare)
        if design:
            row["workshop"] = design
    return dict(roles=roles, choices=choices, free={key: labor.available(s, key) for key in s["firms"]})
