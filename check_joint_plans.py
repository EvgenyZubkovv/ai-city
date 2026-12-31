"""Paired, deterministic 5,000-shift exercise. Reads an isolated snapshot, never writes it."""
from collections import Counter
import json
from pathlib import Path
import sys

import city
from check_mastery import batch, prepare
from check_society import audit


def choices(i, ids):
    """Same work, breaks and explicit gifts on both sides. One cycle per 16 shifts."""
    owner, other, miner = ids
    if not i:
        return {owner: "work /civic found ecology open 0 1 12 Берег | Улучшим побережье",
                other: "work", miner: "work"}, {}
    cycle, t = divmod(i-1, 16)
    code = f"G-{cycle+1}"
    mode = cycle % 6
    base = {owner: "operate F4" if t == 6 else "work", other: "work", miner: "work"}
    if t == 3:
        base[miner] += " /plan work"
    if t == 4:
        base[other] += " /civic give O-1 1"
    if t == 5:
        base[owner] += " /civic give O-1 1"
    if t == 8 or (mode == 3 and t in (4, 5, 6)):
        del base[miner]
    goal = "fund O-1 2" if mode == 1 else "team"
    extras = {
        0: {owner: f"goal {goal} 12 Общая задача"},
        1: {owner: f"step {code} " + ("donate O-1 1" if mode == 1 else "supply ore 1")},
        2: {miner: f"offer {code} 1", other: f"offer {code} 1",
            owner: f"step {code} " + ("donate O-1 1" if mode == 1 else "supply metal 1 after 1")},
        3: {owner: f"agree {code} 1 " + (other if mode == 1 else miner)},
        4: {owner: f"offer {code} 2"},
    }.get(t, {})
    if mode == 2 and t == 3:
        extras[miner] = f"withdraw {code} 1"
    if mode == 2 and t == 6:
        extras[owner] = f"stop {code}"
    if mode == 4 and t == 3:
        extras[owner] = f"revise {code} 6 Сменить подход"
    return base, extras


def play(snapshot, turns):
    s, control = prepare(snapshot), prepare(snapshot)
    roles = {p["role"]: uid for uid, p in s["people"].items() if not p["local"]}
    ids = [roles[r] for r in ("builder", "producer", "miner")]
    plans = s["society"]["plans"]
    assert s["society"]["next_id"] == plans["next_id"] == 1 and s["initiatives"]["F4"]["completed"]
    closed, counts, funds, low, high = set(), Counter(), Counter(), {}, {}
    same = ("people", "firms", "treasury", "stock", "mastery", "life", "progress", "built",
            "initiatives", "science", "market", "planning", "media", "laws", "governance")
    for i in range(turns):
        base, extra = choices(i, ids)
        assert all(k in base and " /civic " not in base[k] for k in extra)
        orders = {k: v + (" /civic " + extra[k] if k in extra else "") for k, v in base.items()}
        due = s["clock"]["next_boundary"]
        for state, actions in ((control, base), (s, orders)):
            comments = batch(state, actions)
            city.advance(state, comments + comments, "tick", due)
            assert len(state["history"][-1]["moves"]) == len(actions)
        for key in same:
            assert s[key] == control[key], (i, key)
        for key, value in s["society"].items():
            if key not in ("plans", "events"):
                assert value == control["society"][key], (i, key)
        row = s["history"][-1]
        audit(s, row, funds, low, high)
        assert min(s["stock"].values()) >= 0 and min(p["coins"] for p in s["people"].values()) >= 0
        assert s["treasury"]["available"] >= 0 and len(plans["archive"]) <= 24
        assert not closed.intersection(plans["goals"])
        for g in plans["archive"]:
            if g["closed"] == row["turn"]:
                assert g["id"] not in closed
                closed.add(g["id"])
                counts[g["status"]] += 1
                counts["revised"] += len(g["revisions"])
                if g["status"] == "completed":
                    assert g["target"] and g["value"] >= g["target"]
                    counts["funded"] += int(g["kind"] == "fund")
        assert len(closed) + len(plans["goals"]) == plans["next_id"] - 1
        for g in plans["goals"].values():
            for task in g["steps"].values():
                assert sum(task["contributions"].values()) == task["progress"] <= task["amount"]
                if task.get("done") and task["after"]:
                    assert g["steps"][task["after"]]["done"] < task["done"]
        for uid, receipt in row["society"].get("progress", {}).items():
            counts["steps"] += int(receipt["state"] == "done")
            counts["released"] += int(receipt["state"] == "released")
            if receipt["amount"]:
                assert uid in row["moves"]
        if i % 100 == 0 or i == turns-1:
            before = json.dumps(s, sort_keys=True)
            city.forecast(s)
            city.advance(s, comments, "tick", due)
            assert before == json.dumps(s, sort_keys=True)
    if turns >= 500:
        assert all(counts[k] for k in ("completed", "expired", "stopped", "revised", "released", "funded"))
    balance = sum(g["balance"] for g in s["society"]["groups"].values())
    assert funds["paid"] == balance
    print(turns, "paired shifts", plans["next_id"]-1, "goals", len(plans["goals"]), "open", dict(counts))
    print("fund", balance, "hunger", funds["hunger"], "treasury", s["treasury"]["available"],
          "balances", sum(s["people"][u]["coins"] for u in ids), "stock", s["stock"])


if __name__ == "__main__":
    play(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), int(sys.argv[2]))
