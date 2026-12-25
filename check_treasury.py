"""Two offline runs: normal work on a copy, then a scripted five-site budget cycle."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

import city
from test_city import post


def audit(s, actions, totals):
    turn, t = s["turn"], s["treasury"]
    start = t["available"] + t["reserved"]
    collecting = turn >= t["starts"] and start < t["target"]
    moves = []
    for i, (uid, action) in enumerate(actions.items()):
        comment = post(int(uid), action, turn, num=10**12 + turn * 10000 + i)
        comment["user"]["login"] = s["people"][uid]["name"]
        comment["created_at"] = comment["updated_at"] = s["opened"]
        moves.append(comment)
    due = s["clock"]["next_boundary"]
    city.advance(s, moves, "tick", due)
    row = s["history"][-1]
    assert row["actions"] == actions
    report = row["treasury"]
    assert report["collecting"] == collecting
    assert sum(report["payers"].values()) == report["taxes"]
    assert collecting or not report["taxes"]
    assert t["taxes"] == sum(t.get("assessed", {}).get(uid, max(0, n - t["allowance"]) * 10) // 100
                             for uid, n in t["earned"].items())
    holds = sum(p["funding"]["budget"] - p["funding"]["paid"] for p in s["initiatives"].values()
                if "funding" in p and not p.get("completed"))
    holds += sum(p["budget"] for p in s["laws"]["proposals"].values())
    holds += sum(a.get("remaining", 0) for a in s["laws"]["active"].values())
    holds += sum(o["remaining"] * o["price"] for o in s["market"]["orders"].values() if "law" in o)
    assert holds == t["reserved"]
    assert start + report["taxes"] + report["fees"] - report["spent"] == t["available"] + holds
    assert t["taxes"] + t["fees"] - t["spent"] == t["available"] + holds
    assert min(t["available"], holds, *s["stock"].values()) >= 0
    assert all(p["coins"] >= 0 for p in s["people"].values())
    totals["collecting"] += collecting
    totals["released"] += sum(x.get("released", 0) for x in report["projects"].values())
    totals.update(d["state"] for d in row.get("decisions", {}).values())
    totals["expired"] += sum(bool(r.get("expired")) for r in row.get("construction", {}).values())
    after = deepcopy(s)
    city.advance(s, moves, "tick", due)
    assert s == after


def exercise(initial, projects):
    s = deepcopy(initial)
    city.advance(s, [], "sync", s["opened"] or "2026-01-01T01:00:00Z")
    city.advance(s, [], "tick", s["clock"]["next_boundary"])
    assert s["history"][-1]["moves"] == initial["claimed"]
    if projects:
        for i, role in enumerate(["builder", "forester", "farmer", "engineer"], 1):
            s["people"][str(i)] = city.person(f"Tester-{i}", role)
    totals = Counter()
    for i in range(500):
        actions = {uid: "work" for uid, p in s["people"].items() if not p["local"]}
        if projects:
            # One rejection, two timeouts (partial and untouched), then a real opening per plot.
            index, phase = divmod(i, 100)
            code = f"F{index + 1}"
            if phase in (10, 20, 45, 80):
                actions["1"] = "fund design F1 port" if not index else f"fund propose teacher {code}"
            elif phase in (11, 21, 46, 81):
                for uid in ("2", "3", "4"):
                    actions[uid] = f'vote {code} {"no" if phase == 11 else "yes"}'
            elif phase in (22, 82, 83, 84):
                actions["1"] = f"build {code}"
        audit(s, actions, totals)
    t = s["treasury"]
    if projects:
        assert totals["expired"] == 10 and totals["rejected"] == 5
        assert t["spent"] == 60 and t["fees"] == 30 and t["reserved"] == 0
        assert all(p.get("completed") for p in s["initiatives"].values()) and t["target"] == 0
    print("500 shifts", "projects" if projects else "work", dict(totals),
          {k: t[k] for k in ("taxes", "fees", "spent", "available", "reserved", "target")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, nargs="?")
    path = parser.parse_args().snapshot
    exercise(json.loads(path.read_text(encoding="utf-8")) if path else city.new_city(), False)
    exercise(city.new_city(), True)
