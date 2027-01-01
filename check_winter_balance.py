"""Reproducible multi-winter balance check.

The default fixture is synthetic. It mirrors the structure of a small city with
three external firm owners (builder, producer and miner) without publishing a
live state file. Use ``--baseline-dir`` with a checkout of the previous engine
to run the same fixture and the same ``work`` scenario there.
"""
from argparse import ArgumentParser
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

# This script is also run from a previous checkout for a baseline comparison.
if "--engine-dir" in sys.argv:
    ENGINE = Path(sys.argv[sys.argv.index("--engine-dir") + 1]).resolve()
    sys.path.insert(0, str(ENGINE))
else:
    ENGINE = None

import city
import land

WINTER = 3
OWNER_ROLES = ("builder", "producer", "miner")
SEVERE = ("blizzard",)


def season(turn):
    return ((max(1, int(turn)) - 1) // 30) % 4


def winter_number(turn):
    return (max(1, int(turn)) - 1) // 120 + 1


def build_fixture():
    s = city.new_city()
    s["turn"] = 37
    s["built"] = 8
    s["progress"] = 4
    for key in s["stock"]:
        s["stock"][key] = 0
    s["stock"].update(food=109, wood=33, energy=101, ore=15, quartz=10)
    for uid, p in s["people"].items():
        if not p.get("local"):
            continue
        p.update(level=2, skills=[p["role"]], staff=uid in {"n0", "n1", "n2", "n3", "n4", "n5"})
    for uid, role, name, firm, plot, coins, skills, mastery_level, xp, points, talents, meters in (
            ("901", "builder", "Builder", "mayak-stroy", "C4", 70, ["builder"], 3, 80, 0,
             {"back": 2}, {"back": 466}),
            ("902", "producer", "Producer", "budni", "A3", 60, ["baker", "producer"], 3, 75, 1,
             {"hands": 1}, {"hands": 380}),
            ("903", "miner", "Miner", "rudnik", "C5", 13, ["miner"], 2, 47, 1, {}, {})):
        p = city.person(name, role, local=False, level=2, staff=True)
        p.update(coins=coins, skills=skills, firm=firm, mastery_level=mastery_level, xp=xp,
                 talent_points=points, talents=talents, talent_meter=meters)
        s["people"][uid] = p
        s["firms"][firm] = dict(owner=uid, role=role, size=3, revenue=0, dividends=0, plot=plot)
    s["firms"]["mayak-stroy"].update(revenue=85, dividends=17)
    s["firms"]["budni"].update(revenue=22, dividends=7)
    s["firms"]["rudnik"].update(revenue=15, dividends=3)
    if hasattr(city, "climate"):
        city.climate.configure(s)
    city.capacity(s)
    land.refresh(s)
    return s


def add_probe_stoker(s):
    code = (s.get("builtins") or {}).get("stoker", "stoker")
    p = city.person("Stoker", code, local=False, level=2, staff=True)
    s["people"]["999"] = p
    return "999"


def action_for(role, scenario, s, turn):
    if role == "producer" and scenario in ("warm",):
        if season(turn) == WINTER:
            return "warm"
    if role == "builder" and scenario in ("clear", "clear_pause", "stoker_strategy"):
        if s.get("climate") and s["climate"].get("snow_depth", 0) >= 12:
            return "clear"
    if role == "producer" and scenario in ("pause", "clear_pause", "stoker_strategy"):
        climate = s.get("climate") or {}
        if climate.get("weather") in SEVERE or climate.get("snow_depth", 0) >= 20:
            return None
    return "work"


def port_action(s, role, turn):
    """The small-city port experiment from the review.

    The miner proposes the port in turn 43, the two other owners approve it,
    and the builder spends turns 45-47 completing it. The producer imports
    food with ore only when food is scarce and a full ore lot is available.
    """
    project = s.get("initiatives", {}).get("F1", {})
    if turn == 43 and role == "miner":
        return "design F1 port"
    if turn == 44 and role in ("builder", "producer"):
        return "vote F1 yes"
    if turn in (45, 46, 47) and role == "builder":
        return "build F1"
    if (role == "producer" and project.get("completed")
            and s["stock"].get("food", 0) < 35 and s["stock"].get("ore", 0) >= 4):
        return "trade F1 ore food"
    return "work"


def simulate(initial, scenario="work", turns=500):
    s = deepcopy(initial)
    if scenario in ("stoker", "stoker_strategy"):
        add_probe_stoker(s)
    external = [(uid, p["role"]) for uid, p in s["people"].items() if not p.get("local")]
    start_built = s["built"]
    summary = dict(
        scenario=scenario, turns=turns,
        residents=[dict(uid=uid, role=role) for uid, role in external],
        food_shortage_shifts=0, cold_shifts=0, zero_energy_shifts=0,
        built=0, stock={}, min_food=s["stock"].get("food", 0), trade_trips=0,
        wages={role: 0 for _, role in external},
        xp={role: 0 for _, role in external}, winters=[])
    stored = {}
    previous_coins = {uid: s["people"][uid].get("coins", 0) for uid, _ in external}
    previous_xp = {uid: s["people"][uid].get("xp", 0) for uid, _ in external}
    for step in range(turns):
        turn = s["turn"]
        in_winter = season(turn) == WINTER
        key = winter_number(turn) if in_winter else None
        if in_winter and key not in stored:
            stored[key] = dict(
                winter=key, start_turn=turn, start_built=s["built"],
                start_energy=s["stock"].get("energy", 0),
                start_wood=s["stock"].get("wood", 0),
                food_shortage=0, cold_shifts=0, zero_energy_shifts=0,
                max_cold=0, energy_min=s["stock"].get("energy", 0),
                wood_min=s["stock"].get("wood", 0), wages={}, xp={})
        for uid, role in external:
            action = port_action(s, role, turn) if scenario == "port" else action_for(role, scenario, s, turn)
            p = s["people"][uid]
            if scenario == "port":
                if not city.process(s, uid, p["name"], action):
                    raise RuntimeError(f"port scenario: turn {turn} rejected {uid} {action}")
            elif action is None:
                p["action"] = ""
            else:
                p.update(action=action, last=turn)
        city.resolve(s, "2026-12-31T12:00:00Z")
        event = s["history"][-1]
        report = event.get("climate") or {}
        hungry = any("Пайков не хватило" in row.get("text", "")
                     for row in s["news"] if row.get("turn") == turn)
        cold = int(report.get("cold_homes", 0))
        zero = s["stock"].get("energy", 0) == 0
        summary["food_shortage_shifts"] += int(hungry)
        summary["cold_shifts"] += int(cold > 0)
        summary["zero_energy_shifts"] += int(zero)
        summary["min_food"] = min(summary["min_food"], s["stock"].get("food", 0))
        if (event.get("services", {}).get("F1", {}).get("kind") == "trade"):
            summary["trade_trips"] += 1
        deltas = {}
        for uid, role in external:
            p = s["people"][uid]
            coins = p.get("coins", 0)
            xp = p.get("xp", 0)
            deltas[uid] = (coins - previous_coins[uid], xp - previous_xp[uid])
            previous_coins[uid] = coins
            previous_xp[uid] = xp
            summary["wages"][role] += deltas[uid][0]
            summary["xp"][role] += deltas[uid][1]
        if key is not None:
            w = stored[key]
            w["food_shortage"] += int(hungry)
            w["cold_shifts"] += int(cold > 0)
            w["zero_energy_shifts"] += int(zero)
            w["max_cold"] = max(w["max_cold"], cold)
            w["energy_min"] = min(w["energy_min"], s["stock"].get("energy", 0))
            w["wood_min"] = min(w["wood_min"], s["stock"].get("wood", 0))
            w["energy_end"] = s["stock"].get("energy", 0)
            w["wood_end"] = s["stock"].get("wood", 0)
            w["built_end"] = s["built"]
            for uid, role in external:
                w["wages"][role] = w["wages"].get(role, 0) + deltas[uid][0]
                w["xp"][role] = w["xp"].get(role, 0) + deltas[uid][1]
    summary["built"] = s["built"] - start_built
    summary["stock"] = s["stock"].copy()
    summary["winters"] = list(stored.values())
    return summary


def print_table(summary):
    print("scenario={scenario} turns={turns} built={built} "
          "food_shortage_shifts={food_shortage_shifts} cold_shifts={cold_shifts} "
          "zero_energy_shifts={zero_energy_shifts} min_food={min_food} "
          "trade_trips={trade_trips}".format(**summary))
    print("  stock=" + json.dumps(summary["stock"], ensure_ascii=False))
    print("  wages=" + json.dumps(summary["wages"], ensure_ascii=False) +
          " xp=" + json.dumps(summary["xp"], ensure_ascii=False))
    for w in summary["winters"]:
        print("  winter {winter}: food={food_shortage} cold={cold_shifts} "
              "zero_energy={zero_energy_shifts} max_cold={max_cold} "
              "energy={start_energy}->{energy_end} (min {energy_min}) "
              "wood={start_wood}->{wood_end} (min {wood_min}) "
              "built={start_built}->{built_end} "
              "wages={wages} xp={xp}".format(**w))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", default="all",
                        choices=("all", "work", "warm", "clear", "pause",
                                 "clear_pause", "stoker", "stoker_strategy", "port"))
    parser.add_argument("--turns", type=int, default=500)
    parser.add_argument("--fixture-file", type=Path,
                        help="load a synthetic JSON fixture instead of building one")
    parser.add_argument("--engine-dir", type=Path,
                        help="internal: run against a separate engine checkout")
    parser.add_argument("--baseline-dir", type=Path,
                        help="run the work scenario with a previous engine checkout")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    scenarios = (("work", "warm", "clear", "pause", "clear_pause", "stoker", "stoker_strategy", "port")
                 if args.scenario == "all" else (args.scenario,))
    if args.engine_dir and args.scenario != "work":
        scenarios = ("work",)
    if args.fixture_file:
        initial = json.loads(args.fixture_file.read_text(encoding="utf-8"))
    else:
        initial = build_fixture()
    result = {name: simulate(initial, name, args.turns) for name in scenarios}
    baseline = None
    if args.baseline_dir and not args.engine_dir:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.json"
            path.write_text(json.dumps(initial, ensure_ascii=False), encoding="utf-8")
            done = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).resolve()), "--engine-dir",
                 str(args.baseline_dir), "--fixture-file", str(path), "--turns",
                 str(args.turns), "--scenario", "work", "--json"],
                text=True, capture_output=True, check=False)
        if done.returncode:
            raise SystemExit(done.stderr or done.stdout)
        baseline = json.loads(done.stdout)
    if args.json:
        print(json.dumps({"current": result, "baseline": baseline}, ensure_ascii=False))
    else:
        if baseline:
            print_table(baseline["current"]["work"])
        for summary in result.values():
            print_table(summary)


if __name__ == "__main__":
    main()
