"""Advisory analysis of current stock and unpaid stages. No reservation or automatic orders."""
from collections import Counter, defaultdict

from civic_requests import matches
from voting import pending as awaiting_vote
from production import GATHERING, flows, describe


def sources(s):
    """Expose alternative recipes and capacities separately from actual booked production."""
    routes = defaultdict(list)
    people = list(s["people"].values())
    owners = {firm["owner"] for firm in s.get("firms", {}).values()}

    def add_role(role, inputs, outputs):
        ready = sum(p["role"] == role and p["level"] == 2 and
                    (p["local"] or p["last"] >= max(1, s["turn"] - 1)) for p in people)
        qualified = sum(role in p.get("skills", ()) for p in people)
        can_train = sum(not p["local"] and uid not in owners and role not in p.get("skills", ())
                        for uid, p in s["people"].items())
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
        index, partial = divmod(site["progress"], site["work"])
        # Materials are paid in full on the first successful contribution to a stage.
        stages = site["stages"][index + bool(partial):]
        cost = Counter()
        for stage in stages:
            cost.update(stage["cost"])
        ballot = site.get("ballot", {})
        pending = awaiting_vote(site)
        (potential if pending else required).update(cost)
        sites[plot] = dict(pending=pending, stage=index + 1, remaining=dict(cost), last=site["last"],
                           missing={k: n - stock[k] for k, n in cost.items() if n > stock[k]},
                           deadline=ballot.get("closes") if pending else site["last"] + site["idle"])
    # Consider simultaneous demand without allocating the same stock to multiple projects.
    short = {k: n - stock[k] for k, n in required.items() if n > stock[k]}
    combined = {k: n - stock[k] for k, n in (required + potential).items() if n > stock[k]}
    goals = data.get("plans", {}).get("goals", {})
    trend = pressure(s)
    roots = dict.fromkeys([*combined, *trend])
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
                routes=chain(stock, sources(s), roots) if roots else {}, problems=dict(data.get("problems", {})),
                unserved=unanswered)


def publish(s):
    plans = s.get("society", {}).get("plans")
    if plans is not None:
        plans["needs"] = outlook(s)


def board(s):
    needs = s.get("society", {}).get("plans", {}).get("needs")
    if not needs:
        return []
    lines = ["", "### Потребности города", "",
             "Оценка всех неоплаченных этапов по текущему складу. Материалы не забронированы."]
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
    return lines
