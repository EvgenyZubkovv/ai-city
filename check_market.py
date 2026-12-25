"""Offline 500-shift comparison with a control city. Never writes to the snapshot."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

import city
from test_city import post

PAIRS = [
    ("teacher", "miner", "ore", 5, 2),
    ("farmer", "smelter", "metal", 2, 3),
    ("engineer", "chipmaker", "chips", 2, 2),
    ("baker", "forester", "wood", 7, 1),
]


def check(initial):
    s = deepcopy(initial)
    city.advance(s, [], "sync", s["opened"] or "2026-01-01T01:00:00Z")
    # Settle the original turn with all its accepted moves before adding test players.
    city.advance(s, [], "tick", s["clock"]["next_boundary"])
    assert s["history"][-1]["moves"] == initial["claimed"]
    pairs = {}
    next_id = max([int(k) for k in s["people"] if k.isdecimal()] + [100]) + 1
    for buyer, worker, key, units, price in PAIRS:
        a, b = str(next_id), str(next_id + 1)
        for uid, role in [(a, buyer), (b, worker)]:
            s["people"][uid] = city.person("Tester-" + uid, role)
        pairs[a] = (b, key, units, price)
        next_id += 2
    control = deepcopy(s)
    counts, transfers = Counter(), Counter()
    for i in range(500):
        actions = {uid: "work" for uid in s["people"] if uid.isdecimal()}
        ordinary = actions.copy()
        open_orders = {o["buyer"]: (n, o) for n, o in s["market"]["orders"].items()}
        for buyer, (worker, key, units, price) in pairs.items():
            if buyer not in open_orders:
                if s["people"][buyer]["coins"] >= units * price:
                    actions[buyer] = f"request {key} {units} {price}"
            else:
                number, order = open_orders[buyer]
                if i % 13 == 0:
                    actions[buyer] = f"cancel {number}"
                elif i % 5:
                    actions[worker] = f"supply {number}"

        for town, commands in [(control, ordinary), (s, actions)]:
            comments = []
            for j, (uid, cmd) in enumerate(commands.items()):
                comment = post(int(uid), cmd, town["turn"], 10**12 + i * len(commands) + j)
                comment["user"]["login"] = town["people"][uid]["name"]
                comment["created_at"] = comment["updated_at"] = town["opened"]
                comments.append(comment)
            due = town["clock"]["next_boundary"]
            city.advance(town, comments, "tick", due)
            assert town["history"][-1]["actions"] == commands
        for event in s["history"][-1].get("market", []):
            if event["buyer"] not in pairs:
                continue
            counts[event["status"]] += 1
            counts["refunds"] += event.get("refund", 0)
            if event.get("paid"):
                assert event["paid"] == event["amount"] * event["price"]
                transfers[event["buyer"]] -= event["paid"]
                transfers[event["supplier"]] += event["paid"]
                counts["paid"] += event["paid"]
        held = {o["buyer"]: o["remaining"] * o["price"] for o in s["market"]["orders"].values()
                if o["buyer"] in pairs}
        for uid, p in s["people"].items():
            assert p["coins"] >= 0
            assert p["coins"] + held.get(uid, 0) == control["people"][uid]["coins"] + transfers[uid]
        for field in ("stock", "firms", "built", "progress"):
            assert s[field] == control[field], (i, field)
        assert min(s["stock"].values()) >= 0
    assert counts["paid"] and counts["refunds"] and sum(transfers.values()) == 0
    print("500 shifts, same stock, firms and construction, all balances reconciled", dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, nargs="?")
    path = parser.parse_args().snapshot
    check(json.loads(path.read_text(encoding="utf-8")) if path else city.new_city())
