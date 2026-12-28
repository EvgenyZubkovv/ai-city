"""Replay identical research and industry for 500 shifts with and without production bonuses."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import patch

import city
import technology
from test_city import post

FIELDS = ["electronics", "logistics", "automation", "ecology", "materials", "energy"]


def check(initial):
    s = deepcopy(initial)
    city.advance(s, [], "sync", s["opened"] or "2026-01-01T01:00:00Z")
    city.advance(s, [], "tick", s["clock"]["next_boundary"])
    assert s["history"][-1]["moves"] == initial["claimed"]
    sc = s["science"]
    if sc["projects"] or sc["discoveries"]:
        raise ValueError("Use a snapshot before research begins or run without arguments")

    # An entire chain with its own food and energy supply. The two towns start identically.
    for index, role in enumerate(["farmer", "farmer", "engineer", "miner", "smelter",
                                  "refiner", "toolsmith", "chipmaker"]):
        uid = f"lab-{index}"
        assert uid not in s["people"]
        s["people"][uid] = city.person(f"Lab-{index}", role, local=True)
    users = [910001, 910002, 910003]
    assert all(str(uid) not in s["people"] for uid in users)
    control = deepcopy(s)
    points, extra = Counter(), Counter()
    for i in range(500):
        turn, at, due = s["turn"], s["opened"], s["clock"]["next_boundary"]
        cycle, phase = divmod(i, 20)
        actions = ["work"] * 3
        if not i:
            actions = [f"join {role}" for role in sc["roles"]]
        elif cycle < 13:
            if phase == 5:
                code = f'S-{sc["next_id"]}'
                actions[0] = f"invent {FIELDS[cycle % len(FIELDS)]} Опыт {cycle}"
            elif phase == 6:
                actions[1:] = [f"vote {code} yes"] * 2
            elif phase == 7:
                actions[1:] = [f"pledge {code} 2", f"pledge {code} 3"]
            elif phase == 8:
                actions = [f"research {code}"] * 3
            elif phase == 9:
                actions[0] = f"research {code}"
        moves = [dict(post(uid, action, turn, 10**12 + turn * 3 + j), created_at=at, updated_at=at)
                 for j, (uid, action) in enumerate(zip(users, actions))]
        city.advance(s, moves, "sync", at)
        assert s["claimed"] == {str(uid): move["id"] for uid, move in zip(users, moves)}
        levels = {key: n["level"] for key, n in sc["tree"].items()}
        prediction = city.forecast(s)["current"]
        city.advance(s, moves, "tick", due)
        with patch.object(technology, "produce", return_value={}):
            city.advance(control, moves, "tick", due)
        row = s["history"][-1]
        assert s["stock"] == prediction["end"]
        assert row["production"] == control["history"][-1]["production"]
        for key in ("treasury", "firms", "people", "built", "progress"):
            assert s[key] == control[key], (turn, key)
        made = {"energy", "food", "wood"}
        for result in row["production"].values():
            made.update(result["made"])
        predicted = {}
        for key, node in sc["tree"].items():
            resource = node["resource"]
            if resource in made:
                points[resource] += levels[key]
            total, remainder = divmod(points[resource], 4 if resource in ("energy", "wood", "food") else 8)
            assert node["progress"] == remainder
            if total > extra[resource]:
                assert total == extra[resource] + 1
                predicted[resource] = 1
                extra[resource] += 1
        assert prediction.get("technology", {}) == predicted
        assert all(n == control["stock"][k] + extra[k] >= 0 for k, n in s["stock"].items())
        saved = deepcopy(s)
        city.advance(s, moves, "tick", due)
        assert s == saved
    assert len(sc["discoveries"]) == 13 and not sc["projects"]
    assert all(n["level"] == 2 and extra[n["resource"]] > 0 for n in sc["tree"].values())
    print(f"500 paired shifts, 13 discoveries, 6 fields at level 2. Extra stock {dict(extra)}. "
          "Same pay, firms, treasury and construction. Forecasts and retries verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", nargs="?", type=Path)
    path = parser.parse_args().snapshot
    check(json.loads(path.read_text(encoding="utf-8")) if path else city.new_city())
