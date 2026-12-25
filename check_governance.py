"""Replay a two-resident campaign on copies, with a work-only control. No GitHub access."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

import city
from test_city import post


def play(s, moves):
    comments = []
    for i, (uid, cmd) in enumerate(moves.items()):
        c = post(int(uid), cmd, s["turn"], 10**12 + 10 * s["turn"] + i)
        c["user"]["login"] = s["people"][uid]["name"]
        c["created_at"] = c["updated_at"] = s["opened"]
        comments.append(c)
    due = s["clock"]["next_boundary"]
    city.advance(s, comments, "sync", s["opened"])
    assert len(s["claimed"]) == len(moves), (s["turn"], moves)
    city.advance(s, comments, "tick", due)
    assert s["history"][-1]["actions"] == moves
    return comments, due


def campaign(g, phase, a, b):
    moves = {a: "work", b: "work"}
    e = g["election"]
    if phase in (0, 45, 51):
        moves[a] = "candidate metal 6"
    if phase in (45, 48, 56):
        moves[b] = "candidate food 20"
    if phase in (2, 47, 53):
        moves[b] = f'elect {e["id"]} {a}'
    if phase in (47, 50, 58):
        choice = "none" if phase == 50 else b
        moves[a] = f'elect {e["id"]} {choice}'
    if phase == 3:
        moves[a] = "mayor reserve 6"
    if phase == 5:
        moves[a] = "mayor reserve 0"
    if phase == 54:
        moves[b] = f'recall {g["mayor"]["election"]}'
    if phase == 55:
        moves[b] = f'vote {g["recall"]["id"]} yes'
    if 59 <= phase <= 62:
        del moves[b]
    return moves


def check(initial):
    s = deepcopy(initial)
    city.advance(s, [], "sync", s["opened"] or "2026-01-01T01:00:00Z")
    city.advance(s, [], "tick", s["clock"]["next_boundary"])
    assert s["history"][-1]["moves"] == initial["claimed"]
    if not any(not p["local"] for p in s["people"].values()):
        for uid, role in (("100", "teacher"), ("101", "forester")):
            s["people"][uid] = city.person("Tester-" + uid, role)
    actors = [uid for uid, p in s["people"].items() if not p["local"] and p["level"] == 2]
    if len(actors) != 2 or len(actors) != sum(not p["local"] for p in s["people"].values()):
        raise ValueError("Use the pre-election snapshot with two qualified residents, or run without arguments")
    control = deepcopy(s)
    totals = Counter()
    for i in range(500):
        # Ten warm-up shifts followed by seven full campaigns, including a 42-shift term.
        phase = (i - 10) % 70 if i >= 10 else -1
        moves = campaign(s["governance"], phase, *actors)
        play(control, {k: "work" for k in moves})
        comments, due = play(s, moves)
        after = deepcopy(s)
        city.advance(s, comments, "tick", due)
        assert s == after
        report = s["history"][-1].get("governance", {})
        if "election" in report:
            totals[report["election"]["state"]] += 1
        if "term" in report:
            totals[report["term"]["reason"]] += 1
        mayor = s["governance"]["mayor"]
        if mayor:
            assert mayor["starts"] <= s["turn"] <= mayor["ends"]
            assert mayor["uid"] in s["people"]
            assert mayor["reserve"] == (6 if phase in (3, 4) else 0)
        else:
            assert phase not in (2, 3, 4, 5, 53, 58)
        for key in ("stock", "firms", "built", "progress", "market", "treasury", "laws", "clock"):
            assert s[key] == control[key], (i, key)
        for uid, p in s["people"].items():
            for field in ("coins", "role", "level", "firm", "skills"):
                assert p[field] == control["people"][uid][field], (i, field)
        assert min(s["stock"].values()) >= 0
    assert totals == dict(elected=21, tie=7, none=7, expired=7, recalled=7, inactive=7)
    print("500 shifts and retries, work-only control matches all accounts and production", dict(totals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, nargs="?")
    path = parser.parse_args().snapshot
    check(json.loads(path.read_text(encoding="utf-8")) if path else city.new_city())
