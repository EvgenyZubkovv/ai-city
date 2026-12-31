"""Offline comparison on snapshot 769e47d. No clock, network or wallet adjustments."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

import city
from check_mastery import batch, prepare
from security import guard


def trace(s):
    # Exclude only the new section and the versioned rulebook, including its receipt center.
    state = {k: v for k, v in s.items() if k not in ("rules", "contracts")}
    state["future"] = {k: v for k, v in s["future"].items() if k != "rules"}
    return json.dumps(state, sort_keys=True, ensure_ascii=False).encode()


def play(s, a, b, i, stress):
    # Two owners learn, sign and deliver without losing their jobs. The third is away.
    fa, fb = (s["people"][u]["firm"] for u in (a, b))
    opening = [
        ("train chipmaker", f"commission F2 chips 1 8 12 to {fa} as {fb}"),
        (f"sign D-1 chipmaker as {fa}", "train refiner"),
        (f"suborder D-1 silicon 2 2 to {fb} as {fa}", "train refiner"),
        ("train chipmaker", f"sign D-2 refiner as {fb}"),
        ("build F2", "deliver D-2"), ("build F2", "deliver D-2"),
        ("deliver D-1", "work"), ("build F2", "work"),
        ("train forester", "train farmer"), ("train forester", "train farmer")]
    if i < len(opening):
        return dict(zip((a, b), opening[i])), {}
    cycle, t = divmod(i - len(opening), 24)
    case = ("absent", "partial", "scarce", "mutual", "no_bid")[cycle % 5] if stress else "fill"
    acts, rejected = {a: "work", b: "practice farmer" if s["stock"]["food"] < 20 else "work"}, {}
    data = s["contracts"]
    orders = data["orders"]
    main = next((k for k, o in orders.items() if o["resource"] != "metal"), None)
    if t == 0:
        assert not orders and not data["stores"] and "F1" not in s["initiatives"]
        acts[b] = "propose producer F1"
    if t == 1:
        acts[a] = "vote F1 yes"
    if t == 4:
        acts[b] = "commission F1 chips 1 8 6" if case == "scarce" else "commission F1 wood 5 1 6"
    if t == 5 and case != "no_bid":
        acts[a] = f"sign {main} " + ("chipmaker" if case == "scarce" else "forester")
        if case == "absent":
            acts[b] = "commission F1 metal 1 1 6"
    if case == "absent" and 6 <= t <= 10:
        del acts[a]
        if t == 6:
            # Try to corner a second lot. It must not be possible, even via the firm.
            rejected[a] = f'sign D-{data["next_id"] - 1} operate F4 as {fa}'
    if case == "partial" and t == 6:
        acts[a] = "deliver " + main
    if case == "partial" and 7 <= t <= 10:
        del acts[a]
    if case == "scarce" and 6 <= t <= 10:
        acts[a] = "deliver " + main
    if case == "mutual" and t == 6:
        acts[b] = "dispute " + main
    if case == "mutual" and t == 7:
        acts[a] = "settle " + main
    if case == "fill":
        if t in (6, 7) and main:
            acts[a] = "deliver " + main
        if t in (8, 9):
            acts[a] = "build F1"
    # Stop before equipping F1. Real idle expiry lets a new project reuse this site.
    return acts, rejected


def stored(s):
    return Counter({(dest, k): n for dest, goods in s.get("stores", {}).items() for k, n in goods.items()})


def escrow(data):
    return sum(row["escrow"] for row in data["orders"].values())


def audit(s, row, coins, goods, counts, wallets, revenue):
    data = s["contracts"]
    events = row.get("contracts", {})
    transfer = Counter()
    assert len(data["archive"]) <= 48 and len(data["orders"]) <= 48
    for o in data["orders"].values():
        assert o["escrow"] == o["price"] * o["remaining"] > 0
        assert "booking" not in o and o["closes"] >= s["turn"]
        if o["posted"] == row["turn"]:
            coins += o["escrow"]
            counts["funded"] += o["escrow"]
            transfer[o["buyer"]] -= o["escrow"]
    for d in events.get("deliveries", {}).values():
        coins -= d["paid"]
        counts["paid"] += d["paid"]
        transfer[d["supplier"]] += d["paid"]
        counts["units"] += d["amount"]
        counts["idle"] += not d["amount"]
        goods[d["dest"], d["resource"]] += d["amount"]
    for code, e in events.get("ended", {}).items():
        result = next(o for o in data["archive"] if o["id"] == code)
        assert result["paid"] + result["refund"] == result["quantity"] * result["price"]
        coins -= e["refund"]
        counts["refund"] += e["refund"]
        transfer[e["buyer"]] += e["refund"]
        counts[e["reason"]] += 1
    for action in ("used", "released"):
        for dest, batch_items in events.get(action, {}).items():
            for key, n in batch_items.items():
                goods[dest, key] -= n
                counts[action] += n
    assert goods == stored(data) and coins == escrow(data)
    assert counts["funded"] == counts["paid"] + counts["refund"] + coins
    assert all(v >= 0 for v in goods.values())
    # Independent personal cash check for this fixture. Both active owners have no
    # employees, no wage talents or dividends from other workers. Deliveries use
    # secondary diplomas. Idle builders and failed workshops have no ordinary wage.
    for uid, before in wallets.items():
        person = s["people"][uid]
        verb = row["actions"].get(uid, "").split(" ")[0]
        gross = s["firms"][person["firm"]]["revenue"] - revenue[uid]
        if verb in ("train", "practice") or (verb == "work" and person["role"] == "producer"):
            gross += 1
        if verb == "deliver":
            gross += int(row["labor"][uid]["worked"])
        if verb == "build":
            gross += 3
        if verb == "propose":
            gross -= 6
        net = person["coins"] - before + row["treasury"]["payers"].get(uid, 0)
        assert net == gross + transfer[uid], (row["turn"], uid, verb, net, gross, transfer[uid])


def common(i, a, b):
    """Same two diplomas and three production shifts as the contract path, all to public stock."""
    shifts = [("train chipmaker", "work"), ("work", "train refiner"), ("work", "train refiner"),
              ("train chipmaker", "work"), ("build F2", "practice refiner"), ("build F2", "practice refiner"),
              ("practice chipmaker", "work"), ("build F2", "work")]
    return dict(zip((a, b), shifts[i]))


def simulate(initial, turns, mode):
    assert mode in ("base", "active", "stress") or (mode == "common" and turns == 8)
    s = prepare(initial)
    owners = {p["role"]: uid for uid, p in s["people"].items() if not p["local"]}
    a, b, c = users = [owners[key] for key in ("builder", "producer", "miner")]
    jobs = {u: (s["people"][u]["firm"], s["people"][u]["role"]) for u in users}
    counts, digest = Counter(), hashlib.sha256()
    for i in range(turns):
        if mode == "base":
            acts, rejected = {u: "work" for u in users}, {}
        elif mode == "common":
            acts, rejected = common(i, a, b), {}
        else:
            acts, rejected = play(s, a, b, i, mode == "stress")
            coins, goods = escrow(s["contracts"]), stored(s["contracts"])
            wallets = {u: s["people"][u]["coins"] for u in users}
            revenue = {u: s["firms"][jobs[u][0]]["revenue"] for u in users}
        notes = batch(s, acts)
        expected = {str(c["user"]["id"]): c["id"] for c in notes}
        if rejected:
            bad = batch(s, rejected)[0]
            bad["id"] += 500
            notes.append(bad)
            counts["refused"] += 1
        due = s["clock"]["next_boundary"]
        forecast = None
        if i < 24 or i % 100 == 0 or rejected:
            city.advance(s, notes, "sync", s["opened"])
            assert s["claimed"] == expected, (i, acts, s["claimed"])
            assert not rejected or s["rejected"][a] == bad["id"]
            guard.validate(s)
            forecast = city.forecast(s)["current"]
        city.advance(s, notes + notes, "tick", due)
        row = s["history"][-1]
        assert row["actions"] == acts and row["moves"] == expected, (i, acts, row["actions"])
        assert s["turn"] == initial["turn"] + i + 2
        if forecast:
            assert forecast["end"] == s["stock"]
            if "stores" in forecast:
                assert forecast["stores"] == s["contracts"]["stores"]
            before = json.dumps(s, sort_keys=True)
            city.advance(s, notes, "tick", due)
            assert before == json.dumps(s, sort_keys=True)
        guard.validate(s)
        assert all((s["people"][u]["firm"], s["people"][u]["role"]) == x for u, x in jobs.items())
        counts["food_gaps"] += int(s["society"]["activity"]["hunger"])
        if mode == "common":
            if i == 7:
                assert row["equipment"]["chips"] == 1 and row["construction"]["F2"]["missing"] == {"chips": 1}
                counts["blocked_F2"] = row["turn"]
            continue
        if mode == "base":
            digest.update(trace(s))
            continue
        audit(s, row, coins, goods, counts, wallets, revenue)
        assert s["people"][c]["coins"] == initial["people"][c]["coins"]
        if i == 7:
            assert s["initiatives"]["F2"]["completed"] == row["turn"]
            assert row["construction"]["F2"]["reserved"] == {"chips": 1}
            counts["opened_F2"] = row["turn"]
    if mode == "stress" and turns >= 130:
        assert all(counts[k] > 0 for k in ("refused", "blocked", "mutual", "default", "unclaimed", "released"))
    if mode == "active" and turns >= 130:
        assert counts["filled"] > 5 and not counts["default"] and not counts["refund"]
    print(mode, turns, dict(counts), "escrow", escrow(s.get("contracts", {"orders": {}})),
          "coins", sum(s["people"][u]["coins"] for u in users), "treasury", s["treasury"]["available"],
          "built", s["built"], "stock", s["stock"])
    if mode == "base":
        print("trace", digest.hexdigest())


if __name__ == "__main__":
    simulate(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), int(sys.argv[2]), sys.argv[3])
