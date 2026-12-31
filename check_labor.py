"""Offline scenario for the three firms and the approved F2 ballot in snapshot c0f1f80."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

import city
from check_mastery import batch, prepare
from security import guard


def trace(s):
    """Same original economy, residents, receipts, civic actions and stock at every close."""
    public = {k: v for k, v in s.items() if k not in ("rules", "labor", "future", "society")}
    public["future"] = {k: v for k, v in s["future"].items() if k != "rules"}
    plans = {k: v for k, v in s["society"]["plans"].items() if k != "needs"}
    public["society"] = dict(s["society"], plans=plans)
    return json.dumps(public, sort_keys=True, ensure_ascii=False).encode()


def choices(s, users, orders, i, mode):
    a, b, c = users
    firm = s["people"][a]["firm"]
    # A worker with a second diploma supplies a full batch. The city consumes
    # one stored chip first, so schedule the final construction after the shipment.
    opening = [
        (f"vacancy {firm} chipmaker 4 3", "train chipmaker", "train refiner"),
        ("build F2", "train chipmaker", "train refiner"),
        ("build F2", "takejob J-1", "practice refiner"),
        ("work", "work", "practice refiner"),
        ("work", "shift J-1", "work"),
        ("build F2", "work", "work")]
    if i < len(opening):
        orders.update(zip(users, opening[i]))
        return
    cycle, phase = divmod(i - len(opening), 16)
    data = s["labor"]
    last = f'J-{data["next_job"] - 1}'
    if phase == 0:
        orders[a] = f"delegate {b} 4 12"
    elif phase == 1:
        orders[b] = f'manage M-{data["next_manager"] - 1}'
    elif phase == 2:
        orders[b] = f"vacancy {firm} refiner 3 6"
    elif phase == 10:
        orders[b] = f"vacancy {firm} chipmaker 4 3"
    elif phase in (3, 11):
        orders[c] = "takejob " + last
    elif phase in (4, 5, 6, 8, 9, 12, 13, 14):
        orders[c] = "shift " + last
    elif phase == 7:
        del orders[c]  # No automatic work or salary during an absence.
    if not cycle and phase in (0, 1):
        orders[c] = "train chipmaker"
    if not cycle and phase in (4, 5):
        orders[b] = "train farmer"
    if mode == "active":
        if phase in (6, 9, 12, 15):
            orders[b] = "practice farmer"
        if phase == 3:
            orders[a] = "operate F4"


def play(initial, turns, mode):
    assert mode in ("base", "active", "scarce")
    s = prepare(initial)
    owners = {p["role"]: uid for uid, p in s["people"].items() if not p["local"]}
    users = [owners[key] for key in ("builder", "producer", "miner")]
    original = {u: (s["people"][u]["firm"], s["people"][u]["role"]) for u in users}
    counts, digest = Counter(), hashlib.sha256()
    for i in range(turns):
        orders = {u: "work" for u in users}
        if mode != "base":
            choices(s, users, orders, i, mode)
        wallets = {u: s["people"][u]["coins"] for u in users}
        comments = batch(s, orders)
        due = s["clock"]["next_boundary"]
        accepted = {str(c["user"]["id"]): c["id"] for c in comments}
        if i < 24 or i % 100 == 0:
            city.advance(s, comments, "sync", s["opened"])
            assert s["claimed"] == accepted, (i, orders, s["claimed"])
            guard.validate(s)
            projected = city.forecast(s)["current"]["end"]
        else:
            projected = None
        city.advance(s, comments + comments, "tick", due)
        row = s["history"][-1]
        assert row["moves"] == accepted and row["actions"] == orders, (i, orders, row["actions"])
        assert s["turn"] == initial["turn"] + i + 2
        if projected is not None:
            assert s["stock"] == projected
            before = json.dumps(s, sort_keys=True)
            city.advance(s, comments, "tick", due)
            assert before == json.dumps(s, sort_keys=True)
        guard.validate(s)
        assert all(city.hiring(s, key) >= 0 for key in s["firms"])
        assert all((s["people"][u]["firm"], s["people"][u]["role"]) == x for u, x in original.items())
        counts["food_gaps"] += int(s["society"]["activity"]["hunger"])
        if mode == "base":
            digest.update(trace(s))
            continue
        data = s["labor"]
        assert not data["duties"] and len(data["archive"]) <= 24
        assert all(j["until"] >= s["turn"] for j in (*data["jobs"].values(), *data["managers"].values()))
        if users[2] not in orders:
            assert s["people"][users[2]]["coins"] == wallets[users[2]]
        assert {k for k, v in orders.items() if v.split()[0] in ("train", "practice", "shift")} == set(row.get("labor", {}))
        for uid, item in row.get("labor", {}).items():
            counts[item["kind"]] += 1
            if item["kind"] == "shift":
                # These workers have no income talents, other employees or public subsidies.
                net = s["people"][uid]["coins"] - wallets[uid]
                assert net + row["treasury"]["payers"].get(uid, 0) == item.get("wage", 0)
                assert row["production"][item["role"]]["completed"] == int(item["worked"])
                if item["worked"]:
                    assert item["wage"] + item["dividend"] + item["fee"] == 5
                    assert len({uid, item["owner"], item.get("manager")}) == 3
                    counts["paid"] += 1
                    for part in ("wage", "dividend", "fee"):
                        counts[part] += item[part]
                else:
                    counts["blocked"] += 1
                    assert not {"wage", "dividend", "fee"} & item.keys()
        if i == 5:
            assert s["initiatives"]["F2"]["completed"] == row["turn"]
            counts["opened_F2"] = row["turn"]
    if mode != "base" and turns >= 100:
        assert counts["wage"] + counts["dividend"] + counts["fee"] == 5 * counts["paid"]
        assert counts["paid"] + counts["blocked"] == counts["shift"] and counts["fee"]
        if mode == "scarce":
            assert counts["blocked"]
    print(mode, turns, dict(counts), "coins", sum(s["people"][u]["coins"] for u in users),
          "treasury", s["treasury"]["available"], "built", s["built"], "stock", s["stock"])
    if mode == "base":
        print("trace", digest.hexdigest())


if __name__ == "__main__":
    play(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), int(sys.argv[2]), sys.argv[3])
