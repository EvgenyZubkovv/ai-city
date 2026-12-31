"""Reproducible, offline stress scenario. No agents, posts or writes to the source file."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys

import city
import civic_programs
from check_mastery import batch, prepare
from check_society import audit

SERVICES = [
    ("health", 0, 1), ("safety", 1, 1), ("tension", 2, 1),
    ("education", 0, 2), ("quality", 1, 2), ("ecology", 0, 3), ("trust", 1, 3),
]


def choose(i, data):
    if i == 0:
        return ["found health open 0 1 12 Школа | Забота о жителях",
                "found safety open 0 1 12 Дозор | Помощь в пути",
                "found tension open 0 1 12 Форум | Открытый диалог"]
    if i in (1, 2):
        return (["service O-1 education all Уроки", "service O-2 quality all Спасатели", ""]
                if i == 1 else ["service O-1 ecology all Берег", "service O-2 trust all Диспут", ""])
    cycle, t = divmod(i-3, 8)
    axis, member, slot = SERVICES[cycle % len(SERVICES)]
    plan = ["", "", ""]
    if t == 0:
        goal = data["scores"][axis] + civic_programs.direction(axis) * (2, 4, 12)[cycle % 3]
        if 0 <= goal <= 100:
            plan[2] = f"program {axis} {goal} 6 Дело соседей"
    elif t == 7:
        # Keep all groups available between rotations through the seven metrics.
        plan = ["target O-1 75", "target O-2 75", "target O-3 25"]
    elif data["programs"]:
        key, = data["programs"]
        if cycle % 11 == 0:
            plan[2] = f"retract {key}"
        elif cycle % 13:
            plan = [f"volunteer {key}"] * 3
            plan[member] += f" O-{member+1} {slot}"
    if t == 3 and cycle % 4 == 0:
        plan[2] = "request clinic Прошу помощи"
    if t == 4 and data["requests"]:
        key, = data["requests"]
        plan[0] = f"respond {key} O-1 1 free"
    if t == 5 and cycle % 5 == 0:
        plan[1] = None
    return plan


def play(snapshot, turns):
    s = prepare(snapshot)
    ids = [uid for uid, p in s["people"].items() if not p["local"]]
    data = s["society"]
    assert len(ids) == 3 and data["next_id"] == data["next_program"] == 1, "Use a pre-service snapshot"
    counts, funds, low, high, closed = Counter(), Counter(), {}, {}, set()
    for i in range(turns):
        plan = choose(i, data)
        orders = {k: "work" + (" /civic " + v if v else "") for k, v in zip(ids, plan) if v is not None}
        comments = batch(s, orders)
        due = s["clock"]["next_boundary"]
        control = None
        if i % 17 == 0 and any(" /civic volunteer " in v for v in orders.values()):
            control = deepcopy(s)
            baseline = {k: v.split(" /civic volunteer ")[0] for k, v in orders.items()}
            city.advance(control, batch(control, baseline), "tick", due)
        city.advance(s, comments + comments, "tick", due)
        row = s["history"][-1]
        assert len(row["moves"]) == len(comments)
        audit(s, row, funds, low, high)
        assert not closed.intersection(data["programs"]) and len(data["program_log"]) <= 24
        assert len(data["programs"]) == len({p["metric"] for p in data["programs"].values()}) <= 7
        assert min(s["stock"].values()) >= 0 and min(p["coins"] for p in s["people"].values()) >= 0
        assert s["treasury"]["available"] >= 0
        for result in data["program_log"]:
            if result["turn"] != row["turn"]:
                continue
            assert result["id"] not in closed
            closed.add(result["id"])
            counts[result["status"]] += 1
            if result["status"] == "completed":
                assert result["useful"] >= 2 and result["streak"] >= 2
                assert (result["final"]-result["target"]) * civic_programs.direction(result["metric"]) >= 0
        assert len(closed) + len(data["programs"]) == data["next_program"] - 1
        shifts = row["society"].get("programs", {})
        for key, result in shifts.items():
            n = sum(r.get("units", 0) for r in row["society"]["results"].values() if r.get("program") == key)
            assert 0 <= abs(result["change"]) <= result["units"] == n <= 2
            counts["shifts"] += 1
            counts["volunteer_units"] += n
            counts["applied"] += abs(result["change"])
        if control:
            counts["paired_checks"] += 1
            for field in ("stock", "firms", "treasury", "people", "mastery"):
                assert s[field] == control[field], (field, i)
            gains = {v["metric"]: v["change"] for v in shifts.values()}
            for k, score in data["scores"].items():
                assert score - control["society"]["scores"][k] == gains.get(k, 0)
        if i % 100 == 0 or i == turns-1:
            before = deepcopy(s)
            city.advance(s, comments, "tick", due)
            assert before == s
    if turns >= 500:
        assert all(counts[k] for k in ("completed", "inactive", "cancelled", "expired", "paired_checks"))
    assert not any(funds[k] for k in ("paid", "cost", "aid", "wage"))
    print(turns, "shifts", data["next_program"]-1, "programs", len(data["programs"]), "open", dict(counts))
    print("ranges", low, high, "hunger", funds["hunger"], "crises", funds["crises"])


if __name__ == "__main__":
    play(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), int(sys.argv[2]))
