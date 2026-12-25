"""Exercise 500 timed settlements and their retries on a local copy with synthetic participants."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

import city
from test_city import post


def commands(s, i, actors):
    sponsor, smith, logger = actors[:3]
    moves = {uid: "work" for uid, p in s["people"].items() if not p["local"] and uid != logger}
    cycle, phase = divmod(i, 25)
    if not cycle:
        return moves  # Earn initial taxes. No synthetic treasury credit.
    active = s["laws"]["active"]
    if phase == 0:
        moves[sponsor] = "law tax 5" if cycle % 2 else "law tax 20"
    elif phase == 2:
        moves[sponsor] = "procure metal 6 2"
    elif phase == 4 or (phase == 5 and cycle % 2):
        order = next(n for n, o in s["market"]["orders"].items() if o.get("author") == sponsor)
        moves[smith] = f"supply {order}"
    elif phase == 8:
        moves[sponsor] = "law subsidy forester"
    elif phase in (10, 11):
        moves[logger] = "work"
    elif phase == 12:
        moves[sponsor] = "law repeal " + active["tax"]["id"]
    elif phase in (14, 21):
        moves[sponsor] = "procure wood 1 1"
    elif phase == 16:
        moves[sponsor] = "law opening 4"
    elif phase == 18:
        moves[sponsor] = "law repeal " + active["opening"]["id"]
    elif phase in (1, 3, 9, 13, 15, 17, 19):
        code, p = next((k, v) for k, v in s["laws"]["proposals"].items() if v["author"] == sponsor)
        for voter in p["ballot"]["electorate"]:
            moves[voter] = f'vote {code} {"no" if phase == 15 else "yes"}'
    return moves


def audit(s, start, wallets, rate, totals):
    t, policy, last = s["treasury"], s["laws"], s["history"][-1]
    report = last["treasury"]
    bonuses = Counter()
    for entry in last.get("laws", {}).values():
        if "state" in entry:
            totals[entry["state"]] += 1
        if entry.get("paid"):
            bonuses[entry["uid"]] += entry["paid"]
            totals["subsidies"] += entry["paid"]
    for row in last.get("market", []):
        if "law" not in row:
            continue
        totals[row["status"]] += 1
        if row.get("paid"):
            assert row["paid"] == row["amount"] * row["price"]
            bonuses[row["supplier"]] += row["paid"]
            totals["procurement"] += row["paid"]
    assert report["spent"] == sum(bonuses.values())
    assert report.get("rate", 10) == rate
    for uid, (coins, earned, assessed) in wallets.items():
        tax = report["payers"].get(uid, 0)
        gross = s["people"][uid]["coins"] - coins + tax - bonuses[uid]
        expected = earned + (gross if report["collecting"] else 0)
        assert gross >= 0 and expected == t["earned"].get(uid, 0)
        due = assessed + (max(0, expected - 6) - max(0, earned - 6)) * rate
        assert tax == due // 100 - assessed // 100
        assert due == t.get("assessed", {}).get(uid, max(0, expected - 6) * 10)
    holds = sum(p["budget"] for p in policy["proposals"].values())
    holds += sum(p.get("remaining", 0) for p in policy["active"].values())
    holds += sum(o["remaining"] * o["price"] for o in s["market"]["orders"].values() if "law" in o)
    holds += sum(p["funding"]["budget"] - p["funding"]["paid"] for p in s["initiatives"].values()
                 if "funding" in p and not p.get("completed"))
    assert holds == t["reserved"]
    assert start + report["taxes"] + report["fees"] - report["spent"] == t["available"] + holds
    assert t["taxes"] + t["fees"] - t["spent"] == t["available"] + holds
    assert min(t["available"], holds, *s["stock"].values()) >= 0


def check(initial):
    s = deepcopy(initial)
    city.advance(s, [], "sync", s["opened"] or "2026-01-01T01:00:00Z")
    city.advance(s, [], "tick", s["clock"]["next_boundary"])
    assert s["history"][-1]["moves"] == initial["claimed"]
    first = max([int(k) for k in s["people"] if k.isdecimal()] + [100]) + 1
    roles = ["teacher", "smelter", "forester", "miner", "farmer", "engineer"]
    actors = [str(first + n) for n in range(len(roles))]
    for uid, role in zip(actors, roles):
        s["people"][uid] = city.person("Tester-" + uid, role)
    totals = Counter()
    for i in range(500):
        t = s["treasury"]
        start = t["available"] + t["reserved"]
        rate = s["laws"]["active"].get("tax", {}).get("value", 10)
        wallets = {}
        for uid, p in s["people"].items():
            earned = t["earned"].get(uid, 0)
            assessed = t.get("assessed", {}).get(uid, max(0, earned - 6) * 10)
            if p["level"] == 2:
                wallets[uid] = (p["coins"], earned, assessed)
        moves = commands(s, i, actors)
        comments = []
        for n, (uid, cmd) in enumerate(moves.items()):
            c = post(int(uid), cmd, s["turn"], num=10**12 + i * 10000 + n)
            c["user"]["login"] = s["people"][uid]["name"]
            c["created_at"] = c["updated_at"] = s["opened"]
            comments.append(c)
        due = s["clock"]["next_boundary"]
        city.advance(s, comments, "sync", s["opened"])
        assert len(s["claimed"]) == len(moves), (i, set(moves) - s["claimed"].keys())
        city.advance(s, comments, "tick", due)
        assert s["history"][-1]["actions"] == moves
        audit(s, start, wallets, rate, totals)
        after = deepcopy(s)
        city.advance(s, comments, "tick", due)
        assert after == s
    assert totals["passed"] == 114 and totals["no_quorum"] == totals["rejected"] == 19
    assert totals["filled"] == 10 and totals["expired"] == 9
    # Two work moves and one vote with ordinary work per subsidy.
    assert totals["procurement"] == 174 and totals["subsidies"] == 19 * 3 and t["reserved"] == 0, (totals, t["reserved"])
    print("500 shifts and retries, all balances reconciled", dict(totals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, nargs="?", help="pre-law state.json")
    path = parser.parse_args().snapshot
    check(json.loads(path.read_text(encoding="utf-8")) if path else city.new_city())
