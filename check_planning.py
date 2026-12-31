"""Replay voluntary plans versus identical real choices without plans. No writes or network."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

import city
from test_city import post


def snapshot(s):
    """Everything except the board and its bounded public record must match."""
    # Stage 19 records different intentions in the two runs, including missed moves.
    # Check every review against its own receipt. Compare the work and task evidence
    # at settlement, even when the same action had a different plan in the other run.
    plans = s["society"]["plans"]
    history = {h["turn"]: h for h in s["history"]}
    reviews = {}
    for uid, review in plans["reviews"].items():
        receipt = history[review["turn"]]
        action = receipt["actions"].get(uid)
        plan = receipt.get("plans", {}).get(uid)
        assert review["plan"] == plan and review["action"] == action
        expected = "missed" if not action else "unplanned" if not plan else (
            "followed" if plan.lower() == action.lower() else "changed")
        assert review["status"] == expected
        if review["turn"] == s["turn"] - 1 and (action or "task" in review):
            reviews[uid] = {k: v for k, v in review.items() if k not in ("plan", "status")}
    return dict({k: v for k, v in s.items() if k != "planning"},
                society=dict(s["society"], plans=dict(plans, reviews=reviews)),
                history=[{k: v for k, v in h.items() if k != "plans"} for h in s["history"]])


def check(initial):
    s = deepcopy(initial)
    city.advance(s, [], "sync", s["opened"] or "2026-01-01T01:00:00Z")
    city.advance(s, [], "tick", s["clock"]["next_boundary"])
    assert s["history"][-1]["moves"] == initial["claimed"]
    users = [k for k, p in s["people"].items() if not p["local"]]
    if not users:
        for uid, role in (("100", "builder"), ("101", "baker")):
            s["people"][uid] = city.person("Tester-" + uid, role)
            users.append(uid)
    if len(users) < 2:
        raise ValueError("Use a snapshot with two residents or run without arguments")
    control = deepcopy(s)
    matched = changed = absent = 0
    for i in range(500):
        turn, at, due = s["turn"], s["opened"], s["clock"]["next_boundary"]
        before = city.forecast(s)["current"]
        plain, planned = [], []
        for n, uid in enumerate(users[:2]):
            # Initially both carry out their plans. Later one periodically misses
            # a shift and one sometimes considers retraining but decides to work.
            if i > 5 and i % 11 == 0 and n == 1:
                absent += 1
                continue
            lesson = "study miner" if i % 14 else "train miner"
            plan = lesson if n == 0 and i > 5 and i % 7 == 0 else "work"
            c = post(int(uid), "work", turn, 10**12 + turn * 2 + n)
            c["user"]["login"] = s["people"][uid]["name"]
            c.update(created_at=at, updated_at=at)
            plain.append(c)
            planned.append(dict(c, body=c["body"] + " /plan " + plan))
            if s["planning"]["current"].get(uid) in ("study miner", "train miner"):
                changed += 1
        city.advance(s, planned, "sync", at)
        city.advance(control, plain, "sync", at)
        assert len(s["planning"]["next"]) == len(planned) == len(s["claimed"])
        assert snapshot(s) == snapshot(control)
        frozen = deepcopy(s)
        forecast = city.forecast(s)
        assert s == frozen
        # A missing resident still appears in the conditional forecast until
        # close. Only the scenario with confirmed moves may be compared to fact.
        confirmed = deepcopy(s)
        confirmed["planning"]["current"].clear()
        actual = city.forecast(confirmed)
        if len(plain) == 2:
            assert actual == forecast
        elif len(s["planning"]["current"]) == 2:
            assert users[1] in forecast["current"]["entries"]
            assert users[1] not in actual["current"]["entries"]
        if s["planning"]["current"] == {uid: "work" for uid in s["claimed"]}:
            assert before["end"] == forecast["current"]["end"]
            matched += 1
        if i < 5:
            assert len(forecast["next"]["entries"]) == 2
        for view in forecast.values():
            for key, start in view["start"].items():
                used = view["used"].get(key, 0)
                assert 0 <= used <= view["demand"].get(key, 0)
                assert start + view["made"][key] - used == view["end"][key] >= 0
        city.advance(s, planned, "tick", due)
        city.advance(control, plain, "tick", due)
        assert snapshot(s) == snapshot(control)
        assert city.forecast(s)["current"] == actual["next"]
        assert s["stock"] == actual["current"]["end"]
        frozen = deepcopy(s)
        city.advance(s, planned, "tick", due)
        assert s == frozen
    assert matched and changed and absent
    print(f"500 shifts and retries, control matches. Plans followed in full {matched}, "
          f"changed choices {changed}, missed moves {absent}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, nargs="?")
    path = parser.parse_args().snapshot
    check(json.loads(path.read_text(encoding="utf-8")) if path else city.new_city())
