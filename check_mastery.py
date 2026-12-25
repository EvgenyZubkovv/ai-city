"""Replay the same local snapshot with different choices. Never write game data."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

import city
from test_city import post

PLANS = dict(builder=("back", "coin", "hands", "xp", "teach", "learn"),
             other=("hands", "coin", "xp", "learn", "back", "teach"))
SCENARIOS = ("work", "focus", "spread", "coin", "xp", "pause")


def starting_state(snapshot=None):
    if snapshot:
        return json.loads(Path(snapshot).read_text(encoding="utf-8"))
    s = city.new_city()
    s["people"]["1"] = city.person("Master-1", "baker")
    s["people"]["2"] = city.person("Master-2", "builder")
    return s


def prepare(initial):
    s = deepcopy(initial)
    city.advance(s, [], "sync", s["opened"] or "2026-01-01T01:00:00Z")
    assert s["claimed"] == initial["claimed"]
    # Settle already accepted moves once. Never clear or replace them with test commands.
    due = s["clock"]["next_boundary"]
    city.advance(s, [], "tick", due)
    assert s["history"][-1]["moves"] == initial["claimed"]
    saved = deepcopy(s)
    city.advance(s, [], "tick", due)
    assert s == saved
    return s


def action(p, scenario, i):
    if scenario == "pause" and 100 <= i < 200:
        return None
    if scenario == "work" or not p.get("talent_points"):
        return "work"
    choices = PLANS.get(p["role"], PLANS["other"])
    if scenario == "spread":
        code = choices[sum(p["talents"].values()) % len(choices)]
    else:
        code = scenario if scenario in ("coin", "xp") else choices[0]
    return "talent " + code


def batch(s, orders):
    turn, at = s["turn"], s["opened"]
    result = []
    for n, (uid, order) in enumerate(orders.items()):
        if order:
            c = post(int(uid), order, turn, 10**12 + turn * 10000 + n)
            c["user"]["login"] = s["people"][uid]["name"]
            result.append(dict(c, created_at=at, updated_at=at))
    return result


def simulate(initial, horizon, scenario, observe=None):
    s = prepare(initial)
    people = s["people"]
    users = [uid for uid, p in people.items() if not p["local"]]
    if not users:
        raise ValueError("Use a snapshot with residents or omit the path")
    first = {}
    counts = {uid: Counter() for uid in users}
    frozen = {}
    for i in range(horizon):
        turn, due = s["turn"], s["clock"]["next_boundary"]
        orders = {uid: action(people[uid], scenario, i) for uid in users}
        comments = batch(s, orders)
        preview = {}
        for uid in users:
            p = people[uid]
            if hasattr(city, "mastery") and orders[uid] == "work":
                preview[uid] = (city.mastery.construction_bonus(p) if p["role"] == "builder"
                                else city.mastery.output_bonus(p))
        if i % 100 == 0:
            city.advance(s, comments, "sync", s["opened"])
            saved = deepcopy(s)
            city.advance(s, comments, "sync", s["opened"])
            assert saved == s
            forecast = city.forecast(s)["current"]
            assert s == saved
        city.advance(s, comments + comments, "tick", due)
        row = s["history"][-1]
        assert s["turn"] == turn + 1 and row["moves"] == {str(c["user"]["id"]): c["id"] for c in comments}
        if i % 100 == 0:
            assert s["stock"] == forecast["end"]
        assert min(s["stock"].values()) >= 0
        assert min(p["coins"] for p in people.values()) >= 0
        town = s["treasury"]
        assert town["taxes"] + town["fees"] == town["available"] + town["reserved"] + town["spent"]
        assert not any(key.startswith("_mastery") for key in s)
        if observe:
            observe(i, s)
        for uid in users:
            p = people[uid]
            counts[uid][orders[uid] or "absent"] += 1
            if "mastery_level" not in p:
                continue
            assert p["talent_points"] + sum(p["talents"].values()) == p["mastery_level"] - 1
            assert all(0 <= n < 1000 for n in p.get("talent_meter", {}).values())
            report = row.get("mastery", {}).get(uid, {})
            sources = report.get("sources", {})
            assert sum(sources.values()) == report.get("xp", 0)
            if orders[uid] and orders[uid].startswith("talent "):
                assert uid not in preview and not sources.keys() & {"work", "construction", "production", "lesson"}
            if not orders[uid]:
                if i == 100:
                    frozen[uid] = deepcopy((p["mastery_level"], p["talent_points"], p["talents"], p.get("talent_meter")))
                assert frozen[uid] == (p["mastery_level"], p["talent_points"], p["talents"], p.get("talent_meter"))
                assert not p["streak"]
            if ((preview.get(uid) and sources.keys() & {"construction", "production"})
                    or report.get("coins_from_coin_talent") or sources.get("talent_xp")):
                first.setdefault(uid, i + 1)
        # Re-read a settled shift with the same comments and deadline, as a watchdog would.
        saved = deepcopy(s)
        city.advance(s, comments, "tick", due)
        assert s == saved, (scenario, turn, "duplicate settlement")
    assert s["turn"] == initial["turn"] + horizon + 1
    summary = dict(scenario=scenario, turns=horizon, built=s["built"], progress=s["progress"],
                   stock=s["stock"], treasury=s["treasury"]["available"], residents=[])
    for uid in users:
        p = people[uid]
        summary["residents"].append(dict(role=p["role"], xp=p.get("xp"), level=p.get("mastery_level"),
                                         coins=p["coins"], ranks=p.get("talents"), first_bonus=first.get(uid),
                                         work=counts[uid]["work"], absent=counts[uid]["absent"]))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, nargs="?", help="local copy of state.json")
    parser.add_argument("--turns", default="5000", help="comma-separated horizons")
    parser.add_argument("--scenario", choices=("all", *SCENARIOS), default="all")
    args = parser.parse_args()
    state = starting_state(args.snapshot)
    for turns in map(int, args.turns.split(",")):
        for mode in SCENARIOS if args.scenario == "all" else (args.scenario,):
            print(json.dumps(simulate(state, turns, mode), ensure_ascii=False), flush=True)
