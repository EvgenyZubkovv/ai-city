"""Offline balance and replay checks. Run with python3 -B - STATE < check_society.py."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

import city
from check_mastery import batch, prepare


def fingerprint(s):
    # Compare everything in the original game except release metadata and the new extension.
    state = {k: v for k, v in s.items() if k not in ("society", "rules", "history", "future")}
    state["future"] = {k: v for k, v in s["future"].items() if k != "rules"}
    state["history"] = [{k: v for k, v in h.items() if k != "society"} for h in s["history"]]
    return hashlib.sha256(json.dumps(state, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def choices(s, ids, orders, mode, i):
    if mode == "solo":
        orders.clear()
        if i % 12 < 8:
            orders[ids[0]] = "work"
        return
    if mode not in ("active", "crowd", "stress", "sponsor"):
        raise ValueError(mode)
    a, b, c = ids[:3]
    if mode == "stress" and i % 100 < 10:
        s["stock"]["energy"] = s["stock"]["food"] = 0
    if mode == "crowd" and i % 10 == 0:
        del orders[ids[-1]]
    turn = s["turn"]
    org = s["society"]["groups"].get("O-1")
    if i == 0:
        orders[a] += " /civic found ecology open 1 1 12 Друзья моря | Сохраним берег"
        return
    if i == 1:
        orders[b] += " /civic join O-1"
        orders[c] += " /civic join O-1"
        orders[a] += " /civic give O-1 5"
        return
    if i in (2, 3):
        orders[a] += " /civic " + ("seat O-1 A2" if i == 2 else "equip O-1")
        orders[b] += " /civic give O-1 5"
        return
    assert org is not None
    if i % 10 == 4:
        orders[c] += f" /civic promise {a} 4 Проверить берег"
    if i % 10 == 5 and c in s["society"]["promises"] and mode != "stress":
        orders[a] += " /civic confirm " + c
    for uid in (a, b, c):
        if " /civic " in orders[uid]:
            continue
        if org["members"][uid] <= turn:
            act = "dues O-1"
        elif turn >= org["ends"] - 2 and uid != a and uid not in org["votes"]:
            act = "elect O-1 " + a
        elif uid == a and (org["balance"] >= 2 or mode in ("stress", "sponsor")):
            act = "serve O-1 1 " + b
        elif uid == b and org["balance"] < 6 and mode == "sponsor":
            act = "give O-1 5"
        elif (mode in ("active", "crowd") and org["balance"] < 6
              and s["people"][uid]["coins"] >= 8 and uid != a):
            act = "give O-1 3"
        elif uid == c and mode == "stress":
            act = "serve O-1 1 " + b
        else:
            continue
        orders[uid] += " /civic " + act
    if i % 40 == 5:
        orders[a] += f" /policy law tax {5 if i % 80 == 5 else 10}"
    if i % 40 == 6:
        for code, proposal in s["laws"]["proposals"].items():
            if proposal["author"] == a:
                for uid in orders:
                    if uid != a:
                        orders[uid] += f" /policy vote {code} yes"


def audit(s, row, counters, low, high):
    society = s["society"]
    assert not society["pending"] and len(society["events"]) <= 48
    assert len(society["links"]) <= 128 and len(s["history"]) <= 28
    assert row["society"]["scores"] == society["scores"]
    for k, v in society["scores"].items():
        assert 0 <= v <= 100
        low[k], high[k] = min(v, low.get(k, 100)), max(v, high.get(k, 0))
    for g in society["groups"].values():
        assert g["balance"] == g["income"] - g["costs"] - g["payroll"] - g["grants"] >= 0
        assert g["served"] == sum(x["count"] for x in g["services"])
    beneficiaries = set()
    for rec in row["society"]["results"].values():
        if "recipient" in rec:
            assert rec["recipient"] not in beneficiaries
            beneficiaries.add(rec["recipient"])
        if "error" in rec:
            assert not any(key in rec for key in ("paid", "cost", "wage", "aid"))
            counters["declined"] += 1
        for field in ("policy", "policy_error", "kept", "effect"):
            counters[field] += int(field in rec)
        for field in ("paid", "cost", "wage", "aid"):
            counters[field] += rec.get(field, 0)
    counters["crises"] += int(society["last_event"].get("turn") == row["turn"])
    counters["hunger"] += int(society["activity"]["hunger"])
    counters["overdue"] += len(row["society"]["overdue"])


def play(initial, turns, mode):
    s = prepare(initial)
    ids = [k for k, p in s["people"].items() if not p["local"]]
    if mode == "crowd":
        for i in range(9):
            uid = str(99000 + i)
            role = ("farmer", "fisher", "engineer", "teacher", "miner", "miner")[i % 6]
            s["people"][uid] = city.person("Test-" + uid, role, staff=False)
            ids.append(uid)
    counters = Counter()
    low, high = {}, {}
    samples = hashlib.sha256()
    for i in range(turns):
        orders = {u: "work" for u in ids}
        if mode != "base":
            choices(s, ids, orders, mode, i)
        comments = batch(s, orders)
        due = s["clock"]["next_boundary"]
        city.advance(s, comments + comments, "tick", due)
        row = s["history"][-1]
        assert len(row["moves"]) == len(comments) and row["turn"] + 1 == s["turn"], (i, orders)
        assert min(s["stock"].values()) >= 0 and min(p["coins"] for p in s["people"].values()) >= 0
        assert s["treasury"]["available"] >= 0 and s["treasury"]["reserved"] >= 0
        if i % 100 == 0 or i == turns - 1:
            before = json.dumps(s, sort_keys=True)
            city.advance(s, comments, "tick", due)
            assert before == json.dumps(s, sort_keys=True)
        if mode == "base":
            samples.update(fingerprint(s).encode())
        if "society" in s:
            audit(s, row, counters, low, high)
    if mode != "base":
        fund = sum(g["balance"] for g in s["society"]["groups"].values())
        assert counters["paid"] == fund + counters["cost"] + counters["wage"] + counters["aid"]
        if mode in ("active", "crowd") and turns >= 100:
            assert counters["effect"] and counters["policy"] and counters["kept"]
            assert not counters["policy_error"]
        print("fund", fund)
    print(mode, turns, "residents", len(ids), "balances", sum(s["people"][u]["coins"] for u in ids),
          "built", s["built"], "stock", s["stock"], "treasury", s["treasury"]["available"])
    if mode == "base":
        print("legacy trace", samples.hexdigest())
        if "society" in s:
            print("food gaps", counters["hunger"])
    else:
        print(dict(counters), "ranges", low, high)


if __name__ == "__main__":
    play(json.loads(Path(sys.argv[1]).read_text()), int(sys.argv[2]), sys.argv[3])
