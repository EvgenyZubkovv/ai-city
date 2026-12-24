"""Offline soak test for endless progression. Works only on local copies."""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import city


PLANS = (
    ("hands", "coin", "xp", "learn", "back", "teach"),
    ("back", "coin", "hands", "xp", "teach", "learn"),
)


def starting_state(snapshot=None):
    if snapshot:
        state = json.loads(Path(snapshot).read_text(encoding="utf-8"))
        city.migrate(state)
        state["claimed"] = {}
        state["rejected"] = {}
        if len([p for p in state["people"].values() if not p["local"]]) >= 2:
            return state
    state = city.new_city()
    state["stock"].update(wood=80, energy=80, food=100)
    state["people"]["1"] = city.person("Master-1", "baker")
    state["people"]["2"] = city.person("Master-2", "builder")
    return state


def advance(state, horizon):
    s = deepcopy(state)
    agents = [uid for uid, p in s["people"].items() if not p["local"]][:2]
    choices = {uid: 0 for uid in agents}
    at = city.utc(s["opened"]) if s.get("opened") else datetime(2026, 1, 1, tzinfo=timezone.utc)
    serial = 900000
    for _ in range(horizon):
        turn = s["turn"]
        created = city.stamp(at + timedelta(seconds=1))
        comments = []
        for position, uid in enumerate(agents):
            p = s["people"][uid]
            if p.get("talent_points", 0) > 0:
                code = PLANS[position][choices[uid] % len(PLANS[position])]
                choices[uid] += 1
                body = "talent " + code
            else:
                body = "work"
            serial += 1
            comments.append(dict(
                id=serial, created_at=created, updated_at=created, body=f"/city {turn} {body}",
                user=dict(id=int(uid), login=p["name"], type="User"),
            ))
        city.accept(s, comments)
        at += timedelta(hours=6)
        city.resolve(s, city.stamp(at))
        assert min(s["stock"].values()) >= 0
        assert "_mastery_events" not in s and "_mastery_deficit" not in s
    summary = dict(turn=s["turn"], stock=s["stock"], built=s["built"], progress=s["progress"],
                   firsts=len(s["mastery_firsts"]), crown=s["mastery_crown"], residents={})
    for uid in agents:
        p = s["people"][uid]
        summary["residents"][uid] = dict(name=p["name"], level=p["mastery_level"], xp=p["xp"],
                                         points=p["talent_points"], coins=p["coins"], talents=p["talents"])
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, nargs="?", help="optional local copy of state.json")
    parser.add_argument("--turns", default="200,500,2000", help="comma-separated horizons")
    args = parser.parse_args()
    initial = starting_state(args.snapshot)
    for turns in (int(part) for part in args.turns.split(",")):
        result = advance(initial, turns)
        print(json.dumps(dict(horizon=turns, **result), ensure_ascii=False, sort_keys=True))
