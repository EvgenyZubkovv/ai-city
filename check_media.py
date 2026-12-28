"""Offline paired television trials. Takes a read-only snapshot, writes only aggregate results."""
import argparse
from collections import Counter
import json

import city
import governance
import media
from check_mastery import batch, prepare, starting_state

ROLES = ("producer", "producer", "teacher", "farmer", "farmer", "fisher", "engineer", "forester",
         "miner", "refiner", "smelter", "chipmaker", "toolsmith", "soundproducer", "luthier")
CHANNELS = ("island-tv", "wave-tv")


def cohort(initial, small=False):
    s = prepare(initial)
    for n, role in enumerate(ROLES[:3] if small else ROLES, 101):
        if small and n == 102:
            continue
        uid = str(n)
        assert uid not in s["people"] and role in s["jobs"]
        # Same trained workers and initial endowment in both trials. No subsequent injections.
        s["people"][uid] = dict(city.person("Tester-" + uid, role), coins=20)
    return s


def schedule(s, i, active, small=False):
    channels = CHANNELS[:1] if small else CHANNELS
    orders = {str(n): "work" for n in range(101, 101 + len(ROLES)) if str(n) in s["people"]}
    if i == 0:
        orders.update({"101": "open island-tv title Остров", "103": "open academy"})
        if not small:
            orders["102"] = "open wave-tv title Волна"
        return orders
    if not small and i % 3 == 0:
        # Leave metal for the instrument maker instead of consuming it all in tools.
        orders.pop("113")
    g, m = s["governance"], s["media"]
    mayor, election = g["mayor"], g["election"]
    if not mayor and not election:
        orders["103"] = "candidate wood 100"
    if active:
        slot = i % 12
        for n, k in enumerate(channels):
            uid = str(101 + n)
            kind = (i + 3*n) % 6
            choices = ("news", "travel C3", "talk 103 market", "mayor" if mayor else "news",
                       "music" if s["stock"]["music"] else "news", "news")
            orders[uid] = "air " + choices[kind]
        if slot == 6 and "island-tv" not in m["ads"]:
            orders["101"] = "ad offer academy 3"
        ad = m["ads"].get("island-tv")
        if slot == 7 and ad and "paid" not in ad and orders["103"] == "work":
            orders["103"] = "ad accept island-tv"
        if mayor and slot == 10:
            orders["103"] = "statement target"
        for k in channels:
            inv = m["invitations"].get(k, {}).get("103")
            if inv and orders["103"] == "work" and "consent" not in inv:
                orders["103"] = "guest yes " + k
            if inv and "consent" in inv and inv["expires"] == s["turn"]:
                orders[str(101 + CHANNELS.index(k))] = "air talk 103 market"
    if election and "103" in election["candidates"]:
        for uid in orders:
            if uid != "103" and governance.can_elect(s, uid):
                orders[uid] = f'elect {election["id"]} 103'
    return orders


def simulate(initial, turns, active, small=False):
    s = cohort(initial, small)
    totals, formats = Counter(), Counter()
    minimum = s["treasury"]["available"]
    low_food = s["stock"]["food"]
    for i in range(turns):
        turn, due = s["turn"], s["clock"]["next_boundary"]
        orders = schedule(s, i, active, small)
        comments = batch(s, orders)
        cap = media.budget(s)
        if i % 100 == 99:
            city.advance(s, comments, "sync", s["opened"])
            preview = city.forecast(s)["current"]["end"]
        city.advance(s, comments * 2, "tick", due)
        event = s["history"][-1]
        assert s["turn"] == turn + 1
        assert event["moves"] == {str(c["user"]["id"]): c["id"] for c in comments}, (
            turn, {uid: value for uid, value in orders.items() if uid not in event["moves"]})
        if i % 100 == 99:
            assert s["stock"] == preview
        t, report, m = s["treasury"], event.get("media", {}), s["media"]
        assert min(s["stock"].values()) >= 0 and min(p["coins"] for p in s["people"].values()) >= 0
        assert t["taxes"] + t["fees"] == t["available"] + t["reserved"] + t["spent"]
        minimum = min(minimum, t["available"])
        low_food = min(low_food, s["stock"]["food"])
        shows = report.get("shows", {})
        assert sum(x["reach"] for x in shows.values()) == report.get("audience", 0)
        assert sum(x["public"] for x in shows.values()) == event["treasury"].get("broadcasts", 0) <= cap
        assert sum(x["wage"] for x in shows.values()) <= media.BASE_PAY
        assert sum(x["wage"] + x["public"] for x in shows.values()) <= media.MAX_PAY
        assert len(m["archive"]) <= media.ARCHIVE
        assert not set(shows).intersection(report.get("blocked", {}))
        totals["cancelled"] += len(report.get("blocked", {}))
        for key, row in shows.items():
            assert row["channel"] == key and row["turn"] == turn
            assert all(0 <= row[k] <= 100 for k in ("trust", "heat", "rating"))
            assert row["income"] == row["public"] + row["wage"] + row["advertising"]
            assert row["advertising"] <= 3
            totals.update({k: row[k] for k in ("wage", "public", "advertising", "income")})
            totals["interviews"] += int("guest" in row)
            formats[row["kind"]] += 1
        totals["shows"] += len(shows)
        totals["contracts"] += int(orders["103"].startswith("ad accept"))
        totals["returned"] += sum(report.get("refunds", {}).values())
        assert 3 * totals["contracts"] == totals["advertising"] + totals["returned"] + sum(
            a.get("paid", 0) for a in m["ads"].values())
        assert sum(ch["income"] for ch in m["channels"].values()) == totals["income"]
        # Deliver the same webhook again, including the same accepted comments.
        before = json.dumps(s, ensure_ascii=False, separators=(",", ":"))
        city.advance(s, comments, "tick", due)
        assert json.dumps(s, ensure_ascii=False, separators=(",", ":")) == before
    if active and turns >= 100:
        assert (small or set(formats) == set(media.FORMATS)) and totals["interviews"] and totals["contracts"]
    return dict(turns=turns, formats=dict(formats), totals=dict(totals), minimum_available=minimum,
                minimum_food=low_food, treasury={k: t[k] for k in ("available", "taxes", "spent")},
                stock=s["stock"], hosts=[s["people"][uid]["coins"] for uid in ("101", "102") if uid in orders],
                built=s["built"], elections=s["governance"]["next_election"] - 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", nargs="?")
    parser.add_argument("--turns", type=int, default=5000)
    parser.add_argument("--small", action="store_true", help="Use just one producer and one sponsor")
    args = parser.parse_args()
    initial = starting_state(args.snapshot)
    for active in (True, False):
        report = simulate(initial, args.turns, active, args.small)
        print("media" if active else "control", json.dumps(report, ensure_ascii=False), flush=True)
