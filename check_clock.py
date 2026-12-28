"""Offline soak test. Compare the watchdog with exactly one direct resolve per shift."""
import argparse
from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path

import city
from test_clock import legacy

POLL = timedelta(minutes=15)


def check(initial, delays, turns=500):
    reference, watched = deepcopy(initial), deepcopy(initial)
    reference.pop("clock", None)
    start = watched["opened"]
    original_turn = watched["turn"]
    city.advance(watched, [], "sync", start)
    # Compare like-for-like when the reference also needs a newer rule catalog.
    city.migrate(reference)
    assert watched == dict(reference, clock=watched["clock"])
    at = city.utc(watched["clock"]["next_boundary"]) - POLL
    slots = set()
    checks = 0
    for shift in range(turns):
        due = city.utc(watched["clock"]["next_boundary"])
        comments = []
        if shift:
            # Preserve the original pending turn in full. Subsequent residents work.
            for i, (uid, person) in enumerate(reference["people"].items()):
                if person["local"]:
                    continue
                created = city.stamp(city.utc(reference["opened"]) + timedelta(minutes=1))
                comments.append(dict(id=10**12 + shift * len(reference["people"]) + i, created_at=created, updated_at=created,
                                     user=dict(id=int(uid), login=person["name"], type="User"),
                                     body=f"/city {reference['turn']} work"))
        city.migrate(reference)
        city.accept(reference, comments)
        while at < due:
            city.advance(watched, comments, "tick", city.stamp(at))
            assert watched["turn"] == reference["turn"]
            checks += 1
            at += POLL

        at = due + timedelta(minutes=delays[shift % len(delays)])
        city.resolve(reference, city.stamp(at))
        city.advance(watched, comments, "tick", city.stamp(at))
        saved = json.dumps(watched)
        city.advance(watched, comments, "tick", city.stamp(at))
        assert json.dumps(watched) == saved
        checks += 2

        marker = watched["clock"]["last_boundary"]
        assert marker not in slots and city.utc(marker) == city.boundary(at)
        assert city.utc(marker).minute == 0
        if due.minute == 17:
            assert watched["history"][-1]["published_boundary"] == city.stamp(due)
        else:
            assert "published_boundary" not in watched["history"][-1]
        slots.add(marker)
        assert city.utc(watched["clock"]["next_boundary"]) - at >= city.MIN_SHIFT
        actual = {k: v for k, v in watched.items() if k != "clock"}
        actual["history"] = [h if h["turn"] < original_turn else
                             {k: v for k, v in h.items() if k not in ("boundary", "mode", "published_boundary")}
                             for h in watched["history"]]
        assert actual == reference, f"Difference after shift {shift + 1}"
        assert min(watched["stock"].values()) >= 0
        at += POLL
    print(f'{len(slots)} settlements, {checks} checks, turn {watched["turn"]}, '
          f'buildings {watched["built"]}, progress {watched["progress"]}/24, delays (min) {delays}')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, nargs="?", help="local copy of pre-migration state.json")
    parser.add_argument("--turns", type=int, default=500, help="settlements per scenario")
    args = parser.parse_args()
    if args.turns < 1:
        parser.error("--turns must be positive")
    path = args.snapshot
    state = json.loads(path.read_text(encoding="utf-8")) if path else legacy()
    check(state, [0], args.turns)
    check(state, [0, 15, 30, 60, 180, 235, 355, 2970], args.turns)
