"""Replay a pre-science city with three new residents on a private copy."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

import city
import science
from test_city import post


def check(initial):
    s = deepcopy(initial)
    city.advance(s, [], "sync", s["opened"] or "2026-01-01T01:00:00Z")
    city.advance(s, [], "tick", s["clock"]["next_boundary"])
    assert s["history"][-1]["moves"] == initial["claimed"]
    sc, town = s["science"], s["treasury"]
    if sc["projects"] or sc["discoveries"] or sc["knowledge"]:
        raise ValueError("Use a snapshot before research begins or run without arguments")
    roles = list(sc["roles"])
    users = [str(n) for n in range(900001, 900004)]
    assert not set(users).intersection(s["people"])
    totals = Counter()
    wages = private = withheld = drawn = made = grants = 0
    for i in range(500):
        cycle, phase = divmod(i, 20)
        case = cycle % 4  # private, co-funded, rejected and expired
        turn, at, due = s["turn"], s["opened"], s["clock"]["next_boundary"]
        actions = ["work"] * 3
        if not i:
            actions = ["join " + role for role in roles]
        # Allow the full voting window to pass before starting synthetic proposals.
        elif phase == 5:
            code = f'S-{sc["next_id"]}'
            actions[0] = ("fund " if case else "") + f"invent energy Панель {cycle}"
        elif phase == 6:
            vote = "no" if case == 2 else "yes"
            actions[1:] = [f"vote {code} {vote}"] * 2
        elif phase == 7 and case != 2:
            actions[1:] = [f"pledge {code} {n}" for n in ((1, 1) if case else (2, 3))]
        elif phase == 8 and case != 2:
            actions[0] = f"research {code}"
            if case != 3:
                actions[1:] = [actions[0]] * 2
        elif phase == 9 and case < 2:
            actions[0] = f"research {code}"
        comments = []
        for n, uid in enumerate(users):
            c = post(int(uid), actions[n], turn, 10**12 + turn * 3 + n)
            c.update(created_at=at, updated_at=at)
            comments.append(c)
            if not actions[n].startswith(("invent ", "research ", "fund ")):
                wages += 3
        city.advance(s, comments, "sync", at)
        assert s["claimed"] == {uid: c["id"] for uid, c in zip(users, comments)}, (i, actions, list(s["claimed"]), town["available"])
        assert science.free(sc) >= 0
        assert min(town["available"], town["reserved"]) >= 0
        frozen = deepcopy(s)
        prediction = city.forecast(s)["current"].get("science")
        city.advance(s, comments, "sync", at)
        assert s == frozen
        city.advance(s, comments, "tick", due)
        row = s["history"][-1]
        assert row["moves"] == frozen["claimed"]
        report = row.get("science", {})
        if report:
            assert prediction["knowledge"] == sc["knowledge"]
            made += report["gained"]
        for key, event in report.get("projects", {}).items():
            totals[event["state"]] += 1
            if "points" in event:
                assert prediction["progress"][key] == event["points"]
            drawn += event.get("draw", 0)
            private += event.get("private", 0)
            grants += event.get("grant", 0)
        assert sc["knowledge"] == made - drawn >= 0
        assert town["available"] + town["reserved"] + town["spent"] == town["taxes"] + town["fees"]
        withheld += sum(row["treasury"]["payers"].get(uid, 0) for uid in users)
        escrow = sum(sum(p["pledges"].values()) for p in sc["projects"].values())
        assert sum(s["people"][u]["coins"] for u in users) + private + escrow + withheld == wages
        frozen = deepcopy(s)
        city.advance(s, comments, "tick", due)
        assert s == frozen
    assert totals["expired"] == totals["rejected"] == 6
    assert len(sc["discoveries"]) == totals["discovered"] == 13 and not sc["projects"]
    assert grants == 18 and private == 60
    assert all(p["progress"] == sum(p["contributors"].values()) == p["target"]
               and science.needed(p) == 0 for p in sc["discoveries"].values())
    print(f'500 shifts, repeated sync/tick. Discovered 13, rejected 6, expired 6. '
          f'Knowledge +{made} −{drawn}. Grants {grants}, private {private}, withheld {withheld}.')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", nargs="?", type=Path)
    path = parser.parse_args().snapshot
    check(json.loads(path.read_text(encoding="utf-8")) if path else city.new_city())
